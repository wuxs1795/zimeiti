#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""规则库同步器 —— 让合规规则跟得上平台变化

解决的核心问题：规则库写死之后会过期，平台出新公告就漏判，
账号二次违规的处置力度远大于首次。

三个命令：

  python3 run.py rules            查看规则库状态、是否该核查了
  python3 run.py rules --check    联网核查平台规则，产出变更提案（不自动改规则）
  python3 run.py rules --apply    应用已审核的变更提案
  python3 run.py rules --expire   规则库过期时让 check 强制阻断（防漏判）

设计原则：**机器提提案，人工做决定。**
自动抓取 + 自动比对可以全自动，但把新规则写进规则库必须人工确认——
误加一条 block 规则会误杀合规内容，漏加一条会漏掉违规内容，两者都伤号。
"""

import json
import re
import sys
from datetime import datetime, timedelta

from ruamel.yaml import YAML

from common import CONFIG_DIR, DATA_DIR, RULES_CFG, rules, today

yaml = YAML()
yaml.preserve_quotes = True
yaml.width = 4096  # 不自动折行

PROPOSAL = DATA_DIR / "rules-proposal.json"
HISTORY = DATA_DIR / "rules-history.md"

BLOCK_GROUPS = [
    "call_to_arms", "group_labels", "traffic_violation", "insult",
    "absolute_words", "fabrication", "high_risk_topics",
    "real_person", "evasion",
]


# ── 规则库读写（保留注释）─────────────────────────────

def load_rules_rw():
    with open(RULES_CFG, "r", encoding="utf-8") as f:
        return yaml.load(f)


def save_rules_rw(data):
    with open(RULES_CFG, "w", encoding="utf-8") as f:
        yaml.dump(data, f)


# ── 状态查看 ─────────────────────────────────────────

def days_since(date_str):
    try:
        d = datetime.strptime(str(date_str), "%Y-%m-%d").date()
        return (datetime.now().date() - d).days
    except (ValueError, TypeError):
        return None


def status():
    r = rules()
    meta = r.get("meta", {}) or {}
    ver = meta.get("version", "未标注")
    last = meta.get("last_checked", "从未")
    interval = meta.get("check_interval_days", 7) or 7
    since = days_since(last)
    overdue = since is not None and since > interval

    n_block = sum(len(r.get(k, []) or []) for k in BLOCK_GROUPS)
    n_warn = len(r.get("warnings", []) or [])
    sc = r.get("structure_checks", {}) or {}

    print("═" * 66)
    print("  规则库状态")
    print("═" * 66)
    print(f"版本        {ver}")
    print(f"上次核查    {last}"
          + (f"（{since} 天前）" if since is not None else ""))
    print(f"核查周期    每 {interval} 天")
    print(f"下次应核查  {meta.get('next_check_due', '未排期')}")
    print()
    print(f"拦截规则    {n_block} 条（9 类）")
    print(f"提示规则    {n_warn} 条")
    print(f"结构检查    标题 {sc.get('title_length', {}).get('min', '?')}"
          f"-{sc.get('title_length', {}).get('max', '?')} 字 / "
          f"正文≥{sc.get('body_min_chars', '?')} 字 / "
          f"标签 {sc.get('tags', {}).get('min', '?')}"
          f"-{sc.get('tags', {}).get('max', '?')} 个")
    print()

    if overdue:
        print(f"⚠ 规则库已超期 {since - interval} 天未核查。")
        print("  平台可能已出新公告，当前规则可能漏判。")
        print("  建议立即执行：python3 run.py rules --check")
    else:
        left = (interval - since) if since is not None else interval
        print(f"✓ 规则库在有效期内（还剩 {left} 天）。")
    print()

    if HISTORY.exists():
        print(f"变更历史：{HISTORY}")
    return 1 if overdue else 0


# ── 联网核查 ─────────────────────────────────────────

def build_queries():
    """生成核查用的搜索关键词"""
    return [
        "小红书 社区公约 最新修订 2026",
        "小红书 社区规范 违规行为 处罚 公告 最新",
        "小红书 治理公告 营销号 引战 对立 最新",
        "小红书 笔记违规 限流 判定标准 官方",
        "小红书 AI生成内容 标识 规则 公告",
        "小红书 导流 站外引流 违规 判定 公告",
    ]


def check(argv=None):
    """联网核查并产出变更提案。

    实际联网检索由 AI Agent 执行（WebSearch），
    本函数负责：给出检索清单、接收核查结果、比对现有规则、生成提案。
    """
    argv = list(argv) if argv is not None else []
    r = rules()
    meta = r.get("meta", {}) or {}

    # 从参数读取 Agent 检索到的原文摘要（JSON 文件路径）
    findings_path = None
    for i, a in enumerate(argv):
        if a == "--findings" and i + 1 < len(argv):
            findings_path = argv[i + 1]

    if not findings_path:
        print("═" * 66)
        print("  规则核查 · 检索清单")
        print("═" * 66)
        print(f"规则库版本 {meta.get('version')}，上次核查 {meta.get('last_checked')}")
        print()
        print("请用以下关键词检索平台最新规则（Agent 会自动执行）：")
        for i, q in enumerate(build_queries(), 1):
            print(f"  {i}. {q}")
        print()
        print("核查要点：")
        print("  · 有没有新公告点名新的违规形态")
        print("  · 已有限制有没有收紧或放宽")
        print("  · 有没有新增必标项（AI 标识、演绎标识等）")
        print("  · 处罚阶梯有没有调整")
        print()
        print("检索完成后，把结果整理成 JSON 存盘，再执行：")
        print("  python3 run.py rules --check --findings <文件路径>")
        print()
        print("JSON 格式：")
        print('{"findings": [{"title": "公告名", "date": "2026-12-01",')
        print('  "url": "链接", "summary": "要点",')
        print('  "new_rules": [{"group": "call_to_arms", "pattern": "词",')
        print('                  "reason": "原因", "severity": "block"}]}]}')
        return 0

    try:
        with open(findings_path, "r", encoding="utf-8") as f:
            findings = json.load(f)
    except Exception as e:  # noqa: BLE001
        print(f"读取核查结果失败：{e}")
        return 1

    # 比对：去掉已存在的 pattern
    existing = set()
    for k in BLOCK_GROUPS:
        for item in r.get(k, []) or []:
            existing.add(item.get("pattern"))
    for item in r.get("warnings", []) or []:
        existing.add(item.get("pattern"))

    proposal = {"created": today(), "base_version": meta.get("version"),
                "add": [], "skip": [], "findings": []}

    for fd in findings.get("findings", []):
        proposal["findings"].append({
            "title": fd.get("title", ""),
            "date": fd.get("date", ""),
            "url": fd.get("url", ""),
            "summary": fd.get("summary", ""),
        })
        for nr in fd.get("new_rules", []) or []:
            pat = nr.get("pattern", "").strip()
            if not pat:
                continue
            if pat in existing:
                proposal["skip"].append({**nr, "why": "规则库已存在"})
                continue
            proposal["add"].append({**nr, "source": fd.get("title", "")})

    PROPOSAL.parent.mkdir(parents=True, exist_ok=True)
    with open(PROPOSAL, "w", encoding="utf-8") as f:
        json.dump(proposal, f, ensure_ascii=False, indent=2)

    print("═" * 66)
    print("  规则核查结果")
    print("═" * 66)
    print(f"核查来源 {len(proposal['findings'])} 份")
    for fd in proposal["findings"]:
        print(f"  · {fd['title']}  {fd['date']}")
        if fd["summary"]:
            print(f"    {fd['summary'][:80]}")
    print()
    print(f"新增规则提案 {len(proposal['add'])} 条")
    for nr in proposal["add"]:
        print(f"  + [{nr.get('group')}] 「{nr.get('pattern')}」—— {nr.get('reason')}")
    if proposal["skip"]:
        print(f"\n已存在跳过 {len(proposal['skip'])} 条")
    print()
    print(f"提案已存：{PROPOSAL}")
    print("\n人工审核后执行：python3 run.py rules --apply")
    return 0


# ── 应用变更 ─────────────────────────────────────────

def bump_version(ver, kind="minor"):
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", str(ver or "1.0.0"))
    if not m:
        return "1.0.0"
    a, b, c = (int(x) for x in m.groups())
    if kind == "major":
        return f"{a + 1}.0.0"
    if kind == "minor":
        return f"{a}.{b + 1}.0"
    return f"{a}.{b}.{c + 1}"


def apply(argv=None):
    argv = list(argv) if argv is not None else []
    if not PROPOSAL.exists():
        print("没有待应用的提案 —— 先执行 python3 run.py rules --check")
        return 1

    with open(PROPOSAL, "r", encoding="utf-8") as f:
        proposal = json.load(f)

    adds = proposal.get("add", [])
    if not adds:
        print("提案中没有新增规则，无需变更。")
        _mark_checked(proposal)
        return 0

    data = load_rules_rw()
    applied, rejected = [], []
    for nr in adds:
        group = nr.get("group", "")
        pat = (nr.get("pattern") or "").strip()
        reason = nr.get("reason", "")
        severity = nr.get("severity", "block")
        if not pat:
            continue
        if severity == "warn":
            target = data.setdefault("warnings", [])
        elif group in BLOCK_GROUPS:
            target = data.setdefault(group, [])
        else:
            rejected.append({**nr, "why": f"未知规则组 {group}"})
            continue
        if any(i.get("pattern") == pat for i in target):
            rejected.append({**nr, "why": "已存在"})
            continue
        target.append({"pattern": pat, "reason": reason})
        applied.append({**nr})

    meta = data.setdefault("meta", {})
    old_ver = meta.get("version", "1.0.0")
    new_ver = bump_version(old_ver, "minor" if applied else "patch")
    meta["version"] = new_ver
    meta["last_checked"] = today()
    interval = meta.get("check_interval_days", 7) or 7
    meta["next_check_due"] = (
        datetime.now().date() + timedelta(days=interval)
    ).strftime("%Y-%m-%d")

    for fd in proposal.get("findings", []):
        if fd.get("title"):
            srcs = meta.setdefault("sources", [])
            if not any(s.get("name") == fd["title"] for s in srcs):
                srcs.append({"name": fd["title"], "date": fd.get("date", ""),
                             "url": fd.get("url", "")})

    save_rules_rw(data)
    _write_history(old_ver, new_ver, applied, rejected, proposal)

    PROPOSAL.unlink(missing_ok=True)

    print("═" * 66)
    print("  规则库已更新")
    print("═" * 66)
    print(f"版本 {old_ver} → {new_ver}")
    print(f"新增 {len(applied)} 条")
    for nr in applied:
        print(f"  + [{nr.get('group')}] 「{nr.get('pattern')}」—— {nr.get('reason')}")
    if rejected:
        print(f"\n跳过 {len(rejected)} 条")
        for nr in rejected:
            print(f"  - 「{nr.get('pattern')}」：{nr.get('why')}")
    print(f"\n下次核查：{meta['next_check_due']}")
    print(f"变更历史：{HISTORY}")
    print("\n⚠ 规则已变，请重新跑一遍历史文案：python3 run.py check")
    return 0


def _mark_checked(proposal):
    data = load_rules_rw()
    meta = data.setdefault("meta", {})
    meta["last_checked"] = today()
    interval = meta.get("check_interval_days", 7) or 7
    meta["next_check_due"] = (
        datetime.now().date() + timedelta(days=interval)
    ).strftime("%Y-%m-%d")
    save_rules_rw(data)
    PROPOSAL.unlink(missing_ok=True)
    print(f"已记录核查时间，下次核查：{meta['next_check_due']}")


def _write_history(old_ver, new_ver, applied, rejected, proposal):
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"## {today()}  {old_ver} → {new_ver}",
        "",
        "核查来源：",
    ]
    for fd in proposal.get("findings", []):
        lines.append(f"- {fd.get('title', '')}（{fd.get('date', '')}）"
                     + (f" {fd.get('url')}" if fd.get("url") else ""))
    lines.append("")
    if applied:
        lines.append("新增规则：")
        for nr in applied:
            lines.append(f"- `[{nr.get('group')}]` 「{nr.get('pattern')}」"
                         f" —— {nr.get('reason')}")
        lines.append("")
    if rejected:
        lines.append("跳过：")
        for nr in rejected:
            lines.append(f"- 「{nr.get('pattern')}」：{nr.get('why')}")
        lines.append("")
    lines.append("---")
    lines.append("")

    old = HISTORY.read_text(encoding="utf-8") if HISTORY.exists() else ""
    HISTORY.write_text("\n".join(lines) + old, encoding="utf-8")


# ── 过期保护 ─────────────────────────────────────────

def is_expired():
    """供 checker 调用：规则库是否已超期"""
    meta = rules().get("meta", {}) or {}
    since = days_since(meta.get("last_checked"))
    interval = meta.get("check_interval_days", 7) or 7
    if since is None:
        return True, "规则库从未核查过"
    if since > interval:
        return True, f"规则库已 {since} 天未核查（周期 {interval} 天）"
    return False, ""


def main(argv=None):
    argv = list(argv) if argv is not None else []
    if not argv:
        return status()
    if argv[0] == "--check":
        return check(argv[1:])
    if argv[0] == "--apply":
        return apply(argv[1:])
    if argv[0] == "--expire":
        exp, msg = is_expired()
        print(f"规则库过期：{msg}" if exp else "规则库在有效期内")
        return 1 if exp else 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())

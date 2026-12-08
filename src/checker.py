#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""合规检测器 —— 发布前必跑

依据平台规则库（config/rules.yaml）检查标题、正文、选项、标签。
输出三级结论：BLOCK（禁止发布）/ WARN（需人工确认）/ PASS
"""

import re
import sys

from common import cfg, read_csv, rules, POST_FIELDS, POSTS_CSV

BLOCK_GROUPS = [
    ("call_to_arms", "引战召唤词"),
    ("group_labels", "群体刻板标签"),
    ("traffic_violation", "导流违规"),
    ("insult", "侮辱人身攻击"),
    ("absolute_words", "极限词"),
    ("fabrication", "编造/卖惨"),
    ("high_risk_topics", "高危题材"),
    ("real_person", "指向具体真人"),
    ("evasion", "规避识别"),
]


def _scan(text, patterns, field):
    """返回命中列表 [(pattern, reason, field)]"""
    hits = []
    if not text:
        return hits
    t = str(text)
    for item in patterns or []:
        p = item.get("pattern", "")
        if p and p in t:
            hits.append((p, item.get("reason", ""), field))
    return hits


def check_structure(title, body, tags, sc):
    """结构检查，返回 (blocks, warns)"""
    blocks, warns = [], []

    tl = sc.get("title_length", {})
    n = len(title or "")
    if n < tl.get("min", 8):
        warns.append(f"标题过短（{n}字，建议≥{tl.get('min')}字）")
    elif n > tl.get("max", 18):
        warns.append(f"标题过长（{n}字，建议≤{tl.get('max')}字，爆款均值{tl.get('ideal')}字）")

    if sc.get("no_ending_question", True):
        stripped = (body or "").strip().rstrip("。！!…")
        if stripped.endswith("？") or stripped.endswith("?"):
            blocks.append("正文结尾是问句 —— 会触发「征集站队」判定")

    min_body = sc.get("body_min_chars", 80)
    if len(body or "") < min_body:
        warns.append(f"正文过短（{len(body or '')}字，建议≥{min_body}字，低质内容不给量）")

    tag_cfg = sc.get("tags", {})
    tag_list = [t for t in re.split(r"[#\s,，]+", tags or "") if t]
    if len(tag_list) < tag_cfg.get("min", 3):
        warns.append(f"标签过少（{len(tag_list)}个，建议≥{tag_cfg.get('min')}）")
    elif len(tag_list) > tag_cfg.get("max", 6):
        warns.append(f"标签过多（{len(tag_list)}个，建议≤{tag_cfg.get('max')}）")

    for opening in sc.get("forbidden_openings", []):
        if (body or "").strip().startswith(opening):
            blocks.append(f"正文以模板化开头「{opening}」起始 —— 批量使用会被判账号级同质")

    return blocks, warns


def check_options(opts, sc):
    """选项必须是策略而非立场

    立场型选项 = 判定谁对谁错（"谁的问题"）或情绪宣泄（"忍了/分手"）
    策略型选项 = 具体行动（"先把借条拍给他看"）
    """
    warns, blocks = [], []
    stance = sc.get("stance_option_patterns", [])
    emotional = sc.get("emotional_option_patterns", [])
    markers = sc.get("strategy_option_markers", [])

    for label, text in opts.items():
        if not text:
            continue
        t = str(text)

        hit = next((p for p in stance if p in t), None)
        if hit:
            blocks.append(
                f"选项{label}「{t}」含立场判定词「{hit}」"
                f" —— 必须改成策略（接下来怎么做），不能是立场（谁错了）"
            )
            continue

        hit = next((p for p in emotional if p in t), None)
        if hit:
            blocks.append(
                f"选项{label}「{t}」是情绪反应而非策略（「{hit}」）"
                f" —— 改成具体行动，如「先把话说开」「先留证据」"
            )
            continue

        if markers and not any(m in t for m in markers):
            warns.append(
                f"选项{label}「{t}」未见策略动作词 —— 确认它是一个具体行动"
            )

    filled = [v for v in opts.values() if v]
    if len(filled) < 3:
        warns.append(f"选项不足3个（当前{len(filled)}个）")

    # 选项长度差异过大 → 疑似有废选项
    if len(filled) == 3:
        lens = [len(v) for v in filled]
        if max(lens) - min(lens) > 10:
            warns.append(
                f"选项长度差异过大（{lens}）—— 过短的选项通常是废选项，没人选"
            )
    return blocks, warns


def check_post(post, r=None, c=None):
    """检测单篇，返回 dict"""
    r = r or rules()
    c = c or cfg()
    sc = r.get("structure_checks", {})

    blocks, warns = [], []

    # 关键词扫描
    for key, label in BLOCK_GROUPS:
        patterns = r.get(key, [])
        fields = {
            "title": post.get("title", ""),
            "hook": post.get("hook", ""),
            "body": post.get("body", ""),
            "option_a": post.get("option_a", ""),
            "option_b": post.get("option_b", ""),
            "option_c": post.get("option_c", ""),
            "ending_a": post.get("ending_a", ""),
            "ending_b": post.get("ending_b", ""),
            "ending_c": post.get("ending_c", ""),
            "tags": post.get("tags", ""),
        }
        for fname, text in fields.items():
            for pat, reason, f in _scan(text, patterns, fname):
                blocks.append(f"[{label}] {f}：「{pat}」—— {reason}")

    # 警告级
    for item in r.get("warnings", []):
        for fname in ("title", "body", "hook"):
            text = post.get(fname, "")
            if text and item.get("pattern", "") in str(text):
                warns.append(f"[提示] {fname}：「{item['pattern']}」—— {item.get('reason','')}")

    # 结构
    b, w = check_structure(post.get("title", ""), post.get("body", ""),
                           post.get("tags", ""), sc)
    blocks += b
    warns += w

    # 选项
    opts = {
        "A": post.get("option_a", ""),
        "B": post.get("option_b", ""),
        "C": post.get("option_c", ""),
    }
    b, w = check_options(opts, sc)
    blocks += b
    warns += w

    # AI 声明
    if c.get("schedule", {}).get("ai_disclosure", True):
        warns.append("发布时必须勾选「含AI合成内容」声明（公约2.0要求）")

    status = "BLOCK" if blocks else ("WARN" if warns else "PASS")
    return {"status": status, "blocks": blocks, "warns": warns}


def report_line(pid, res):
    icon = {"BLOCK": "✗", "WARN": "!", "PASS": "✓"}[res["status"]]
    return f"{icon} {pid}  {res['status']}"


def main(argv=None):
    argv = list(argv) if argv is not None else []
    target = argv[0] if argv else None

    r, c = rules(), cfg()
    posts = read_csv(POSTS_CSV)
    if not posts:
        print("data/posts.csv 为空 —— 先运行 `python3 run.py copy` 生成文案")
        return 1

    # 规则库过期警告 —— 过期意味着可能漏判新违规形态
    try:
        from rulesync import is_expired
        expired, msg = is_expired()
    except Exception:  # noqa: BLE001
        expired, msg = False, ""
    if expired:
        print("⚠ " + msg)
        print("  平台可能已出新公告，当前规则可能漏判。")
        print("  核查：python3 run.py rules --check\n")

    if target:
        posts = [p for p in posts if p.get("id") == target]
        if not posts:
            print(f"未找到 {target}")
            return 1

    any_block = False
    for p in posts:
        res = check_post(p, r, c)
        print(report_line(p.get("id", "?"), res))
        for b in res["blocks"]:
            print(f"    禁止  {b}")
        for w in res["warns"]:
            print(f"    提示  {w}")
        if res["status"] == "BLOCK":
            any_block = True
        print()

    n_block = sum(1 for p in posts if check_post(p, r, c)["status"] == "BLOCK")
    print(f"共检测 {len(posts)} 篇，禁止发布 {n_block} 篇")
    return 1 if any_block else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""优化回流 —— 把数据结论写回素材池，形成闭环

做三件事：
  1. 把高表现题材的「配方」提取成可复用的模式
  2. 把低表现题材标记为避免
  3. 生成下一轮选题方向建议，写入 data/insights.md
"""

import sys
from collections import Counter, defaultdict

from common import (
    cfg, read_csv, today, DATA_DIR, METRICS_CSV, POSTS_CSV, TOPICS_CSV,
)
from checker import check_post

INSIGHTS = DATA_DIR / "insights.md"

# 钩子结构模式（用于识别高表现开场的共性）
HOOK_PATTERNS = {
    "数字时间": ["年", "个月", "万", "块", "岁", "天", "小时"],
    "直接引语": ["说", "问", "回", "：", "“", '"'],
    "身份标签": ["相亲", "结婚", "老公", "男友", "婆婆", "闺蜜", "同事", "领导", "房东"],
    "转折": ["却", "但是", "没想到", "结果", "后来", "其实"],
}


def detect_patterns(text):
    found = []
    for name, kws in HOOK_PATTERNS.items():
        if any(k in text for k in kws):
            found.append(name)
    return found


def main(argv=None):
    argv = list(argv) if argv is not None else []
    c = cfg().get("metrics", {})
    ctr_pass = c.get("hook_ctr_pass", 0.05)

    posts = {p.get("id"): p for p in read_csv(POSTS_CSV)}
    metrics = read_csv(METRICS_CSV)

    if not metrics or not posts:
        print("数据不足，无法回流。")
        print("先发布笔记并把数据填进 data/metrics.csv，再运行 analyze")
        return 0

    # 取每篇最新数据
    latest = {}
    for m in metrics:
        pid = m.get("post_id")
        if pid and (pid not in latest or
                    int(m.get("hours_since_publish") or 0) >=
                    int(latest[pid].get("hours_since_publish") or 0)):
            latest[pid] = m

    good, bad, blocked = [], [], []
    for pid, m in latest.items():
        p = posts.get(pid, {})
        imp = int(float(m.get("impressions") or 0))
        views = int(float(m.get("views") or 0))
        ctr = float(m.get("cover_ctr") or 0) or (views / imp if imp else 0)
        hook = p.get("hook") or p.get("title") or ""
        rec = {
            "id": pid, "hook": hook, "ctr": ctr,
            "patterns": detect_patterns(hook),
            "tags": [t for t in (p.get("tags") or "").replace("#", " ").split() if t],
        }
        # 违规内容不参与配方提取
        if check_post(p)["status"] == "BLOCK":
            blocked.append(rec)
        elif ctr >= ctr_pass:
            good.append(rec)
        else:
            bad.append(rec)

    lines = [f"# 优化回流报告 · {today()}", ""]
    lines.append(f"样本：{len(latest)} 篇  |  钩子合格 {len(good)}  |  不合格 {len(bad)}"
                 f"  |  违规排除 {len(blocked)}")
    lines.append(f"阈值：封面点击率 ≥ {ctr_pass * 100:.0f}%")
    lines.append("")

    if blocked:
        lines.append("## ⛔ 违规内容（数据再好也不复制）")
        lines.append("")
        for r in blocked:
            lines.append(f"- `{r['id']}` {r['hook']} —— 点击率 {r['ctr'] * 100:.1f}%"
                         f" **违规，已排除**")
        lines.append("")
        lines.append("> 违规内容的高点击率来自争议引流，不是产品价值。")
        lines.append("")

    # 1. 高表现配方
    lines.append("## 一、高表现钩子的共性配方")
    lines.append("")
    if good:
        pc = Counter()
        for r in good:
            for p in r["patterns"]:
                pc[p] += 1
        total = len(good)
        lines.append("| 结构要素 | 出现率 | 建议 |")
        lines.append("|---|---|---|")
        for name, cnt in pc.most_common():
            rate = cnt / total
            tip = "**必用**" if rate >= 0.7 else ("建议保留" if rate >= 0.4 else "可选")
            lines.append(f"| {name} | {rate * 100:.0f}% | {tip} |")
        lines.append("")
        lines.append("**表现最好的 3 条：**")
        lines.append("")
        for r in sorted(good, key=lambda x: -x["ctr"])[:3]:
            lines.append(f"- `{r['id']}` {r['hook']} —— 点击率 {r['ctr'] * 100:.1f}%")
            lines.append(f"  - 结构：{' + '.join(r['patterns']) or '无明显结构'}")
            lines.append(f"  - 标签：{' '.join('#' + t for t in r['tags'])}")
    else:
        lines.append("暂无合格钩子。**先解决钩子问题，不要急着写完整故事。**")
    lines.append("")

    # 2. 低表现避坑
    lines.append("## 二、低表现题材（避免重复）")
    lines.append("")
    if bad:
        for r in sorted(bad, key=lambda x: x["ctr"])[:5]:
            missing = [n for n in HOOK_PATTERNS if n not in r["patterns"]]
            lines.append(f"- `{r['id']}` {r['hook']} —— 点击率 {r['ctr'] * 100:.1f}%")
            lines.append(f"  - 缺失要素：{'、'.join(missing) or '无'}")
    else:
        lines.append("无。")
    lines.append("")

    # 3. 题材方向
    lines.append("## 三、下一轮选题方向")
    lines.append("")
    tag_ctr = defaultdict(list)
    for r in good + bad:
        for t in r["tags"]:
            tag_ctr[t].append(r["ctr"])
    ranked = sorted(
        ((k, sum(v) / len(v), len(v)) for k, v in tag_ctr.items() if len(v) >= 2),
        key=lambda x: -x[1],
    )
    if ranked:
        lines.append("| 题材 | 平均点击率 | 样本 | 动作 |")
        lines.append("|---|---|---|---|")
        for k, avg, n in ranked[:8]:
            act = "**扩量**" if avg >= ctr_pass else ("观察" if avg >= ctr_pass * 0.7 else "砍掉")
            lines.append(f"| #{k} | {avg * 100:.1f}% | {n} | {act} |")
    else:
        lines.append("题材样本不足（每个题材需≥2篇才能算平均）。继续发。")
    lines.append("")

    # 4. 行动清单
    lines.append("## 四、下一步动作")
    lines.append("")
    if good:
        lines.append(f"1. 按「{' + '.join(n for n, _ in Counter(p for r in good for p in r['patterns']).most_common(3))}」"
                     f"结构，写 5 个新开场句")
        lines.append("2. 做成大字报图文发出去测点击率（不用写完整故事）")
        lines.append("3. 点击率过线的，再写成完整故事")
    else:
        lines.append("1. 现有钩子全部不合格 —— **换开场句写法，不要换题材**")
        lines.append("2. 重点补：具体数字/时间 + 直接引语 + 身份标签")
        lines.append("3. 再发 5 篇测试")
    lines.append("")

    INSIGHTS.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\n→ 已写入 {INSIGHTS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

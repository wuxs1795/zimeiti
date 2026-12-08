#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据分析 + 优化建议

读取 data/metrics.csv（人工回填的笔记数据），按阈值判定并给出优化方向。

判定逻辑：
  钩子测试阶段（小红书图文）
    封面点击率 ≥5%  → 钩子合格，值得写成完整故事
    投票率 ≥10%     → 选项设计有效
  小程序阶段
    回访率 ≥15%（累计300陌生人）→ 模式成立
"""

import sys
from collections import defaultdict

from common import (
    cfg, read_csv, METRICS_CSV, POSTS_CSV,
)
from checker import check_post


def pct(v):
    return f"{v * 100:.1f}%"


def safe_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def safe_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def analyze():
    c = cfg().get("metrics", {})
    posts = {p.get("id"): p for p in read_csv(POSTS_CSV)}
    metrics = read_csv(METRICS_CSV)

    if not metrics:
        return None

    # 每个 post 取最新一条记录
    latest = {}
    for m in metrics:
        pid = m.get("post_id")
        if not pid:
            continue
        prev = latest.get(pid)
        if not prev or safe_int(m.get("hours_since_publish")) >= safe_int(
                prev.get("hours_since_publish")):
            latest[pid] = m

    rows = []
    for pid, m in latest.items():
        p = posts.get(pid, {})
        imp = safe_int(m.get("impressions"))
        views = safe_int(m.get("views"))
        votes = safe_int(m.get("votes"))
        ctr = safe_float(m.get("cover_ctr"))
        if not ctr and imp:
            ctr = views / imp
        vote_rate = votes / views if views else 0.0

        # 合规状态：违规内容的数据不作为扩量依据
        res = check_post(p)
        rows.append({
            "id": pid,
            "title": p.get("title", "")[:20],
            "theme": p.get("tags", ""),
            "impressions": imp,
            "views": views,
            "ctr": ctr,
            "votes": votes,
            "vote_rate": vote_rate,
            "likes": safe_int(m.get("likes")),
            "collects": safe_int(m.get("collects")),
            "comments": safe_int(m.get("comments")),
            "followers": safe_int(m.get("followers_gained")),
            "hours": safe_int(m.get("hours_since_publish")),
            "compliance": res["status"],
            "violations": res["blocks"],
        })

    return rows


def suggestions(rows, c):
    """根据数据生成优化建议"""
    out = []
    ctr_pass = c.get("hook_ctr_pass", 0.05)
    vote_pass = c.get("vote_rate_pass", 0.10)

    # 违规内容的数据不能作为扩量依据
    blocked = [r for r in rows if r["compliance"] == "BLOCK"]
    clean = [r for r in rows if r["compliance"] != "BLOCK"]

    if blocked:
        out.append("**⛔ 以下内容违反平台规则，数据再好看也不能复制：**")
        for r in blocked:
            out.append(f"  - {r['id']} {r['title']}  点击率 {pct(r['ctr'])}")
            for v in r["violations"][:3]:
                out.append(f"      ✗ {v}")
        out.append("  → 违规内容的高点击率来自争议引流，不是产品价值。**不要模仿。**\n")

    good = [r for r in clean if r["ctr"] >= ctr_pass]
    bad = [r for r in clean if r["ctr"] < ctr_pass and r["impressions"] > 0]

    if good:
        out.append(f"**钩子合格的题材（点击率≥{pct(ctr_pass)}）** —— 优先扩量：")
        for r in sorted(good, key=lambda x: -x["ctr"])[:5]:
            out.append(f"  - {r['id']} {r['title']}  点击率 {pct(r['ctr'])}")
    if bad:
        out.append(f"\n**钩子不合格（点击率<{pct(ctr_pass)}）** —— 换开场句或换题材：")
        for r in sorted(bad, key=lambda x: x["ctr"])[:5]:
            out.append(f"  - {r['id']} {r['title']}  点击率 {pct(r['ctr'])}")

    # 投票率
    voted = [r for r in clean if r["views"] > 0]
    if voted:
        good_v = [r for r in voted if r["vote_rate"] >= vote_pass]
        if good_v:
            out.append(f"\n**选项设计有效（投票率≥{pct(vote_pass)}）**：")
            for r in sorted(good_v, key=lambda x: -x["vote_rate"])[:3]:
                out.append(f"  - {r['id']}  投票率 {pct(r['vote_rate'])}")
        low_v = [r for r in voted if r["vote_rate"] < vote_pass]
        if low_v:
            out.append(f"\n**选项设计待改（投票率<{pct(vote_pass)}）** —— "
                       f"检查是否有废选项、是否有隐含正确答案：")
            for r in sorted(low_v, key=lambda x: x["vote_rate"])[:3]:
                out.append(f"  - {r['id']}  投票率 {pct(r['vote_rate'])}")

    # 互动结构诊断
    for r in clean:
        if r["comments"] > 0 and r["likes"] == 0 and r["collects"] == 0:
            out.append(
                f"\n⚠ {r['id']} 高评论零赞藏 —— 可能是同行围观或质疑，"
                f"平台会判「有争议但没价值」，不给量。检查评论区内容。"
            )
        if r["impressions"] and r["impressions"] < 50:
            out.append(
                f"\n⚠ {r['id']} 曝光仅 {r['impressions']} —— 未进推荐池。"
                f"检查标题是否有具体信息、标签是否明确。"
            )

    # 题材聚合（只统计合规内容）
    theme_stats = defaultdict(list)
    for r in clean:
        for t in (r["theme"] or "").replace("#", " ").split():
            if t.strip():
                theme_stats[t.strip()].append(r["ctr"])
    if theme_stats:
        ranked = sorted(
            ((k, sum(v) / len(v), len(v)) for k, v in theme_stats.items() if len(v) >= 2),
            key=lambda x: -x[1],
        )
        if ranked:
            out.append("\n**题材平均点击率**（样本≥2，仅合规内容）：")
            for k, avg, n in ranked[:8]:
                out.append(f"  - #{k}  {pct(avg)}  （{n}篇）")

    return out


def main(argv=None):
    argv = list(argv) if argv is not None else []
    c = cfg().get("metrics", {})

    rows = analyze()
    if not rows:
        print("data/metrics.csv 为空。")
        print("\n发布笔记后，把数据填进 data/metrics.csv：")
        print("  post_id, recorded_at, hours_since_publish, impressions, views,")
        print("  cover_ctr, likes, collects, comments, votes, followers_gained, note")
        print("\n在小红书创作者中心看：曝光量、观看量、封面点击率、点赞、收藏、评论")
        return 0

    print("═" * 70)
    print("  数据复盘")
    print("═" * 70)
    print(f"{'ID':<6}{'合规':<6}{'曝光':>8}{'观看':>7}{'点击率':>8}{'投票':>6}"
          f"{'投票率':>8}{'赞':>5}{'藏':>5}{'评':>5}{'粉':>5}  标题")
    print("-" * 70)
    for r in sorted(rows, key=lambda x: -x["ctr"]):
        mark = {"BLOCK": "⛔", "WARN": "!", "PASS": "✓"}[r["compliance"]]
        print(f"{r['id']:<6}{mark:<6}{r['impressions']:>8}{r['views']:>7}"
              f"{pct(r['ctr']):>8}{r['votes']:>6}{pct(r['vote_rate']):>8}"
              f"{r['likes']:>5}{r['collects']:>5}{r['comments']:>5}"
              f"{r['followers']:>5}  {r['title']}")

    clean = [r for r in rows if r["compliance"] != "BLOCK"]
    total_imp = sum(r["impressions"] for r in clean)
    total_views = sum(r["views"] for r in clean)
    avg_ctr = total_views / total_imp if total_imp else 0
    print("-" * 70)
    print(f"合计（仅合规内容）  曝光 {total_imp}  观看 {total_views}  "
          f"平均点击率 {pct(avg_ctr)}")

    ctr_pass = c.get("hook_ctr_pass", 0.05)
    n_pass = sum(1 for r in clean if r["ctr"] >= ctr_pass)
    print(f"钩子合格率 {n_pass}/{len(clean)}（阈值 {pct(ctr_pass)}）")
    n_block = len(rows) - len(clean)
    if n_block:
        print(f"⛔ 已排除 {n_block} 篇违规内容，不计入统计和扩量建议")

    print("\n" + "═" * 70)
    print("  优化建议")
    print("═" * 70)
    for line in suggestions(rows, c):
        print(line)

    print("\n" + "═" * 70)
    print("  下一步")
    print("═" * 70)
    print("运行 `python3 run.py loop` 把高表现题材回流到素材池")
    print("运行 `python3 run.py topics --add \"素材\" \"来源\"` 补充新素材")
    return 0


if __name__ == "__main__":
    sys.exit(main())

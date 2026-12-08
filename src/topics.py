#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""素材入库 + 打分筛选

打分维度（总分 100）：
  情节具体度 30  —— 有无具体时间/数字/对话
  可改写性   25  —— 能否改成「策略选择」而非「立场站队」
  结局空间   20  —— 有无反套路结局的余地
  受众匹配   15  —— 是否贴 25-40 岁女性
  风险扣分  -40  —— 命中高危题材/需站队才能讨论

用法：
  python3 run.py topics                      # 查看素材池
  python3 run.py topics --add "素材文本" "来源"   # 新增一条素材
"""

import re
import sys

from common import (
    append_csv, cfg, next_id, read_csv, rules,
    today, TOPIC_FIELDS, TOPICS_CSV,
)

# 具体性信号
CONCRETE_PATTERNS = [
    r"\d+年", r"\d+个月", r"\d+万", r"\d+块", r"\d+元", r"\d+多",
    r"第[一二三四五六七八九十\d]+天", r"凌晨", r"当晚", r"第二天", r"上周", r"去年",
    r"他说", r"她说", r"对方说", r"回了句", r"说了一句", r"打电话", r"发微信",
    r"借条", r"转账", r"合同", r"签字", r"换了车", r"买房", r"首付",
]

# 受众匹配信号（25-40岁女性）
AUDIENCE_PATTERNS = [
    "结婚", "相亲", "男友", "老公", "婆婆", "闺蜜", "同事", "领导",
    "租房", "房东", "彩礼", "催婚", "怀孕", "孩子", "爸妈", "亲戚",
    "工资", "加班", "辞职", "朋友圈", "借钱", "AA", "聚餐",
]

# 需站队才能讨论（高危）
STANCE_REQUIRED = [
    "谁对谁错", "谁的问题", "该不该", "是不是渣男", "是不是",
    "离婚", "出轨", "家暴", "骗婚", "扶弟魔", "妈宝", "凤凰男",
]

# 有反套路空间
TWIST_PATTERNS = [
    "没想到", "结果", "后来", "反转", "其实", "但是", "却",
]


def score_material(text):
    """返回 (总分, 明细dict)"""
    r = rules()
    detail = {}

    # 情节具体度
    hits = sum(1 for p in CONCRETE_PATTERNS if re.search(p, text))
    detail["具体度"] = min(30, hits * 5)

    # 受众匹配
    aud = sum(1 for p in AUDIENCE_PATTERNS if p in text)
    detail["受众"] = min(15, aud * 5)

    # 结局空间
    tw = sum(1 for p in TWIST_PATTERNS if p in text)
    detail["结局空间"] = min(20, tw * 7)

    # 可改写性：命中站队必需词则扣分
    stance_hits = [p for p in STANCE_REQUIRED if p in text]
    detail["可改写性"] = max(0, 25 - len(stance_hits) * 12)

    # 风险扣分
    risk = 0
    risk_reasons = []
    for item in r.get("high_risk_topics", []):
        if item.get("pattern", "") in text:
            risk += 15
            risk_reasons.append(item["pattern"])
    for item in r.get("group_labels", []):
        if item.get("pattern", "") in text:
            risk += 10
            risk_reasons.append(item["pattern"])
    detail["风险扣分"] = -min(40, risk)
    detail["风险词"] = risk_reasons

    total = sum(v for k, v in detail.items() if k != "风险词")
    return max(0, total), detail


def main(argv=None):
    argv = list(argv) if argv is not None else []

    if argv and argv[0] == "--add":
        if len(argv) < 2:
            print("用法：python3 run.py topics --add \"素材文本\" [来源] [URL]")
            return 1
        raw = argv[1]
        source = argv[2] if len(argv) > 2 else "手动录入"
        url = argv[3] if len(argv) > 3 else ""
        rows = read_csv(TOPICS_CSV)
        total, detail = score_material(raw)
        row = {
            "id": next_id(rows, "T"),
            "created": today(),
            "source": source,
            "source_url": url,
            "raw_material": raw,
            "theme": "",
            "hook_draft": "",
            "score": total,
            "status": "待筛选",
            "note": " ".join(f"{k}{v}" for k, v in detail.items() if k != "风险词"),
        }
        append_csv(TOPICS_CSV, row, TOPIC_FIELDS)
        print(f"✓ 已入库 {row['id']}  得分 {total}")
        for k, v in detail.items():
            print(f"    {k}: {v}")
        if total >= 60:
            print("  → 合格，可进入文案生成（python3 run.py copy）")
        else:
            print("  → 分数偏低，建议补充细节或换素材")
        return 0

    rows = read_csv(TOPICS_CSV)
    if not rows:
        print("素材池为空。")
        print('新增素材：python3 run.py topics --add "素材文本" "来源"')
        return 0

    rows.sort(key=lambda x: -int(x.get("score") or 0))
    print(f"{'ID':<6}{'分数':<6}{'状态':<10}{'来源':<14}素材")
    print("-" * 78)
    for r_ in rows:
        raw = (r_.get("raw_material", "") or "")[:34]
        print(f"{r_.get('id',''):<6}{r_.get('score',''):<6}"
              f"{r_.get('status',''):<10}{r_.get('source','')[:12]:<14}{raw}")

    qualified = [r_ for r_ in rows if int(r_.get("score") or 0) >= 60]
    print(f"\n共 {len(rows)} 条，合格（≥60）{len(qualified)} 条")
    if qualified:
        print(f"下一步：python3 run.py copy  （会为合格的素材生成文案）")
    return 0


if __name__ == "__main__":
    sys.exit(main())

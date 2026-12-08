#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文案生成器 —— 从素材生成「钩子 + 正文 + 三选项 + 三结局」

有 LLM key：自动生成
无 LLM key：输出任务单，你把任务单贴给 AI，把返回的 JSON 存到 data/manual/<topic_id>.json

用法：
  python3 run.py copy              # 为所有合格素材生成
  python3 run.py copy T001         # 指定素材
  python3 run.py copy --manual     # 只输出任务单（不调 LLM）
"""

import json
import sys

from common import (
    append_csv, call_llm, cfg, extract_json, llm_available, next_id,
    read_csv, read_prompt, today, DATA_DIR, POST_FIELDS, POSTS_CSV, TOPICS_CSV,
    write_csv,
)

MANUAL_DIR = DATA_DIR / "manual"


def build_task(topic):
    """生成给 AI 的任务单"""
    sys_prompt = read_prompt("story")
    return sys_prompt, (
        f"请根据以下素材，改写成一篇「人生盲盒」的互动剧情。\n\n"
        f"【原始素材】\n{topic.get('raw_material','')}\n\n"
        f"【来源】{topic.get('source','')}\n\n"
        f"要求：保留素材里的具体细节（时间、数字、原话），"
        f"但人物、对话、结局全部重新设计。不要照搬原文。"
        f"严格按照 JSON 格式输出。"
    )


def save_post(topic, data, posts):
    pid = next_id(posts, "P")
    row = {
        "id": pid,
        "topic_id": topic.get("id", ""),
        "created": today(),
        "title": data.get("title", ""),
        "hook": data.get("hook", ""),
        "body": data.get("body", ""),
        "option_a": data.get("option_a", ""),
        "option_b": data.get("option_b", ""),
        "option_c": data.get("option_c", ""),
        "ending_a": data.get("ending_a", ""),
        "ending_b": data.get("ending_b", ""),
        "ending_c": data.get("ending_c", ""),
        "tags": data.get("tags", ""),
        "cover_path": "",
        "check_status": "未检测",
        "published_at": "",
        "note": "",
    }
    append_csv(POSTS_CSV, row, POST_FIELDS)
    return row


def main(argv=None):
    argv = list(argv) if argv is not None else []
    force_manual = "--manual" in argv
    targets = [a for a in argv if not a.startswith("--")]

    topics = read_csv(TOPICS_CSV)
    if not topics:
        print('素材池为空。先运行：python3 run.py topics --add "素材文本" "来源"')
        return 1

    # 筛选合格且未处理的素材
    posts = read_csv(POSTS_CSV)
    done = {p.get("topic_id") for p in posts}
    candidates = [
        t for t in topics
        if (not targets or t.get("id") in targets)
        and (targets or t.get("id") not in done)
        and (targets or int(t.get("score") or 0) >= 60)
    ]

    if not candidates:
        print("没有待处理的合格素材（分数≥60 且未生成过文案）")
        print("查看素材池：python3 run.py topics")
        return 0

    use_llm = llm_available() and not force_manual
    MANUAL_DIR.mkdir(parents=True, exist_ok=True)

    print(f"待处理 {len(candidates)} 条素材，"
          f"模式：{'LLM 自动生成' if use_llm else '输出任务单（手动）'}\n")

    made = 0
    for t in candidates:
        sys_prompt, user_prompt = build_task(t)
        tid = t.get("id")

        if not use_llm:
            task_file = MANUAL_DIR / f"{tid}-task.md"
            task_file.write_text(
                f"# 素材 {tid} 改写任务单\n\n"
                f"把下面全部内容贴给 AI，然后把返回的 JSON 保存为 "
                f"`data/manual/{tid}.json`\n\n---\n\n"
                f"## 系统提示\n\n{sys_prompt}\n\n---\n\n"
                f"## 用户提示\n\n{user_prompt}\n",
                encoding="utf-8",
            )
            print(f"→ {tid}  任务单已生成：{task_file}")
            continue

        print(f"生成 {tid} ...", end=" ", flush=True)
        raw = call_llm(sys_prompt, user_prompt)
        data = extract_json(raw)
        if not data:
            print("失败（LLM 返回无法解析）")
            (MANUAL_DIR / f"{tid}-raw.txt").write_text(raw or "", encoding="utf-8")
            continue

        row = save_post(t, data, read_csv(POSTS_CSV))
        print(f"✓ {row['id']}  {row['title']}")
        made += 1

    if use_llm:
        print(f"\n共生成 {made} 篇 → data/posts.csv")
        print("下一步：python3 run.py check  （合规检测）")
    else:
        print(f"\n任务单已就绪。拿到 AI 返回后：")
        print(f"  1. 存为 data/manual/<素材ID>.json")
        print(f"  2. 运行 python3 run.py copy --import  导入")
    return 0


def import_manual(argv=None):
    """把 data/manual/*.json 导入 posts.csv"""
    argv = argv or sys.argv[1:]
    topics = {t.get("id"): t for t in read_csv(TOPICS_CSV)}
    posts = read_csv(POSTS_CSV)
    made = 0
    for f in sorted(MANUAL_DIR.glob("*.json")):
        tid = f.stem
        if any(p.get("topic_id") == tid for p in posts):
            print(f"  跳过 {tid}（已导入）")
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            print(f"  ✗ {tid} JSON 解析失败：{e}")
            continue
        row = save_post(topics.get(tid, {"id": tid}), data, read_csv(POSTS_CSV))
        print(f"  ✓ {row['id']}  {row['title']}  ←  {tid}")
        made += 1
    print(f"\n导入 {made} 篇")
    return 0


if __name__ == "__main__":
    if "--import" in sys.argv:
        sys.exit(import_manual())
    sys.exit(main())

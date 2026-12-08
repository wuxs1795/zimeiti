#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布打包器 —— 生成发布清单 + 复制封面

小红书发布必须人工操作（平台限制 + 风控），这里把要发的内容整理成一页，
你照着复制即可。
"""

import shutil
import sys
from pathlib import Path

from common import (
    cfg, read_csv, today, OUTPUT_DIR, POSTS_CSV,
)
from checker import check_post


def main(argv=None):
    argv = list(argv) if argv is not None else []
    c = cfg()
    posts = read_csv(POSTS_CSV)
    if not posts:
        print("data/posts.csv 为空")
        return 1

    target = argv[0] if argv else None
    if target:
        posts = [p for p in posts if p.get("id") == target]
        if not posts:
            print(f"未找到 {target}")
            return 1
    else:
        # 默认只打包未发布的
        posts = [p for p in posts if not p.get("published_at")]
        if not posts:
            print("没有待发布的笔记（全部已发布）")
            print("指定某篇：python3 run.py pack P001")
            return 0

    pack_dir = OUTPUT_DIR / "pack" / today()
    pack_dir.mkdir(parents=True, exist_ok=True)

    for p in posts:
        pid = p.get("id")
        res = check_post(p)

        print("═" * 66)
        print(f"  {pid}  ·  合规状态 {res['status']}")
        print("═" * 66)
        if res["status"] == "BLOCK":
            print("\n⛔ 禁止发布 —— 先修掉这些问题：\n")
            for b in res["blocks"]:
                print(f"  ✗ {b}")
            print("\n修改 data/posts.csv 后重跑 python3 run.py check\n")
            continue

        print(f"\n【标题】\n{p.get('title','')}\n")
        print(f"【封面大字】\n{p.get('hook','')}\n")
        print(f"【正文】\n{p.get('body','')}\n")
        print("【投票选项】")
        print(f"  A  {p.get('option_a','')}")
        print(f"  B  {p.get('option_b','')}")
        print(f"  C  {p.get('option_c','')}\n")
        print(f"【标签】\n{p.get('tags','')}\n")

        if res["warns"]:
            print("【发布前确认】")
            for w in res["warns"]:
                print(f"  ! {w}")
            print()

        print("【发布操作】")
        sc = c.get("schedule", {})
        print(f"  1. 小红书 App → 发布图文 → 选封面图")
        print(f"  2. 标题、正文、标签按上面复制")
        print(f"  3. 加投票贴纸，三个选项按上面填")
        print(f"  4. {'勾选「含AI合成内容」声明' if sc.get('ai_disclosure') else ''}")
        print(f"  5. 时段：工作日 {sc.get('weekday_hours')} 点 / 周末 {sc.get('weekend_hours')} 点")
        print(f"  6. 发完不要自己回评论区")
        print(f"  7. 24h 后把数据填进 data/metrics.csv\n")

        # 复制封面
        cover = p.get("cover_path") or ""
        src = Path(cover) if cover else None
        if not src or not src.exists():
            guess = list((OUTPUT_DIR / "covers").glob(f"{pid}-*.png"))
            src = guess[0] if guess else None
        if src and src.exists():
            dst = pack_dir / f"{pid}-cover{src.suffix}"
            shutil.copy2(src, dst)
            print(f"  封面：{dst}")
        else:
            print(f"  封面：未生成 —— 运行 python3 run.py cover {pid}")

        # 写清单文件
        (pack_dir / f"{pid}.md").write_text(
            f"# {pid} 发布清单 · {today()}\n\n"
            f"合规状态：{res['status']}\n\n"
            f"## 标题\n{p.get('title','')}\n\n"
            f"## 封面大字\n{p.get('hook','')}\n\n"
            f"## 正文\n{p.get('body','')}\n\n"
            f"## 投票选项\n"
            f"- A  {p.get('option_a','')}\n"
            f"- B  {p.get('option_b','')}\n"
            f"- C  {p.get('option_c','')}\n\n"
            f"## 标签\n{p.get('tags','')}\n\n"
            f"## 提示\n" + "\n".join(f"- {w}" for w in res["warns"]) + "\n",
            encoding="utf-8",
        )
        print(f"  清单：{pack_dir / f'{pid}.md'}")
        print()

    print(f"→ 发布包目录：{pack_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

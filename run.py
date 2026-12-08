#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一入口

  python3 run.py topics            1. 素材入库 + 打分
  python3 run.py copy              2. 生成文案
  python3 run.py cover             3. 生成封面
  python3 run.py check             4. 合规检测
  python3 run.py pack              5. 打包发布清单
  python3 run.py analyze           6. 数据复盘
  python3 run.py loop              7. 优化回流
  python3 run.py all               一键跑 2-5

  python3 run.py rules             规则库状态（是否该核查了）
  python3 run.py rules --check     联网核查平台规则，产出变更提案
  python3 run.py rules --apply     应用已审核的提案
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

import analyzer  # noqa: E402
import checker  # noqa: E402
import copywriter  # noqa: E402
import cover  # noqa: E402
import feedback  # noqa: E402
import packer  # noqa: E402
import rulesync  # noqa: E402
import topics  # noqa: E402
from common import (  # noqa: E402
    ensure_csv, METRIC_FIELDS, METRICS_CSV, POST_FIELDS, POSTS_CSV,
    TOPIC_FIELDS, TOPICS_CSV,
)

CMDS = {
    "topics": topics.main,
    "copy": copywriter.main,
    "cover": cover.main,
    "check": checker.main,
    "pack": packer.main,
    "analyze": analyzer.main,
    "loop": feedback.main,
    "rules": rulesync.main,
}

HELP = __doc__


def init_data():
    ensure_csv(TOPICS_CSV, TOPIC_FIELDS)
    ensure_csv(POSTS_CSV, POST_FIELDS)
    ensure_csv(METRICS_CSV, METRIC_FIELDS)


def main():
    init_data()
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(HELP)
        return 0

    cmd = argv[0]
    rest = argv[1:]

    if cmd == "all":
        for name in ("copy", "cover", "check", "pack"):
            print(f"\n{'=' * 66}\n  {name}\n{'=' * 66}")
            rc = CMDS[name](rest)
            if name == "check" and rc:
                print("\n⛔ 存在禁止发布的内容，已中止后续打包")
                return rc
        return 0

    if cmd not in CMDS:
        print(f"未知命令：{cmd}\n")
        print(HELP)
        return 1

    # check/pack 默认处理全部，不把首个参数当 ID
    if cmd in ("check", "pack", "analyze", "loop") and rest and not rest[0].startswith("-"):
        if not rest[0].upper().startswith(("P", "T")):
            rest = []
    elif cmd in ("check", "pack", "analyze", "loop"):
        rest = []

    return CMDS[cmd](rest) or 0

if __name__ == "__main__":
    sys.exit(main())

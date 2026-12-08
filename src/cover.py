#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""封面生成器 —— 纯色底大字报

规范：纯色底 / 黑体粗体 / 不超 14 字 / 文字占画面 55%-70% / 缩到信息流能看清
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from common import cfg, read_csv, slug, OUTPUT_DIR, POSTS_CSV

# 强调色关键词：命中则用红色突出
ACCENT_HINTS = [
    "24小时", "3年", "5年", "30万", "1800", "8000", "45岁", "30岁",
    "一句话", "三年", "五年", "一个月", "当天", "第二天",
]


def pick_font(size):
    c = cfg().get("cover", {})
    for path in c.get("font_candidates", []):
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:  # noqa: BLE001
                continue
    raise RuntimeError(
        "未找到可用中文字体。请在 config/pipeline.yaml 的 cover.font_candidates "
        "中补充字体路径（需支持中文）。"
    )


def wrap_text(text, font, max_width, draw):
    """按像素宽度折行，优先在标点后断行，避免孤字行和语义断裂"""
    # 不宜出现在行首的字（拆开会读不通）
    NO_LINE_START = "的了着过吗呢吧啊么卡"
    lines, cur = [], ""
    for ch in text:
        trial = cur + ch
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] <= max_width or not cur:
            cur = trial
        else:
            if ch in "，。！？、；：」』）" or ch in NO_LINE_START:
                cur = trial
                continue
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)

    # 合并过短的末行（孤字/孤词），把上一行拆一半过来
    if len(lines) >= 2 and len(lines[-1]) <= 2 and len(lines[-2]) >= 4:
        last, prev = lines[-1], lines[-2]
        half = len(prev) // 2
        lines[-2] = prev[:half]
        lines[-1] = prev[half:] + last
    return lines


def fit_font(text, max_width, max_height, max_lines):
    """自适应字号：从大到小试，直到行数和高宽都满足

    竖版封面宽度窄，3 行通常比 2 行字号更大，所以直接按 max_lines 试。
    """
    c = cfg().get("cover", {})
    lo = c.get("min_font_size", 90)
    hi = c.get("max_font_size", 280)
    probe = Image.new("RGB", (10, 10))
    d = ImageDraw.Draw(probe)

    size = hi
    while size >= lo:
        font = pick_font(size)
        lines = wrap_text(text, font, max_width, d)
        line_h = int(size * c.get("line_height_ratio", 1.45))
        total_h = line_h * len(lines)
        widest = max((d.textbbox((0, 0), ln, font=font)[2] for ln in lines), default=0)
        if len(lines) <= max_lines and total_h <= max_height and widest <= max_width:
            return font, lines, line_h
        size -= 6

    font = pick_font(lo)
    lh = int(lo * c.get("line_height_ratio", 1.45))
    return font, wrap_text(text, font, max_width, d), lh


def render(text, out_path, bg=None, accent_words=None):
    c = cfg().get("cover", {})
    W, H = c.get("width", 1242), c.get("height", 1660)
    margin = int(W * c.get("margin_ratio", 0.12))
    max_w = W - margin * 2
    max_h = int(H * 0.70)

    bgs = c.get("backgrounds", ["#F5EFE6"])
    bg_color = bg or bgs[hash(text) % len(bgs)]
    text_color = c.get("text_color", "#1A1A1A")
    accent_color = c.get("accent_color", "#D9383A")

    img = Image.new("RGB", (W, H), bg_color)
    draw = ImageDraw.Draw(img)

    font, lines, line_h = fit_font(text, max_w, max_h, c.get("max_lines", 3))
    total_h = line_h * len(lines)
    y = (H - total_h) // 2

    accent_words = accent_words if accent_words is not None else ACCENT_HINTS

    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        line_w = bbox[2] - bbox[0]
        x = (W - line_w) // 2
        # 逐字符绘制，命中强调词则用红色
        i = 0
        while i < len(line):
            hit = None
            for aw in accent_words:
                if aw and line.startswith(aw, i):
                    hit = aw
                    break
            chunk = hit or line[i]
            color = accent_color if hit else text_color
            draw.text((x, y), chunk, font=font, fill=color)
            cb = draw.textbbox((0, 0), chunk, font=font)
            x += cb[2] - cb[0]
            i += len(chunk)
        y += line_h

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, quality=95)
    return out_path


def main(argv=None):
    argv = list(argv) if argv is not None else []
    c = cfg().get("cover", {})

    if argv and argv[0] == "--text":
        text = argv[1] if len(argv) > 1 else "测试封面"
        out = OUTPUT_DIR / "covers" / f"{slug(text)}.png"
        render(text, out)
        print(f"✓ {out}")
        return 0

    posts = read_csv(POSTS_CSV)
    if not posts:
        print("data/posts.csv 为空 —— 先运行 `python3 run.py copy`")
        return 1

    target = argv[0] if argv else None
    made = 0
    for p in posts:
        if target and p.get("id") != target:
            continue
        text = (p.get("hook") or p.get("title") or "").strip()
        if not text:
            print(f"  跳过 {p.get('id')}：无标题/钩子")
            continue
        if len(text) > c.get("max_chars", 14) + 4:
            print(f"  ! {p.get('id')} 封面文字 {len(text)} 字，建议≤{c.get('max_chars')} 字")
        out = OUTPUT_DIR / "covers" / f"{p.get('id')}-{slug(text)}.png"
        render(text, out)
        print(f"✓ {p.get('id')}  {text}  →  {out.name}")
        made += 1

    print(f"\n共生成 {made} 张封面 → {OUTPUT_DIR / 'covers'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

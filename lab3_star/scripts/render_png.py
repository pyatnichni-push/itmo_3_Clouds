#!/usr/bin/env python3
"""Рендер реального текстового вывода в читаемый PNG (тёмный фон, моноширинный шрифт).

Использование:
  ./scripts/render_png.py --title "docker compose ps" --input raw/ps.txt --output screenshots/01_ps.png
"""
import argparse
import os
from PIL import Image, ImageDraw, ImageFont

DEFAULT_FONT = "/home/gnuser/.local/share/fonts/0xProtoNerdFontMono-Regular.ttf"
FALLBACK_FONTS = [
    "/usr/share/fonts/google-noto-vf/NotoSansMono[wght].ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
]


def pick_font(size):
    for p in [DEFAULT_FONT, *FALLBACK_FONTS]:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--font-size", type=int, default=16)
    ap.add_argument("--max-lines", type=int, default=120)
    args = ap.parse_args()

    with open(args.input, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    # ограничение на очень длинные строки/вывод
    max_lines = args.max_lines
    truncated = len(lines) > max_lines
    lines = lines[:max_lines]
    lines = [ln.replace("\t", "    ") for ln in lines]

    font = pick_font(args.font_size)
    title_font = pick_font(args.font_size + 4)
    line_h = int(args.font_size * 1.45)
    pad = 24
    title_h = (args.font_size + 4) + 28

    tmp = Image.new("RGB", (10, 10))
    d = ImageDraw.Draw(tmp)
    title_w = d.textlength(args.title, font=title_font)
    body_w = max([d.textlength(ln, font=font) for ln in lines] + [200])
    width = int(max(title_w, body_w) + pad * 2)
    height = int(pad * 2 + title_h + line_h * (len(lines) + (1 if truncated else 0)))

    bg = (18, 20, 26)
    fg = (220, 224, 232)
    title_fg = (126, 231, 135)
    accent = (60, 70, 90)

    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, width, title_h + pad // 2], fill=(28, 32, 42))
    draw.text((pad, pad - 6), args.title, font=title_font, fill=title_fg)
    draw.line([0, title_h + pad // 2, width, title_h + pad // 2], fill=accent, width=1)

    y = title_h + pad // 2 + 12
    for ln in lines:
        draw.text((pad, y), ln, font=font, fill=fg)
        y += line_h
    if truncated:
        draw.text((pad, y), f"... (truncated, see raw file)", font=font, fill=(150, 150, 160))

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    img.save(args.output)
    print(f"saved {args.output} ({width}x{height}, {len(lines)} lines)")


if __name__ == "__main__":
    main()

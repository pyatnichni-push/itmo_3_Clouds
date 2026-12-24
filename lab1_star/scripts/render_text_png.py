#!/usr/bin/env python3
"""Render a real text log as a dark, monospace PNG screenshot.

No content is invented: every body line comes verbatim from --in.
Long lines are wrapped only for display.
"""
import argparse
import textwrap
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    "/usr/share/fonts/google-noto-vf/NotoSansMono[wght].ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/liberation-mono-fonts/LiberationMono-Regular.ttf",
]


def pick_font(size: int):
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def color_for(line: str, is_header: bool):
    if is_header:
        return (148, 163, 184)
    if line.startswith("#"):
        return (148, 163, 184)
    if line.startswith(("HTTP/2 2", "HTTP/1.1 2")):
        return (134, 239, 172)
    if line.startswith(("HTTP/2 3", "HTTP/1.1 3")):
        return (253, 224, 71)
    if line.startswith(("HTTP/2 4", "HTTP/1.1 4", "HTTP/2 5", "HTTP/1.1 5")):
        return (252, 165, 165)
    if " -> " in line and ("200 " in line or "301 " in line or "401 " in line or "403 " in line or "303 " in line):
        return (224, 231, 255)
    if line.startswith("root_match="):
        return (253, 224, 71)
    return (229, 231, 235)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", dest="out", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--width", type=int, default=128)
    ap.add_argument("--max-lines", type=int, default=0, help="0 = no truncation")
    args = ap.parse_args()

    raw_lines = Path(args.inp).read_text(encoding="utf-8", errors="replace").splitlines()
    if args.max_lines and len(raw_lines) > args.max_lines:
        raw_lines = raw_lines[: args.max_lines] + [f"... (truncated for screenshot; full log: {args.inp})"]

    lines = []
    for original in raw_lines:
        wrapped = textwrap.wrap(
            original,
            width=args.width,
            replace_whitespace=False,
            drop_whitespace=False,
            break_long_words=True,
            break_on_hyphens=False,
        ) or [""]
        for idx, piece in enumerate(wrapped):
            lines.append((piece, idx == 0, original.startswith("#") and idx == 0))

    font_size = 18
    font = pick_font(font_size)
    title_font = pick_font(24)
    small_font = pick_font(14)
    line_h = 26
    margin_x = 34
    top = 92

    char_w = max(font.getlength("M"), 1)
    body_w = int(max(char_w * args.width, max((font.getlength(l[0]) for l in lines), default=0)))
    width = max(980, min(1900, body_w + margin_x * 2))
    height = top + len(lines) * line_h + 44

    img = Image.new("RGB", (width, height), (11, 16, 32))
    draw = ImageDraw.Draw(img)

    # Top bar
    draw.rectangle([(0, 0), (width, 66)], fill=(17, 24, 46))
    draw.text((margin_x, 14), args.title, font=title_font, fill=(125, 211, 252))
    subtitle = f"source: {args.inp}  |  rendered: {datetime.now().astimezone().isoformat(timespec='seconds')}"
    draw.text((margin_x, 44), subtitle, font=small_font, fill=(148, 163, 184))
    draw.line([(0, 66), (width, 66)], fill=(51, 65, 85), width=1)

    y = top
    for text, first_piece, is_comment in lines:
        color = color_for(text, is_comment and first_piece)
        draw.text((margin_x, y), text, font=font, fill=color)
        y += line_h

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    print(f"wrote {out_path} ({width}x{height}, {len(lines)} display lines)")


if __name__ == "__main__":
    main()

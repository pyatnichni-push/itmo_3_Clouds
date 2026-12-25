#!/usr/bin/env python3
"""Собирает PNG-скриншоты lab3_star из реальных логов raw/ в виде терминальной сессии.

Локальные скрины (01-05) строятся по raw/*.log, GitHub-скрины (06-08) — по
выдержкам из логов `gh run view --log` в raw/github/*_log_excerpt.txt.
Служебные заголовки не добавляются: на картинке приглашение shell с командой
и реальный вывод.
"""
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw"
OUT = ROOT / "screenshots"

REGULAR_FONTS = [
    "/usr/share/fonts/liberation-mono-fonts/LiberationMono-Regular.ttf",
    "/usr/share/fonts/google-noto-vf/NotoSansMono[wght].ttf",
]
BOLD_FONTS = [
    "/usr/share/fonts/liberation-mono-fonts/LiberationMono-Bold.ttf",
    "/usr/share/fonts/google-noto-vf/NotoSansMono[wght].ttf",
]

BG = (30, 30, 46)
BAR = (24, 24, 37)
FG = (205, 214, 244)
DIM = (108, 112, 134)
GREEN = (166, 227, 161)
RED = (243, 139, 168)
YELLOW = (249, 226, 175)
BLUE = (137, 180, 250)
CYAN = (137, 220, 235)

PROMPT_USER = "gnuser@apc"
PROMPT_DIR = "~/itmo_3_Clouds"
TITLE = "gnuser@apc: ~/itmo_3_Clouds"
TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T[\d:.]+Z)\s(.*)$")


def pick_font(candidates, size):
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()


def prompt_segments(command, first):
    if first:
        return [
            (PROMPT_USER, GREEN, True),
            (":", FG, False),
            (PROMPT_DIR, BLUE, True),
            ("$ ", FG, True),
            (command, FG, False),
        ]
    return [("> ", BLUE, True), (command, FG, False)]


def split_at_spaces(text, width):
    if len(text) <= width:
        return [text]
    chunks = []
    rest = text
    while len(rest) > width:
        cut = rest.rfind(" ", 1, width + 1)
        if cut <= 0:
            cut = width
        chunks.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest:
        chunks.append(rest)
    return chunks


def command_rows(payload, max_cols):
    prefix_len = len(PROMPT_USER) + 1 + len(PROMPT_DIR) + 2
    rows = []
    for i, cl in enumerate(payload.split("\n")):
        if i == 0:
            head = split_at_spaces(cl, max_cols - prefix_len)[0]
            rows.append(prompt_segments(head, True))
            rest = cl[len(head):].lstrip()
        else:
            head = split_at_spaces(cl, max_cols - 2)[0]
            rows.append(prompt_segments(head, False))
            rest = cl[len(head):].lstrip()
        while rest:
            chunks = split_at_spaces(rest, max_cols)
            rows.append([(chunks[0], FG, False)])
            rest = rest[len(chunks[0]):].lstrip()
    return rows


def color_for(line):
    s = line.strip()
    if re.match(r"^HTTP/\d(?:\.\d)?\s+2\d\d", s):
        return GREEN
    if re.match(r"^HTTP/\d(?:\.\d)?\s+[45]\d\d", s):
        return RED
    if s.startswith("##[error]") or "Unable to resolve" in s:
        return RED
    if s.startswith("Total:"):
        return RED
    if s.startswith(("│ brotli-libs", "│ libcrypto3", "│ libssl3")):
        return RED
    if "OperationalError" in s or "dependency failed" in s or s.startswith("ERROR:"):
        return RED
    if "is unhealthy" in s or "(unhealthy)" in s or "unhealthy" in s.split() or "WARN:" in s:
        return RED
    if " Error dependency" in s or "timeout waiting" in s:
        return RED
    if "(health: starting)" in s:
        return YELLOW
    if "(healthy)" in s or s.endswith(" Healthy ") or "Health=healthy" in s:
        return GREEN
    if s.endswith(" Healthy") or " Started " in s:
        return GREEN
    if s.startswith("=== Step") or s.startswith("--- POST-ROLLBACK"):
        return CYAN
    if s.startswith(("BEFORE_ROLLBACK", "CONFIRMED")):
        return YELLOW
    if s.startswith(("ROLLBACK_TIME", "ROLLBACK_OK", "ROLLBACK_LIVE_CHECK_OK")):
        return GREEN
    if s.startswith("Skipping ") or s.startswith("CONFIRMED"):
        return YELLOW
    if s.startswith('{"database":"ok"') or '"status":"ok"' in s:
        return GREEN
    if re.match(r'^\[\{"id":\d+', s):
        return GREEN
    if s.startswith("Pushed ghcr"):
        return GREEN
    if s.startswith("=== Deploying"):
        return CYAN
    if s.startswith("Time=") or s.startswith("Finished"):
        return FG
    return FG


def read_raw(name):
    return (RAW / name).read_text(encoding="utf-8", errors="replace")


def trim_blank(text):
    lines = text.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def render(name, blocks, max_cols=150, font_size=13):
    font = pick_font(REGULAR_FONTS, font_size)
    bold_font = pick_font(BOLD_FONTS, font_size)
    title_font = pick_font(REGULAR_FONTS, 13)

    line_h = int(font_size * 1.45)
    header_h = 34
    pad_x = 22
    pad_top = 16
    pad_bottom = 20

    rows = []
    for kind, payload in blocks:
        if kind == "cmd":
            rows.extend(command_rows(payload, max_cols))
        elif kind == "out":
            text = payload.expandtabs(8)
            for raw_line in text.split("\n"):
                line = re.sub(r"\x1b\[[0-9;]*m", "", raw_line)
                color = color_for(line)
                if len(line) <= max_cols:
                    m = TS_RE.match(line)
                    if m:
                        rows.append([(m.group(1), DIM, False), (" " + m.group(2), color, False)])
                    else:
                        rows.append([(line, color, False)])
                else:
                    for i in range(0, len(line), max_cols):
                        rows.append([(line[i:i + max_cols], color, False)])
        elif kind == "blank":
            rows.append([("", FG, False)])
        else:
            raise ValueError(kind)

    char_w = max(font.getlength("M"), 1.0)
    max_chars = max((sum(len(s[0]) for s in line) for line in rows), default=40)
    title_w = title_font.getlength(TITLE)
    width = int(max(max_chars * char_w + pad_x * 2, title_w + pad_x * 4, 620))
    height = header_h + pad_top + len(rows) * line_h + pad_bottom

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle([(0, 0), (width, header_h)], fill=BAR)
    draw.line([(0, header_h - 1), (width, header_h - 1)], fill=(49, 50, 68), width=1)
    draw.text(((width - title_w) / 2, 9), TITLE, font=title_font, fill=DIM)

    y = header_h + pad_top
    for line in rows:
        x = pad_x
        for text, color, bold in line:
            if text:
                f = bold_font if bold else font
                draw.text((x, y), text, font=f, fill=color)
                x += font.getlength(text)
        y += line_h

    path = OUT / name
    OUT.mkdir(parents=True, exist_ok=True)
    img.save(path, "PNG")
    print(f"wrote {path.relative_to(ROOT)} ({width}x{height}, {len(rows)} lines)")


def main():
    # 01: контейнеры после up --wait и health через frontend
    render(
        "01_compose_ps_health.png",
        [
            ("cmd", "docker compose -p lab3_star -f lab3_star/docker-compose.yml ps"),
            ("out", trim_blank(read_raw("04_ps.log"))),
            ("blank", None),
            ("cmd", "curl -fsS http://localhost:18086/api/health"),
            ("out", trim_blank(read_raw("05_health.log"))),
        ],
        max_cols=170,
        font_size=13,
    )

    # 02: живые запросы к API через frontend
    render(
        "02_curl_notes_and_frontend.png",
        [
            ("cmd", "curl -fsS -X POST -H 'Content-Type: application/json' "
                    "-d '{\"text\":\"локальная проверка lab3_star\"}' "
                    "http://localhost:18086/api/notes"),
            ("out", trim_blank(read_raw("06_post_note.log"))),
            ("blank", None),
            ("cmd", "curl -fsS http://localhost:18086/api/notes"),
            ("out", trim_blank(read_raw("07_get_notes.log"))),
            ("blank", None),
            ("cmd", "curl -I -sS http://localhost:18086/"),
            ("out", trim_blank(read_raw("08_index_head.log"))),
        ],
        max_cols=150,
        font_size=13,
    )

    # 03-04: локальный откат good/bad (один вывод, разрезанный на два скрина)
    rollback = trim_blank(read_raw("11_rollback.log"))
    split_at = rollback.index("=== Step 2/2:")
    step1 = rollback[:split_at].rstrip()
    step2 = rollback[split_at:].rstrip()
    rollback_cmd = (
        "SKIP_PULL=1 BAD_WAIT_TIMEOUT=20 \\\n"
        "  BACKEND_REPO=lab3-star-backend FRONTEND_REPO=lab3-star-frontend \\\n"
        "  bash lab3_star/scripts/rollback.sh good bad"
    )
    render(
        "03_rollback_before_bad.png",
        [("cmd", rollback_cmd), ("out", step1)],
        max_cols=170,
        font_size=13,
    )
    render(
        "04_rollback_after_time.png",
        [("out", step2)],
        max_cols=170,
        font_size=13,
    )

    # 05: локальные образы
    render(
        "05_local_images.png",
        [
            ("cmd", "docker images --format '{{.Repository}}:{{.Tag}}\\t{{.Size}}\\t{{.ID}}' "
                    "| grep -E 'lab3-star|postgres|python'"),
            ("out", trim_blank(read_raw("02_images.log"))),
            ("blank", None),
            ("cmd", "docker images --format '{{.Repository}}:{{.Tag}}\\t{{.Size}}' "
                    "| grep lab3-star"),
            ("out", trim_blank(read_raw("10_local_tags.log"))),
        ],
        max_cols=150,
        font_size=13,
    )

    # 06: откат в GitHub Actions (run 51662782595)
    render(
        "06_github_rollback_bad_to_good.png",
        [
            ("cmd", "gh run view 51662782595 --repo pyatnichni-push/itmo_3_Clouds --log "
                    "| grep -E 'Step [12]/2|is unhealthy|BEFORE_ROLLBACK|CONFIRMED|POST-ROLLBACK|"
                    "\"database\"|verification note|ROLLBACK_OK|ROLLBACK_TIME|ROLLBACK_LIVE_CHECK_OK$' "
                    "| cut -f3-"),
            ("out", trim_blank(read_raw("github/06_rollback_log_excerpt.txt"))),
        ],
        max_cols=200,
        font_size=13,
    )

    # 07: сломанный релиз 2f75a333 (run 51662276041)
    render(
        "07_github_bad_release_failed_deploy.png",
        [
            ("cmd", "gh run view 51662276041 --repo pyatnichni-push/itmo_3_Clouds --log "
                    "| grep -E 'Pushed ghcr|=== Deploying|dependency failed|OperationalError|"
                    "Process completed' | cut -f3-"),
            ("out", trim_blank(read_raw("github/07_bad_release_log_excerpt.txt"))),
        ],
        max_cols=235,
        font_size=12,
    )

    # 08: Trivy-гейт — три прогона (setup-trivy, nginx 1.27, nginx 1.29)
    render(
        "08_github_trivy_gate.png",
        [
            ("cmd", "gh run view 51659825067 --repo pyatnichni-push/itmo_3_Clouds --log "
                    "| grep 'Unable to resolve' | cut -f3-"),
            ("out", trim_blank(read_raw("github/08a_setup_trivy_log_excerpt.txt"))),
            ("blank", None),
            ("cmd", "gh run view 51660058822 --repo pyatnichni-push/itmo_3_Clouds --log "
                    "| grep -E 'frontend:.*alpine|Total:|brotli-libs|libcrypto3|libssl3|"
                    "Process completed' | cut -f3-"),
            ("out", trim_blank(read_raw("github/08b_trivy_127_log_excerpt.txt"))),
            ("blank", None),
            ("cmd", "gh run view 51660660052 --repo pyatnichni-push/itmo_3_Clouds --log "
                    "| grep -E 'frontend:.*alpine|Total:|brotli-libs|Process completed' "
                    "| cut -f3-"),
            ("out", trim_blank(read_raw("github/08c_trivy_129_log_excerpt.txt"))),
        ],
        max_cols=200,
        font_size=12,
    )


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Собирает PNG-скриншоты lab2_star из реальных логов raw/ в виде терминальной сессии.

Для каждого скриншота печатается приглашение shell с командой и реальный вывод
из raw/*.txt. Описательные заголовки и служебные пометки не добавляются.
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
    "/home/gnuser/.local/share/fonts/0xProtoNerdFontMono-Regular.ttf",
]
BOLD_FONTS = [
    "/usr/share/fonts/liberation-mono-fonts/LiberationMono-Bold.ttf",
    "/usr/share/fonts/google-noto-vf/NotoSansMono[wght].ttf",
    "/home/gnuser/.local/share/fonts/0xProtoNerdFontMono-Regular.ttf",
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
PROMPT_DIR = "~/itmo_3_Clouds/lab2_star"
TITLE = "gnuser@apc: ~/itmo_3_Clouds/lab2_star"


def pick_font(candidates, size):
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()


def wrap_segments(segments, width):
    lines = [[]]
    used = 0
    for text, color, bold in segments:
        rest = text
        while rest:
            room = width - used
            if room <= 0:
                lines.append([])
                used = 0
                room = width
            chunk, rest = rest[:room], rest[room:]
            lines[-1].append((chunk, color, bold))
            used += len(chunk)
    return lines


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
    """Режет строку по пробелам, чтобы не ломать слова посреди токена."""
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
    """Возвращает готовые строки-сегменты для команды (включая переносы)."""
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
    if s.startswith(("HTTP/1.1 2", "HTTP/2 2")):
        return GREEN
    if s.startswith(("HTTP/1.1 4", "HTTP/1.1 5", "HTTP/2 4", "HTTP/2 5")):
        return RED
    if s.startswith("=== "):
        return CYAN
    if s.startswith("result:"):
        return GREEN if s.endswith("OK") else RED
    if s.startswith("status codes:"):
        return RED if ("502=" in s or "503=" in s) else GREEN
    if s.startswith("elapsed="):
        return YELLOW
    if "dependency failed" in s or "failed to start" in s or s.startswith("Error "):
        return RED
    if " Error " in s or "DEGRADED" in s or "OperationalError" in s:
        return RED
    if '"error"' in s or '"detail"' in s:
        return RED
    if "ExitCode=137" in s or "OOMKilled=true" in s:
        return RED
    if "(unhealthy)" in s or "is unhealthy" in s:
        return RED
    if s.endswith(" oom") or re.match(r"^\d+ (oom|die|exec_die)$", s):
        return RED
    if re.match(r"^\d+ start$", s):
        return GREEN
    if "(health: starting)" in s:
        return YELLOW
    if "(healthy)" in s or s.endswith(" Healthy"):
        return GREEN
    if re.search(r"RestartCount=[1-9]", s):
        return YELLOW
    if s.startswith("{\"database\":\"up\""):
        return GREEN
    if re.match(r"^11\s+\S+\s+200\s+530\s", s):
        return YELLOW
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


def render(name, blocks, max_cols=132, font_size=15):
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
                color = color_for(raw_line)
                for i in range(0, max(len(raw_line), 1), max_cols):
                    rows.append([(raw_line[i:i + max_cols], color, False)])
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


def split_prompt_file(text):
    blocks = []
    cur_cmd, cur_out = None, []
    for ln in text.splitlines():
        if ln.startswith("$ "):
            if cur_cmd is not None:
                blocks.append((cur_cmd, trim_blank("\n".join(cur_out))))
            cur_cmd, cur_out = ln[2:], []
        elif cur_cmd is not None:
            cur_out.append(ln)
    if cur_cmd is not None:
        blocks.append((cur_cmd, trim_blank("\n".join(cur_out))))
    return blocks


def section(text, start_marker, end_marker=None):
    i = text.index(start_marker) + len(start_marker)
    if end_marker is None:
        return text[i:]
    j = text.index(end_marker, i)
    return text[i:j]


def main():
    # 01: compose config
    render(
        "01_compose_config.png",
        [
            ("cmd", "docker compose -p lab2_star config"),
            ("out", read_raw("final_compose_config.txt")),
        ],
        max_cols=124,
        font_size=14,
    )

    # 02: up --wait, ps, inspect
    inspect_loop = (
        "for c in lab2_star-db-1 lab2_star-backend-1 lab2_star-frontend-1; do\n"
        "  docker inspect -f '{{.Name}} Status={{.State.Status}} "
        "Health={{.State.Health.Status}} RestartCount={{.RestartCount}} "
        "OOMKilled={{.State.OOMKilled}} NanoCpus={{.HostConfig.NanoCpus}} "
        "Memory={{.HostConfig.Memory}} MemorySwap={{.HostConfig.MemorySwap}}' \"$c\"\n"
        "done"
    )
    b = [
        ("cmd", "docker compose -p lab2_star up -d --wait"),
        ("out", trim_blank(read_raw("final_clean_up.txt"))),
        ("blank", None),
        ("cmd", "docker compose -p lab2_star ps"),
        ("out", trim_blank(read_raw("final_clean_ps.txt"))),
        ("blank", None),
        ("cmd", inspect_loop),
        ("out", trim_blank(read_raw("final_clean_inspect.txt"))),
    ]
    render("02_compose_up_ps_inspect.png", b, max_cols=170, font_size=13)

    # 03: heal_check (55 проверок)
    s03 = read_raw("screen_03.txt").splitlines()
    assert s03[0].startswith("$ scripts/heal_check.sh")
    render(
        "03_self_healing_check.png",
        [
            ("cmd", "scripts/heal_check.sh http://127.0.0.1:18085 30 0.5"),
            ("out", "\n".join(s03[1:])),
        ],
        max_cols=132,
    )

    # 04: краш postgres, рестарт, recovery, логи
    crash = read_raw("final_heal_crash.txt")
    crash_tail = crash.split("kill_exit=", 1)[1].strip()
    crash_out = crash.splitlines()[-1].split("kill_exit=", 1)[0]
    ps_after = read_raw("final_heal_ps_after.txt")
    ps_lines = [ln for ln in ps_after.splitlines() if not ln.startswith("--- ")]
    ps_out = trim_blank("\n".join(ps_lines[:-1]))
    inspect_2s = ps_after.splitlines()[-1]
    before = read_raw("final_heal_inspect_before.txt").strip()
    after = read_raw("final_heal_inspect_after.txt").strip()
    db_logs = trim_blank(read_raw("final_heal_db_logs.txt"))
    blocks04 = [
        ("cmd", "docker inspect -f 'BEFORE db: RestartCount={{.RestartCount}} "
                "OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}} "
                "Status={{.State.Status}}' lab2_star-db-1"),
        ("out", before),
        ("blank", None),
        ("cmd", "docker exec -u postgres lab2_star-db-1 pg_ctl "
                "-D /var/lib/postgresql/data -m immediate stop"),
        ("out", crash_out),
        ("cmd", 'echo "kill_exit=$?"'),
        ("out", "kill_exit=" + crash_tail),
        ("blank", None),
        ("cmd", "docker compose -p lab2_star ps"),
        ("out", ps_out),
        ("cmd", "docker inspect -f 'RestartCount={{.RestartCount}} "
                "Status={{.State.Status}} OOMKilled={{.State.OOMKilled}} "
                "ExitCode={{.State.ExitCode}}' lab2_star-db-1"),
        ("out", inspect_2s),
        ("blank", None),
        ("cmd", "docker inspect -f 'AFTER db: RestartCount={{.RestartCount}} "
                "OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}} "
                "Status={{.State.Status}} StartedAt={{.State.StartedAt}}' lab2_star-db-1"),
        ("out", after),
        ("blank", None),
        ("cmd", "docker logs lab2_star-db-1"),
        ("out", db_logs),
    ]
    render("04_self_healing_restart_recovery.png", blocks04, max_cols=190, font_size=14)

    # 05: ручной stop db -> 503 JSON -> start -> 200
    t18 = read_raw("18_503_check.txt")
    stop_out = t18.splitlines()[1].strip()
    health503 = trim_blank(section(t18, "--- curl /api/health ---", "--- curl /api/notes ---"))
    notes503 = trim_blank(section(t18, "--- curl /api/notes ---", "--- start db ---"))
    start_out = section(t18, "--- start db ---", "--- after start ---").strip().splitlines()[0]
    health200 = trim_blank(section(t18, "--- after start ---"))
    render(
        "05_db_down_503_json.png",
        [
            ("cmd", "docker stop lab2_star-db-1"),
            ("out", stop_out),
            ("cmd", "curl -sS -i -w '\\nelapsed=%{time_total}s\\n' "
                    "http://127.0.0.1:18085/api/health"),
            ("out", health503),
            ("blank", None),
            ("cmd", "curl -sS -i -w '\\nelapsed=%{time_total}s\\n' "
                    "http://127.0.0.1:18085/api/notes"),
            ("out", notes503),
            ("blank", None),
            ("cmd", "docker start lab2_star-db-1"),
            ("out", start_out),
            ("cmd", "curl -sS -i http://127.0.0.1:18085/api/health"),
            ("out", health200),
        ],
        max_cols=150,
        font_size=14,
    )

    # 06: финальный стабильный прогон
    def first_stats_sample(raw_name):
        text = read_raw(raw_name)
        part = section(text, "--- sample 1", "--- sample 2")
        return "\n".join(ln for ln in part.splitlines() if "\t" in ln)

    stats_get = first_stats_sample("final_stats_get.txt")
    stats_post = first_stats_sample("final_stats_post.txt")
    stats_prompt = (
        "docker stats --no-stream --format "
        "'{{.Name}}\\t{{.CPUPerc}}\\t{{.MemUsage}}\\t{{.MemPerc}}' "
        "lab2_star-backend-1 lab2_star-db-1 lab2_star-frontend-1"
    )
    render(
        "06_stable_load_results.png",
        [
            ("cmd", "scripts/load_test.py --url http://127.0.0.1:18085/api/notes "
                    "-n 300 -c 20 --label final-get"),
            ("out", trim_blank(read_raw("final_load_get.txt"))),
            ("blank", None),
            ("cmd", stats_prompt),
            ("out", stats_get),
            ("blank", None),
            ("cmd", "scripts/load_test.py --url http://127.0.0.1:18085/api/notes "
                    "-n 200 -c 10 --method POST --label final-post"),
            ("out", trim_blank(read_raw("final_load_post.txt"))),
            ("blank", None),
            ("cmd", stats_prompt),
            ("out", stats_post),
        ],
        max_cols=190,
        font_size=13,
    )

    # 07: cgroup после финального прогона
    render(
        "07_stable_limits_cgroup.png",
        [
            ("cmd", "scripts/cgroup_stats.sh lab2_star-backend-1 lab2_star-db-1 "
                    "lab2_star-frontend-1"),
            ("out", trim_blank(read_raw("final_cgroup_after.txt"))),
        ],
        max_cols=140,
        font_size=13,
    )

    # 08: тесные лимиты, GET под нагрузкой
    def backend_cgroup(raw_name):
        text = read_raw(raw_name)
        part = section(text, "--- lab2_star-backend-1 ---", "--- lab2_star-db-1 ---")
        return "--- lab2_star-backend-1 ---" + part.rstrip()

    cg_prompt = "scripts/cgroup_stats.sh lab2_star-backend-1"
    render(
        "08_tight_load_throttling.png",
        [
            ("cmd", cg_prompt),
            ("out", backend_cgroup("09_cgroup_tight_before.txt")),
            ("blank", None),
            ("cmd", "scripts/load_test.py --url http://127.0.0.1:18085/api/notes "
                    "-n 100 -c 10 --timeout 40 --label tight-get"),
            ("out", trim_blank(read_raw("09_load_tight_get.txt"))),
            ("blank", None),
            ("cmd", cg_prompt),
            ("out", backend_cgroup("09_cgroup_tight_after_get.txt")),
        ],
        max_cols=150,
        font_size=14,
    )

    # 09: OOM на крупных POST
    watch = read_raw("11_tight_oom_watch.txt")
    s16 = section(watch, "--- sample 16", "--- sample 17")
    stats16 = "\n".join(ln for ln in s16.splitlines() if "\t" in ln)
    stats_prompt9 = (
        "docker stats --no-stream --format "
        "'{{.Name}}\\t{{.CPUPerc}}\\t{{.MemUsage}}\\t{{.MemPerc}}' "
        "lab2_star-backend-1 lab2_star-db-1 lab2_star-frontend-1"
    )
    render(
        "09_tight_oom_restart.png",
        [
            ("cmd", "scripts/load_test.py --url http://127.0.0.1:18085/api/notes "
                    "-n 16 -c 8 --method POST --text-size 2000000 --label tight-oom"),
            ("out", trim_blank(read_raw("11_load_tight_oom.txt"))),
            ("blank", None),
            ("cmd", "scripts/load_test.py --url http://127.0.0.1:18085/api/notes "
                    "-n 8 -c 8 --method POST --text-size 2000000 --label tight-oom-2"),
            ("out", trim_blank(read_raw("12_load_tight_oom.txt"))),
            ("blank", None),
            ("cmd", "docker events --filter container=lab2_star-backend-1 "
                    "--since 1798141550 --until 1798141600 "
                    "--format '{{.Time}} {{.Action}}'"),
            ("out", read_raw("12_events_tight_oom.txt")),
            ("blank", None),
            ("cmd", "docker inspect -f '{{.Name}} RestartCount={{.RestartCount}} "
                    "OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}} "
                    "Status={{.State.Status}}' lab2_star-backend-1"),
            ("out", read_raw("12_tight_oom_inspect.txt").strip()),
            ("cmd", stats_prompt9),
            ("out", stats16),
        ],
        max_cols=200,
        font_size=13,
    )

    # 10: 32 MiB на backend — не стартует
    failed = read_raw("08_tight_backend_32m_failed_inspect.txt").splitlines()
    health_json = failed[1].strip() if len(failed) > 1 else ""
    health_json = re.sub(r"\s+", "", health_json)
    inspect_loop10 = (
        "for c in lab2_star-backend-1 lab2_star-db-1 lab2_star-frontend-1; do\n"
        "  docker inspect -f '{{.Name}} RestartCount={{.RestartCount}} "
        "OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}} "
        "Status={{.State.Status}} NanoCpus={{.HostConfig.NanoCpus}} "
        "Memory={{.HostConfig.Memory}}' \"$c\"\n"
        "done"
    )
    compose_tight = "docker compose -p lab2_star -f docker-compose.yml -f docker-compose.tight.yml"
    render(
        "10_tight_32m_not_starting.png",
        [
            ("cmd", compose_tight + " up -d"),
            ("out", trim_blank(read_raw("08_tight_up.txt"))),
            ("blank", None),
            ("cmd", compose_tight + " ps"),
            ("out", trim_blank(read_raw("08_tight_ps_initial.txt"))),
            ("blank", None),
            ("cmd", inspect_loop10),
            ("out", trim_blank(read_raw("08_tight_inspect_initial.txt"))),
            ("blank", None),
            ("cmd", "docker inspect -f '{{.Name}} RestartCount={{.RestartCount}} "
                    "OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}} "
                    "Status={{.State.Status}}' lab2_star-backend-1"),
            ("out", failed[0]),
            ("cmd", "docker inspect --format '{{json .State.Health}}' lab2_star-backend-1"),
            ("out", health_json),
        ],
        max_cols=180,
        font_size=13,
    )

    # 11: сводная таблица
    render(
        "11_tight_vs_stable_summary.png",
        [
            ("cmd", "cat raw/summary_table.txt"),
            ("out", read_raw("summary_table.txt").rstrip("\n")),
        ],
        max_cols=120,
        font_size=14,
    )


if __name__ == "__main__":
    main()

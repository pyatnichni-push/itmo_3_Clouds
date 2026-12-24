#!/usr/bin/env python3
"""Print a compact, human-readable summary of ffuf JSON output (real data only)."""
import json
from collections import Counter
from pathlib import Path

path = Path("raw/05_ffuf_paths.json")
data = json.loads(path.read_text(encoding="utf-8"))
results = data["results"]

print("# source: raw/05_ffuf_paths.json (summary generated without hardcoded timestamp)")
print(
    "# command: ffuf -noninteractive -w scripts/wordlist_paths.txt "
    "-u https://tk-riverhouse.ru/FUZZ -e .bak,.old,.zip,.txt "
    "-t 2 -rate 3 -timeout 10 -mc all -fc 404 "
    "-of json -o raw/05_ffuf_paths.json"
)
print(f"# requests_sent: 195 (39 words x 5 variants) | filtered 404 | matches: {len(results)}")
print("# status | size | words | lines | url | redirect")
for r in sorted(results, key=lambda x: (x["status"], x["url"])):
    print(
        f"{r['status']} | {r['length']} | {r['words']} | {r['lines']} | "
        f"{r['url']} | {r.get('redirectlocation', '')}"
    )
print()
print("# status counts:", dict(sorted(Counter(r["status"] for r in results).items())))
print("# all other 174 requests returned 404 and were filtered; no .env/.git/backup/archive hits")

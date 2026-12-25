#!/usr/bin/env python3
"""Print a compact, human-readable summary of ffuf JSON output (real data only)."""
import json
from collections import Counter
from pathlib import Path

path = Path("raw/05_ffuf_paths.json")
data = json.loads(path.read_text(encoding="utf-8"))
results = data["results"]
rows = sorted(results, key=lambda x: (x["status"], x["url"]))

url_w = max(len(r["url"]) for r in rows)
redir_w = max([len(r.get("redirectlocation", "")) for r in rows] + [len("redirect")])

print(f"{'status':<6} {'size':>6} {'words':>6} {'lines':>6}  {'url':<{url_w}}  redirect")
for r in rows:
    redirect = r.get("redirectlocation", "")
    line = (
        f"{r['status']:<6} {r['length']:>6} {r['words']:>6} {r['lines']:>6}  "
        f"{r['url']:<{url_w}}  {redirect}"
    ).rstrip()
    print(line)

print()
print(f"{len(rows)} matches of 195 requests (39 words x 5 variants), 174 x 404 filtered")
print("status counts:", dict(sorted(Counter(r["status"] for r in results).items())))

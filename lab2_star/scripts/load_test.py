#!/usr/bin/env python3
"""Нагрузочный тест только на стандартной библиотеке Python.

Использование:
  ./scripts/load_test.py --url http://127.0.0.1:18085/api/notes -n 200 -c 10
  ./scripts/load_test.py --url http://127.0.0.1:18085/api/health -n 500 -c 20
  ./scripts/load_test.py --url http://127.0.0.1:18085/api/notes -n 100 -c 10 --method POST

Вывод: распределение статусов, ошибки, средняя/p50/p95/p99/max задержка, RPS.
"""
import argparse
import json
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor


def one_request(url, method, body, timeout):
    data = None
    headers = {}
    if method == "POST":
        data = json.dumps({"text": body}).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    code = None
    err = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = resp.status
            resp.read()
    except urllib.error.HTTPError as exc:
        code = exc.code
        try:
            exc.read()
        except Exception:
            pass
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    dt = (time.perf_counter() - t0) * 1000.0
    return code, dt, err


def pct(sorted_values, p):
    if not sorted_values:
        return 0.0
    k = min(len(sorted_values) - 1, max(0, int(round((p / 100.0) * (len(sorted_values) - 1)))))
    return sorted_values[k]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("-n", "--requests", type=int, default=200)
    ap.add_argument("-c", "--concurrency", type=int, default=10)
    ap.add_argument("--method", choices=["GET", "POST"], default="GET")
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument("--label", default="")
    ap.add_argument("--text-size", type=int, default=0,
                    help="для POST: размер поля text в байтах (по умолчанию короткая заметка)")
    args = ap.parse_args()

    lock = threading.Lock()
    codes = Counter()
    errors = Counter()
    latencies = []

    def task(i):
        body = f"load-{args.label}-{i}-{int(time.time() * 1000)}"
        if args.text_size > len(body):
            body = body + "x" * (args.text_size - len(body))
        code, dt, err = one_request(args.url, args.method, body, args.timeout)
        with lock:
            if code is not None:
                codes[code] += 1
            if err is not None:
                errors[err] += 1
            latencies.append(dt)

    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        list(pool.map(task, range(args.requests)))
    elapsed = time.perf_counter() - t_start

    lat = sorted(latencies)
    print("=== load_test ===")
    print(f"url:          {args.url}")
    print(f"method:       {args.method}")
    print(f"requests:     {args.requests}  concurrency: {args.concurrency}")
    print(f"elapsed:      {elapsed:.2f}s  rps: {args.requests / elapsed:.1f}")
    print("status codes: " + ", ".join(f"{k}={v}" for k, v in sorted(codes.items())))
    print(f"transport errors: {sum(errors.values())}")
    for msg, cnt in errors.most_common(5):
        print(f"  - {cnt}x {msg}")
    print("latency ms:")
    print(f"  avg={statistics.mean(lat):.1f}  p50={pct(lat, 50):.1f}  p95={pct(lat, 95):.1f}  p99={pct(lat, 99):.1f}  max={lat[-1]:.1f}")

    all_ok = (not errors) and set(codes.keys()) <= {200, 201}
    print(f"result: {'OK' if all_ok else 'DEGRADED'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

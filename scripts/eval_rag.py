#!/usr/bin/env python3
"""Evaluate the RAG backend against a small French question set.

Usage:
    .venv/bin/python scripts/eval_rag.py --url http://localhost:8002

This is an integration check, not a unit test. It requires the RAG service,
PostGIS, and (for general questions) Ollama.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from api.rag.questions import QUESTIONS  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8002", help="RAG API base URL")
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_args()

    passed = 0
    failures = []
    for item in QUESTIONS:
        started = time.time()
        try:
            response = httpx.post(
                f"{args.url.rstrip('/')}/api/v1/chat",
                json={"message": item["question"]},
                timeout=args.timeout,
            )
            elapsed = time.time() - started
            if response.status_code != 200:
                failures.append((item["id"], f"HTTP {response.status_code}", response.text[:200]))
                print(f"[FAIL] {item['id']} HTTP {response.status_code} ({elapsed:.1f}s)")
                continue
            data = response.json()
            answer = data.get("answer", "")
            actual_tools = data.get("tool_calls") or []
            expected_tools = item.get("tools") or []
            expected_mode = item.get("mode")
            if expected_tools and not set(expected_tools).issubset(actual_tools):
                failures.append(
                    (item["id"], f"tools {actual_tools} != {expected_tools}", answer[:300])
                )
                print(f"[FAIL] {item['id']} tools={actual_tools} expected={expected_tools} ({elapsed:.1f}s)")
            elif expected_mode and data.get("mode") != expected_mode:
                failures.append(
                    (item["id"], f"mode {data.get('mode')} != {expected_mode}", answer[:300])
                )
                print(f"[FAIL] {item['id']} mode={data.get('mode')} expected={expected_mode} ({elapsed:.1f}s)")
            elif re.search(item["check"], answer, re.IGNORECASE):
                passed += 1
                print(f"[ OK ] {item['id']} {data.get('mode')} ({elapsed:.1f}s) — {item['question']}")
            else:
                failures.append((item["id"], "check failed", answer[:300]))
                print(f"[FAIL] {item['id']} check={item['check']!r} ({elapsed:.1f}s)")
        except Exception as exc:  # noqa: BLE001
            failures.append((item["id"], "exception", str(exc)))
            print(f"[FAIL] {item['id']} exception: {exc}")

    print(f"\n{passed}/{len(QUESTIONS)} passed")
    if failures:
        print("\nFailures:")
        for failure in failures:
            print(" -", failure)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

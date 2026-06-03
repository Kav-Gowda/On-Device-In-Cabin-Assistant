#!/usr/bin/env python3
"""Benchmark the on-device assistant.

Measures, over a fixed set of representative prompts:
  - end-to-end wall-clock latency per answer
  - time the model spends generating (tokens/sec)
  - how often the model actually invoked a tool (grounding reliability)
  - peak process RSS memory

These are exactly the numbers worth putting on a CV ("answers in X ms at
Y tok/s on Z hardware, N% tool-call reliability"). Results print as a table
and are written to benchmark_results.json.

Usage:
    python scripts/benchmark.py
    python scripts/benchmark.py --model llama3.2:1b --runs 2
"""
import argparse
import json
import os
import platform
import statistics
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import psutil  # noqa: E402

from src import config  # noqa: E402
from src.assistant import InCabinAssistant  # noqa: E402
from src.llm_client import OllamaError  # noqa: E402

PROMPTS = [
    "How fast am I going and what gear am I in?",
    "How far can I drive before I need fuel?",
    "Are there any warning lights on right now?",
    "Is it warm enough in here?",
    "Are all the doors closed?",
    "What's my engine RPM?",
]


def main() -> None:
    p = argparse.ArgumentParser(description="Benchmark the in-cabin assistant")
    p.add_argument("--model", default=None)
    p.add_argument("--scenario", default="fault")
    p.add_argument("--runs", type=int, default=1, help="Repeat the prompt set N times")
    args = p.parse_args()

    assistant = InCabinAssistant(scenario=args.scenario, model=args.model)
    if not assistant.llm.is_available():
        print(f"[!] Ollama not reachable at {config.OLLAMA_HOST}. "
              f"Run 'ollama serve' and 'ollama pull {assistant.llm.model}'.")
        return
    assistant.start()

    proc = psutil.Process(os.getpid())
    records = []
    print(f"Model: {assistant.llm.model}   Scenario: {args.scenario}   "
          f"Runs: {args.runs}\n")
    print(f"{'prompt':42s} {'lat(s)':>7s} {'tok/s':>7s} {'tools':>6s}")
    print("-" * 66)

    try:
        for _ in range(args.runs):
            for prompt in PROMPTS:
                # fresh history each prompt to keep measurements independent
                assistant.history = assistant.history[:1]
                try:
                    answer, m = assistant.ask(prompt)
                except OllamaError as exc:
                    print(f"[!] {exc}")
                    return
                called = len(m.tool_calls) > 0 or m.used_fallback
                records.append({
                    "prompt": prompt, "latency_s": round(m.wall_time_s, 3),
                    "tokens_per_sec": round(m.tokens_per_sec, 1),
                    "tool_called": called, "answer": answer,
                })
                print(f"{prompt[:42]:42s} {m.wall_time_s:7.2f} "
                      f"{m.tokens_per_sec:7.1f} {('yes' if called else 'NO'):>6s}")
    finally:
        peak_rss_mb = proc.memory_info().rss / (1024 * 1024)
        assistant.stop()

    lat = [r["latency_s"] for r in records]
    tps = [r["tokens_per_sec"] for r in records if r["tokens_per_sec"] > 0]
    grounded = sum(r["tool_called"] for r in records)
    summary = {
        "host": {
            "platform": platform.platform(),
            "processor": platform.processor() or platform.machine(),
            "python_rss_mb": round(peak_rss_mb, 1),
        },
        "model": assistant.llm.model,
        "scenario": args.scenario,
        "n_answers": len(records),
        "latency_s": {
            "mean": round(statistics.mean(lat), 2),
            "median": round(statistics.median(lat), 2),
            "min": round(min(lat), 2), "max": round(max(lat), 2),
        },
        "tokens_per_sec_mean": round(statistics.mean(tps), 1) if tps else 0,
        "tool_call_reliability_pct": round(100 * grounded / len(records), 1),
    }

    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2))
    out = os.path.join(config.ROOT_DIR, "benchmark_results.json")
    with open(out, "w") as f:
        json.dump({"summary": summary, "records": records}, f, indent=2)
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()

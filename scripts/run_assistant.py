#!/usr/bin/env python3
"""Launch the interactive in-cabin assistant.

Examples:
    python scripts/run_assistant.py
    python scripts/run_assistant.py --scenario fault
    python scripts/run_assistant.py --model llama3.2:3b --no-metrics
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.assistant import run_repl  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="On-device in-cabin assistant")
    p.add_argument("--scenario", default="drive",
                   choices=["drive", "parked", "fault", "lowfuel"],
                   help="Initial simulated vehicle scenario")
    p.add_argument("--model", default=None,
                   help="Ollama model tag (default from LLM_MODEL env or qwen2.5:3b)")
    p.add_argument("--no-metrics", action="store_true",
                   help="Hide the per-answer latency/throughput line")
    args = p.parse_args()
    run_repl(scenario=args.scenario, model=args.model,
             show_metrics=not args.no_metrics)


if __name__ == "__main__":
    main()

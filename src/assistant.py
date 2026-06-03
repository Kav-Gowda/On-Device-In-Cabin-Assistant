"""
In-cabin assistant orchestrator.

Wires together the simulated CAN bus, the signal store, the vehicle tool layer
and the local LLM into an interactive assistant. The assistant answers
questions about the *live* vehicle state ("why is this light on?", "how far can
I drive?", "are all the doors shut?") grounded in decoded CAN signals rather
than in the model's imagination.
"""
from __future__ import annotations

import json
import time

import cantools

from . import config
from .can_simulator import CanSimulator, make_bus
from .llm_client import LLMClient, OllamaError
from .signal_store import SignalStore
from .vehicle_tools import TOOL_SCHEMAS, VehicleTools

SYSTEM_PROMPT = """\
You are the in-cabin voice assistant of a passenger car. You run on-device.

You can read the car's live state ONLY through the provided tools. Rules:
- When a question depends on the vehicle's current state, call the relevant
  tool(s) first, then answer from the returned data. Never invent numbers.
- Prefer the most specific tool. You may call several tools if needed.
- Answer in 1-3 short, spoken-style sentences. Be calm and clear; the driver
  may be moving. Use the driver's units (km/h, km, degrees Celsius).
- For warnings, briefly say what it means and whether it needs urgent action.
- If a tool returns null for a value, say that data isn't currently available.
"""


class InCabinAssistant:
    def __init__(self, scenario: str = "drive", model: str | None = None):
        self.db = cantools.database.load_file(config.DBC_PATH)
        self.bus = make_bus()
        self.store = SignalStore(self.db)
        self.simulator = CanSimulator(self.bus, self.db, scenario=scenario)
        self.tools = VehicleTools(self.store)
        self.llm = LLMClient(model=model)
        self.history: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]

    # -- lifecycle --------------------------------------------------------
    def start(self) -> None:
        self.store.listen(self.bus)
        self.simulator.start()
        self.store.wait_until_populated(min_signals=15, timeout=5)

    def stop(self) -> None:
        self.simulator.stop()
        self.store.stop()
        try:
            self.bus.shutdown()
        except Exception:
            pass

    # -- one user turn ----------------------------------------------------
    def ask(self, user_text: str):
        self.history.append({"role": "user", "content": user_text})
        answer, metrics = self.llm.run_turn(
            self.history, TOOL_SCHEMAS, self.tools.dispatch)

        # Fallback: a weak model that never called a tool gets one more chance
        # with the live snapshot injected, so we still answer from real data.
        if not metrics.tool_calls and self._looks_state_dependent(user_text):
            metrics.used_fallback = True
            snapshot = self._compact_snapshot()
            self.history.append({
                "role": "user",
                "content": f"(Live vehicle data: {json.dumps(snapshot)}). "
                           f"Answer the previous question using this data.",
            })
            answer, m2 = self.llm.run_turn(self.history, [], self.tools.dispatch)
            metrics.wall_time_s += m2.wall_time_s
            metrics.eval_tokens += m2.eval_tokens
        return answer, metrics

    @staticmethod
    def _looks_state_dependent(text: str) -> bool:
        kw = ("speed", "fast", "fuel", "range", "far", "warning", "light",
              "door", "belt", "temperature", "temp", "battery", "gear",
              "rpm", "engine", "cold", "hot", "drive", "ac", "climate")
        t = text.lower()
        return any(k in t for k in kw)

    def _compact_snapshot(self) -> dict:
        """A small, flat view of live state for the fallback path."""
        return {
            **self.tools.get_driving_status(),
            **self.tools.get_fuel_status(),
            "warnings": self.tools.get_active_warnings()["warnings"],
            **self.tools.get_climate_status(),
        }


# --- interactive REPL ----------------------------------------------------
BANNER = """\
========================================================
  On-Device In-Cabin Assistant  (simulated CAN + local LLM)
========================================================
Model: {model}    Scenario: {scenario}    Bus: {iface}:{chan}
Ask things like:
  - How fast am I going and what gear am I in?
  - Why is a warning light on?
  - How far can I drive before refuelling?
  - Are all the doors closed and seatbelts on?
Type 'quit' to exit, 'snapshot' to dump raw signals.
--------------------------------------------------------"""


def run_repl(scenario: str = "drive", model: str | None = None,
             show_metrics: bool = True) -> None:
    assistant = InCabinAssistant(scenario=scenario, model=model)

    if not assistant.llm.is_available():
        print(f"\n[!] Ollama is not reachable at {config.OLLAMA_HOST}.")
        print("    Start it with 'ollama serve' and pull a model, e.g.:")
        print(f"      ollama pull {assistant.llm.model}\n")
        return

    assistant.start()
    print(BANNER.format(model=assistant.llm.model, scenario=scenario,
                        iface=config.CAN_INTERFACE, chan=config.CAN_CHANNEL))
    try:
        while True:
            try:
                user = input("\nyou > ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not user:
                continue
            if user.lower() in {"quit", "exit", "q"}:
                break
            if user.lower() == "snapshot":
                print(json.dumps(assistant.store.snapshot(), indent=2, default=str))
                continue
            try:
                answer, m = assistant.ask(user)
            except OllamaError as exc:
                print(f"[!] {exc}")
                continue
            print(f"\ncar > {answer}")
            if show_metrics:
                tools = ",".join(m.tool_calls) or ("fallback" if m.used_fallback else "none")
                print(f"      [ {m.wall_time_s:.2f}s | tools: {tools} | "
                      f"{m.tokens_per_sec:.1f} tok/s ]")
    finally:
        assistant.stop()
        print("\nGoodbye.")

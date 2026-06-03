"""Central configuration for the in-cabin assistant."""
from __future__ import annotations

import os

# --- Paths ---------------------------------------------------------------
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DBC_PATH = os.path.join(ROOT_DIR, "config", "vehicle.dbc")

# --- CAN bus -------------------------------------------------------------
# "virtual" works on Windows/macOS/Linux with zero setup (in-process bus).
# "socketcan" uses a real (or virtual `vcan0`) Linux kernel CAN interface.
CAN_INTERFACE = os.environ.get("CAN_INTERFACE", "virtual")
CAN_CHANNEL = os.environ.get("CAN_CHANNEL", "incabin")  # e.g. "vcan0" for socketcan

# --- LLM (Ollama) --------------------------------------------------------
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
# Small, free, open-weight default with good tool-calling support.
# Override with e.g. LLM_MODEL=llama3.2:3b or qwen2.5:1.5b for weaker hardware.
LLM_MODEL = os.environ.get("LLM_MODEL", "qwen2.5:3b")
LLM_TEMPERATURE = float(os.environ.get("LLM_TEMPERATURE", "0.2"))
LLM_TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "120"))

# How stale a decoded signal may be before we treat it as "no data" (seconds).
SIGNAL_STALE_AFTER_S = 5.0

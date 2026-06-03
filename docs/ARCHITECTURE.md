# Architecture

## Overview

The project demonstrates a realistic pattern for an **on-device automotive
LLM assistant**: a small, quantized language model that answers questions about
a vehicle's live state, where that state arrives as raw CAN bus frames and is
exposed to the model only through a constrained set of tools.

The design separates four concerns that map directly onto how a real telematics
or HMI head unit is built:

```
 ┌──────────────────┐   encoded CAN frames    ┌──────────────────┐
 │  CanSimulator    │ ──────────────────────▶ │   SignalStore    │
 │ (stand-in ECUs)  │      (python-can bus)   │ decode + cache   │
 └──────────────────┘                         └────────┬─────────┘
        physics-lite                                   │ named, scaled signals
        driving model                                  ▼
                                              ┌──────────────────┐
                                              │  VehicleTools    │
                                              │ 6 callable tools │
                                              └────────┬─────────┘
                                                       │ JSON tool results
 ┌──────────────────┐   tool calls / answers  ┌────────▼─────────┐
 │   Ollama server  │ ◀─────────────────────▶ │   LLMClient      │
 │ small local model│                         │ agentic loop     │
 └──────────────────┘                         └────────┬─────────┘
                                                       │
                                              ┌────────▼─────────┐
                                              │ InCabinAssistant │
                                              │ REPL + fallback  │
                                              └──────────────────┘
```

## Components

### `config/vehicle.dbc`
A CAN database (DBC) describing six periodic messages — powertrain, fuel,
body, warning lamps, climate, battery — with scaled signals, value tables
(gear, headlights) and cycle times. It is generated programmatically by
`scripts/generate_dbc.py` to guarantee valid syntax, and is the single source
of truth for both encoding (simulator) and decoding (signal store). The signal
layout mirrors real conventions: little-endian packing, physical scale/offset
(e.g. coolant `raw - 40 °C`), and bit-packed booleans for telltales.

### `CanSimulator` (`src/can_simulator.py`)
Stands in for the vehicle's ECUs. A 50 Hz scheduler evolves a `VehicleState`
with a deliberately simple driving model (target-speed pursuit, gear selection
by speed, coolant warm-up, fuel burn proportional to load) and broadcasts each
message at its DBC cycle time. Crucially it emits **encoded frames**, so every
component downstream sees exactly what it would on a physical bus. Scenarios
(`drive`, `parked`, `fault`, `lowfuel`) preset the state for demos.

### `SignalStore` (`src/signal_store.py`)
The only component that turns raw frames into named signals. It listens on the
bus, decodes each frame against the DBC, and keeps the latest value plus a
timestamp per signal. Values older than `SIGNAL_STALE_AFTER_S` are treated as
"no data", mirroring how a real signal cache ages out unreceived frames. Fully
thread-safe.

### `VehicleTools` (`src/vehicle_tools.py`)
Six small, single-purpose tools (`get_driving_status`, `get_fuel_status`,
`get_active_warnings`, `get_climate_status`, `get_doors_and_safety`,
`get_battery_status`). Each returns a compact, JSON-friendly dict. The matching
`TOOL_SCHEMAS` are the function descriptions handed to the model. Small,
well-described tools call far more reliably on small models than one broad
"get everything" function.

### `LLMClient` (`src/llm_client.py`)
A dependency-free client (Python stdlib only) for Ollama's `/api/chat`
endpoint. `run_turn` implements the agentic loop: the model may request tool
calls; results are executed and fed back; the loop repeats until the model
produces a natural-language answer or a round cap is hit. Every turn records
latency, tokens/sec, and which tools fired — the data the benchmark reports.

### `InCabinAssistant` (`src/assistant.py`)
Orchestrates the whole pipeline and runs the REPL. It also implements a
**fallback**: if a weak model never calls a tool on a state-dependent question,
the assistant injects a compact live snapshot and re-asks, so answers stay
grounded in real signals instead of being hallucinated.

## Why this shape matters

The hard part of an automotive LLM is **not** the chat — it's that the model
must be grounded in fast-moving, structured, safety-relevant vehicle data while
running under on-device constraints (latency, memory, no cloud). This project
isolates that problem: realistic signal plumbing, a tool boundary that keeps the
model from inventing numbers, on-device inference via a quantized local model,
and explicit measurement of the resulting latency/throughput.

## Extending it

- **Real logs:** replace `CanSimulator` with a `can.LogReader` over a `.blf`/
  `.asc` capture, or point `make_bus()` at a real `socketcan` interface.
- **Real DBCs:** drop in OpenDBC files (comma.ai) and add tools for the signals
  you care about.
- **Actuation:** add tools that *send* frames (e.g. set cabin temperature) to
  turn the assistant from read-only into an HMI controller.
- **SOME-IP / Adaptive AUTOSAR:** swap the transport for `vsomeip` to target the
  service-oriented stack used in zonal architectures.

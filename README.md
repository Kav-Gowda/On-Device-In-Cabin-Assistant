# On-Device In-Cabin Assistant

A local voice assistant that answers questions about a vehicle's live state: speed, fuel range, warning lights, doors, and climate by reading **simulated CAN bus** traffic decoded through a real **DBC**, and answering with a small **open-weight LLM running entirely on-device**. No cloud, no API keys.

![demo](image-1.png)

![demo](image-2.png)

## What it does

You ask a natural-language question; a small local model calls constrained vehicle "tools" to read the relevant decoded CAN signals, then answers from that live data; it never invents numbers. Optional speech-to-text (Whisper) and text-to-speech make it a full voice loop.

## How it works

- A simulator broadcasts realistic, time-varying signals as encoded CAN frames (six message types: powertrain, fuel, body, warnings, climate, battery).
- A signal store decodes every frame against the DBC and caches the latest value of each signal, ageing out stale data.
- Six tools expose that state to the model; an agentic loop lets the model choose which to call and grounds its answer in the result.
- A small quantized model (Qwen) served locally via Ollama does the reasoning on-device.

## Tech stack

Python · cantools / python-can · Ollama · Whisper (STT) · gTTS · pytest

## Results

- Answers grounded in live CAN data with **100% tool-call reliability** in benchmarking
- **~2–4 s** responses on a single free GPU with an 8B model
- Full CAN-decode and tool layer covered by an automated test suite

## Running it

```bash
pip install -r requirements.txt
# install Ollama, then:
ollama pull qwen3:8b
python scripts/run_assistant.py
python -m pytest tests/        # run the tests
```

## Project layout

| Path | Purpose |
|------|---------|
| `src/` | simulator, signal store, vehicle tools, LLM client, assistant |
| `scripts/` | run the assistant, run the simulator, benchmark |
| `config/vehicle.dbc` | CAN message/signal definitions |
| `tests/` | automated test suite |
| `docs/ARCHITECTURE.md` | design and data flow |

## License

MIT

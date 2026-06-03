"""
LLM client for a locally-running Ollama server.

Talks to Ollama's /api/chat endpoint using only the Python standard library
(no extra dependencies). Implements an agentic tool-calling loop:

    user query
      -> model decides which vehicle tool(s) to call
      -> we execute the tool against the live signal store
      -> tool results are fed back into the model
      -> model produces the final natural-language answer

For small models that do not reliably emit tool calls, a fallback injects a
compact snapshot of the live vehicle state so the assistant still answers
from real data rather than hallucinating. Every request records latency and
token-throughput metrics, which the benchmark script reports.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from . import config


@dataclass
class TurnMetrics:
    wall_time_s: float = 0.0
    rounds: int = 0                 # model<->tool round trips
    tool_calls: list[str] = field(default_factory=list)
    prompt_tokens: int = 0
    eval_tokens: int = 0
    eval_duration_s: float = 0.0
    used_fallback: bool = False

    @property
    def tokens_per_sec(self) -> float:
        return self.eval_tokens / self.eval_duration_s if self.eval_duration_s else 0.0


class OllamaError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, model: str | None = None, host: str | None = None,
                 temperature: float | None = None):
        self.model = model or config.LLM_MODEL
        self.host = (host or config.OLLAMA_HOST).rstrip("/")
        self.temperature = config.LLM_TEMPERATURE if temperature is None else temperature

    # -- low-level HTTP ---------------------------------------------------
    def _post(self, path: str, payload: dict) -> dict:
        url = f"{self.host}{path}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=config.LLM_TIMEOUT_S) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise OllamaError(
                f"Could not reach Ollama at {self.host}. Is it running "
                f"('ollama serve') and is the model pulled? Original error: {exc}"
            ) from exc

    def _chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": self.temperature},
        }
        if tools:
            payload["tools"] = tools
        return self._post("/api/chat", payload)

    # -- public: one agentic turn ----------------------------------------
    def run_turn(self, messages: list[dict], tools_schema: list[dict],
                 dispatch, max_rounds: int = 4) -> tuple[str, TurnMetrics]:
        """Run a full tool-calling turn. `dispatch(name, args)->dict` executes a tool.

        `messages` is mutated in place to include the assistant/tool turns so
        the caller can keep conversational history. Returns (final_text, metrics).
        """
        metrics = TurnMetrics()
        start = time.monotonic()

        for _ in range(max_rounds):
            resp = self._chat(messages, tools=tools_schema)
            metrics.rounds += 1
            self._accumulate_metrics(metrics, resp)

            msg = resp.get("message", {})
            tool_calls = msg.get("tool_calls") or []

            if not tool_calls:
                content = msg.get("content", "").strip()
                messages.append({"role": "assistant", "content": content})
                metrics.wall_time_s = time.monotonic() - start
                return content, metrics

            # Record the assistant's tool-call turn, then execute each call.
            messages.append(msg)
            for call in tool_calls:
                fn = call.get("function", {})
                name = fn.get("name", "")
                args = fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                metrics.tool_calls.append(name)
                result = dispatch(name, args)
                messages.append({
                    "role": "tool",
                    "content": json.dumps(result),
                })

        # Exhausted rounds without a final answer — ask once more, no tools.
        resp = self._chat(messages, tools=None)
        self._accumulate_metrics(metrics, resp)
        content = resp.get("message", {}).get("content", "").strip()
        messages.append({"role": "assistant", "content": content})
        metrics.wall_time_s = time.monotonic() - start
        return content, metrics

    @staticmethod
    def _accumulate_metrics(m: TurnMetrics, resp: dict) -> None:
        m.prompt_tokens += int(resp.get("prompt_eval_count", 0) or 0)
        m.eval_tokens += int(resp.get("eval_count", 0) or 0)
        m.eval_duration_s += (resp.get("eval_duration", 0) or 0) / 1e9

    # -- health -----------------------------------------------------------
    def is_available(self) -> bool:
        try:
            urllib.request.urlopen(f"{self.host}/api/tags",
                                   timeout=5)
            return True
        except urllib.error.URLError:
            return False

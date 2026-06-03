"""Validate the tool-calling loop without a running Ollama server by
faking the HTTP transport (LLMClient._chat)."""
from src.llm_client import LLMClient
from src.signal_store import SignalStore
from src.vehicle_tools import VehicleTools, TOOL_SCHEMAS
from conftest import make_frame


def _store_with_fault(db):
    store = SignalStore(db)
    store.ingest(make_frame(db, "WarningLights",
                            {"CheckEngine": 1, "TirePressureLow": 1}))
    store.ingest(make_frame(db, "PowertrainData", {"CoolantTemp": 95}))
    return store


def test_loop_executes_tool_then_answers(db, monkeypatch):
    tools = VehicleTools(_store_with_fault(db))
    client = LLMClient(model="fake")

    # Scripted Ollama responses: first a tool call, then a final answer.
    responses = [
        {"message": {"role": "assistant", "content": "",
                     "tool_calls": [{"function": {
                         "name": "get_active_warnings", "arguments": {}}}]},
         "prompt_eval_count": 50, "eval_count": 5, "eval_duration": 100_000_000},
        {"message": {"role": "assistant",
                     "content": "Two lights are on: check engine and low tyre pressure."},
         "prompt_eval_count": 80, "eval_count": 14, "eval_duration": 200_000_000},
    ]
    calls = {"n": 0}

    def fake_chat(messages, tools=None):
        r = responses[calls["n"]]
        calls["n"] += 1
        return r

    monkeypatch.setattr(client, "_chat", fake_chat)

    messages = [{"role": "system", "content": "sys"},
                {"role": "user", "content": "any warnings?"}]
    answer, metrics = client.run_turn(messages, TOOL_SCHEMAS, tools.dispatch)

    assert "check engine" in answer.lower()
    assert metrics.tool_calls == ["get_active_warnings"]
    assert metrics.rounds == 2
    assert metrics.eval_tokens == 19
    assert metrics.tokens_per_sec > 0
    # the tool result must have been inserted into the conversation
    assert any(m.get("role") == "tool" for m in messages)


def test_loop_answers_without_tools(db, monkeypatch):
    tools = VehicleTools(SignalStore(db))
    client = LLMClient(model="fake")
    monkeypatch.setattr(client, "_chat", lambda messages, tools=None: {
        "message": {"role": "assistant", "content": "Hello, how can I help?"},
        "prompt_eval_count": 10, "eval_count": 6, "eval_duration": 50_000_000})

    messages = [{"role": "user", "content": "hi"}]
    answer, metrics = client.run_turn(messages, TOOL_SCHEMAS, tools.dispatch)
    assert "help" in answer.lower()
    assert metrics.tool_calls == []
    assert metrics.rounds == 1

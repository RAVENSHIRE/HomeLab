"""Drive the real Anthropic SDK against a mocked HTTP transport (no network, no cost)."""

import json

import anthropic
import httpx2
import pytest

from media_agent.agent import FALLBACK_BETA, Agent


def message(content, stop_reason, mid="msg"):
    return {"id": mid, "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": content, "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5}}


class FakeToolbox:
    def __init__(self):
        self.calls = []

    def run(self, name, tool_input):
        self.calls.append((name, tool_input))
        if name == "in_library":
            return "bad input", True
        return json.dumps({"candidates": [{"title": "8 Mile", "year": 2002}]}), False


def make_agent(responses):
    requests = []

    def handler(request):
        requests.append({"headers": request.headers, "body": json.loads(request.content)})
        return httpx2.Response(200, json=responses.pop(0))

    client = anthropic.Anthropic(
        api_key="test", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    )
    toolbox = FakeToolbox()
    return Agent(client, toolbox, effort="medium"), toolbox, requests


def test_tool_loop_round_trip():
    agent, toolbox, requests = make_agent([
        message([
            {"type": "thinking", "thinking": "", "signature": "sig"},
            {"type": "tool_use", "id": "tu1", "name": "find_similar", "input": {"title": "Get Rich or Die Tryin'"}},
            {"type": "tool_use", "id": "tu2", "name": "in_library", "input": {"movies": []}},
        ], "tool_use", "m1"),
        message([{"type": "text", "text": "1. 8 Mile (2002)"}], "end_turn", "m2"),
    ])
    assert agent.ask("movies like Get Rich or Die Tryin'") == "1. 8 Mile (2002)"
    assert [c[0] for c in toolbox.calls] == ["find_similar", "in_library"]

    first, second = requests
    assert FALLBACK_BETA in first["headers"]["anthropic-beta"]
    body = first["body"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
    assert body["output_config"] == {"effort": "medium"} and body["cache_control"] == {"type": "ephemeral"}
    assert "tool_choice" not in body and "thinking" not in body
    assert all(t["strict"] for t in body["tools"])

    msgs = second["body"]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig"}  # echoed unchanged
    results = msgs[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["tu1", "tu2"]  # all results in one message
    assert "is_error" not in results[0] and results[1]["is_error"] is True
    assert len(agent.messages) == 4  # history kept for the next question


def test_refusal_rolls_back_history():
    agent, _, _ = make_agent([
        message([{"type": "text", "text": "ok"}], "end_turn"),
        message([], "refusal"),
    ])
    agent.ask("hi")
    assert "declined" in agent.ask("something")
    assert len(agent.messages) == 2


def test_max_tokens_never_runs_cut_off_tool_call():
    agent, toolbox, _ = make_agent([
        message([{"type": "tool_use", "id": "t", "name": "find_similar", "input": {"title": "x"}}], "max_tokens"),
    ])
    assert "cut off" in agent.ask("movies like x")
    assert toolbox.calls == [] and agent.messages == []


def test_api_error_rolls_back_and_raises():
    def handler(request):
        return httpx2.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "bad key"}})

    client = anthropic.Anthropic(api_key="x", max_retries=0,
                                 http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
    agent = Agent(client, FakeToolbox())
    with pytest.raises(anthropic.AuthenticationError):
        agent.ask("hi")
    assert agent.messages == []

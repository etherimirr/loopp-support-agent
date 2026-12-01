"""Exercises the real Anthropic code path against a mocked HTTP transport (no network, no key)."""
import json

import httpx2

from app import config, llm
from app.orchestrator import run_turn


def sse(events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def make_transport(seen, answer_parts, fail_first_with=None):
    calls = {"n": 0}

    def handler(request: httpx2.Request):
        body = json.loads(request.content)
        seen.append({"body": body, "headers": dict(request.headers)})
        if not body.get("stream"):
            # router call (structured output)
            out = {"intent": "policy_question", "email": "", "pin": "", "topic": "card refund processing time"}
            return httpx2.Response(200, json={
                "id": "msg_r", "type": "message", "role": "assistant", "model": body["model"],
                "content": [{"type": "text", "text": json.dumps(out)}],
                "stop_reason": "end_turn", "stop_sequence": None,
                "usage": {"input_tokens": 50, "output_tokens": 12},
            })
        calls["n"] += 1
        if fail_first_with and calls["n"] == 1:
            return httpx2.Response(fail_first_with, headers={"retry-after": "0"}, json={"type": "error", "error": {"type": "rate_limit_error", "message": "slow down"}})
        events = [
            {"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                                                   "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 321, "output_tokens": 1}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            *[{"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": p}} for p in answer_parts],
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 42}},
            {"type": "message_stop"},
        ]
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=sse(events).encode())

    return handler


ANSWER = ["Card refunds appear within ", "5 to 10 business days ", "[refund-policy#4]. ", "Invoice refunds take up to 15 business days [refund-policy#4]."]


async def _run(monkeypatch, rec, session_id, fail_first_with=None):
    seen = []
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(make_transport(seen, ANSWER, fail_first_with)))
    provider = llm.AnthropicLLM(api_key="test-not-a-real-key", http_client=client)
    monkeypatch.setattr(llm, "get_real_llm", lambda: provider)
    monkeypatch.setattr("app.orchestrator.get_real_llm", lambda: provider)
    await run_turn(session_id, "How long do card refunds take?", "chat", None, rec)
    return seen


async def test_anthropic_stream_usage_and_request_shape(monkeypatch, rec, session_id, policy_store):
    seen = await _run(monkeypatch, rec, session_id)
    gen = [s for s in seen if s["body"].get("stream")][0]
    assert gen["body"]["model"] == config.settings.llm_model
    assert gen["body"]["output_config"] == {"effort": config.settings.llm_effort}
    assert gen["body"]["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in gen["headers"].get("anthropic-beta", "")
    route_req = [s for s in seen if not s["body"].get("stream")][0]
    assert route_req["body"]["output_config"]["format"]["type"] == "json_schema"
    assert "5 to 10 business days" in rec.text
    tr = rec.of("trace")[0]
    assert tr["route"]["source"] == "llm"
    assert tr["llm"]["provider"] == "anthropic" and tr["llm"]["input_tokens"] == 321 and tr["llm"]["output_tokens"] == 42
    assert tr["verification"]["passed"]
    m = rec.of("metrics")[0]
    assert m["tokens"]["estimated"] is False and m["tokens"]["input"] == 321 + 50
    assert m["cost_usd"] > 0


async def test_anthropic_429_is_retried(monkeypatch, rec, session_id, policy_store):
    await _run(monkeypatch, rec, session_id, fail_first_with=429)
    tr = rec.of("trace")[0]["llm"]
    assert tr["attempts"] == 2 and tr["retries"][0]["kind"] == "rate_limit" and not tr["degraded"]
    assert "5 to 10 business days" in rec.text

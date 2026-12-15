"""Review and repair calls use Bedrock converse-stream, with a plain Converse fallback."""

from __future__ import annotations

import json
import struct

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from cpf_fcv_reviewer.mai_posit import MaiPositModelGateway, MaiPositUnavailable


class ReviewDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str


def _header(name: str, value: str) -> bytes:
    raw_name = name.encode()
    raw_value = value.encode()
    return bytes([len(raw_name)]) + raw_name + b"\x07" + struct.pack(">H", len(raw_value)) + raw_value


def _frame(event_type: str, body: dict, message_type: str = "event") -> bytes:
    headers = _header(":event-type", event_type) + _header(":message-type", message_type)
    payload = json.dumps(body).encode()
    total = 12 + len(headers) + len(payload) + 4
    return struct.pack(">III", total, len(headers), 0) + headers + payload + b"\0\0\0\0"


def _stream_body(text_parts: list[str], stop_reason: str = "end_turn") -> bytes:
    frames = [_frame("messageStart", {"role": "assistant"})]
    frames += [
        _frame("contentBlockDelta", {"contentBlockIndex": 0, "delta": {"text": part}})
        for part in text_parts
    ]
    frames.append(_frame("messageStop", {"stopReason": stop_reason}))
    frames.append(_frame("metadata", {"usage": {"inputTokens": 10, "outputTokens": 5}}))
    return b"".join(frames)


def _eventstream(body: bytes) -> httpx.Response:
    return httpx.Response(
        200, content=body, headers={"content-type": "application/vnd.amazon.eventstream"}
    )


def _gateway(handler) -> MaiPositModelGateway:
    return MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        token_provider=lambda: "tok",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _s: None,
    )


def test_review_uses_converse_stream_and_reassembles_split_frames():
    seen: list[str] = []
    body = _stream_body(['{"summ', 'ary": "ok"}'])

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        # Deliver in awkward chunk sizes so frames straddle chunk boundaries.
        chunks = [body[i : i + 7] for i in range(0, len(body), 7)]
        return httpx.Response(
            200,
            content=iter(chunks),
            headers={"content-type": "application/vnd.amazon.eventstream"},
        )

    result = _gateway(handler).generate(prompt_name="review", payload={}, output_type=ReviewDraft)
    assert result.summary == "ok"
    assert seen == ["/maifactory/bedrock/model/us.anthropic.claude-sonnet-4-6/converse-stream"]


def test_stream_not_exposed_falls_back_to_converse_once_and_caches():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path.rsplit("/", 1)[-1])
        if request.url.path.endswith("-stream"):
            return httpx.Response(404, json={"error": "not found"})
        return httpx.Response(
            200,
            json={
                "stopReason": "end_turn",
                "usage": {},
                "output": {"message": {"content": [{"text": '{"summary": "ok"}'}]}},
            },
        )

    gateway = _gateway(handler)
    assert gateway.generate(prompt_name="review", payload={}, output_type=ReviewDraft).summary == "ok"
    assert gateway.generate(prompt_name="repair", payload={}, output_type=ReviewDraft).summary == "ok"
    assert seen == ["converse-stream", "converse", "converse"]


def test_stream_retries_transient_500_then_succeeds():
    calls = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(500, json={"error": "upstream"})
        return _eventstream(_stream_body(['{"summary": "ok"}']))

    result = _gateway(handler).generate(prompt_name="review", payload={}, output_type=ReviewDraft)
    assert result.summary == "ok"
    assert calls["n"] == 2


def test_stream_exception_event_and_max_tokens_fail_closed_without_text_in_errors():
    def exception_handler(_request: httpx.Request) -> httpx.Response:
        return _eventstream(
            _frame("contentBlockDelta", {"delta": {"text": "SECRET_DRAFT"}})
            + _frame("throttlingException", {"message": "slow down"}, message_type="exception")
        )

    with pytest.raises(MaiPositUnavailable) as exc_info:
        _gateway(exception_handler).generate(
            prompt_name="review", payload={}, output_type=ReviewDraft
        )
    assert "SECRET_DRAFT" not in str(exc_info.value)

    def truncated_handler(_request: httpx.Request) -> httpx.Response:
        return _eventstream(_stream_body(['{"summary": '], stop_reason="max_tokens"))

    with pytest.raises(MaiPositUnavailable) as exc_info:
        _gateway(truncated_handler).generate(
            prompt_name="review", payload={}, output_type=ReviewDraft
        )
    assert "max_tokens" in str(exc_info.value)


def test_non_review_prompts_keep_plain_converse():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(
            200,
            json={
                "stopReason": "end_turn",
                "usage": {},
                "output": {"message": {"content": [{"text": '{"summary": "ok"}'}]}},
            },
        )

    _gateway(handler).generate(prompt_name="diagnostic_map", payload={}, output_type=ReviewDraft)
    assert seen == ["converse"]


def _fallback_gateway(handler) -> MaiPositModelGateway:
    return MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        model_id="us.anthropic.claude-opus-5-5",
        fallback_model_id="us.anthropic.claude-sonnet-5-5",
        token_provider=lambda: "tok",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _s: None,
    )


@pytest.mark.parametrize("status", [403, 429])
def test_review_model_quota_or_rate_limit_falls_back_once_to_sonnet(status):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path.split("/model/")[1])
        if "opus" in request.url.path:
            return httpx.Response(status, json={"error": "Quota Exceeded"})
        return _eventstream(_stream_body(['{"summary": "ok"}']))

    gateway = _fallback_gateway(handler)
    assert gateway.fallback_count() == 0
    result = gateway.generate(prompt_name="review", payload={}, output_type=ReviewDraft)
    assert result.summary == "ok"
    assert gateway.fallback_count() == 1
    assert seen[-1] == "us.anthropic.claude-sonnet-5-5/converse-stream"
    assert all("sonnet" not in path for path in seen[:-1])


def test_other_errors_do_not_fall_back_and_same_model_has_no_fallback():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "sonnet" not in request.url.path
        return httpx.Response(401, json={"error": "unauthorized"})

    gateway = _fallback_gateway(handler)
    with pytest.raises(MaiPositUnavailable) as exc_info:
        gateway.generate(prompt_name="review", payload={}, output_type=ReviewDraft)
    assert exc_info.value.status_code == 401
    assert gateway.fallback_count() == 0

    same = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        model_id="us.anthropic.claude-sonnet-5-5",
        fallback_model_id="us.anthropic.claude-sonnet-5-5",
        token_provider=lambda: "tok",
    )
    assert same.fallback_model_id == ""


def test_model_display_name():
    from cpf_fcv_reviewer.mai_posit import model_display_name

    assert model_display_name("us.anthropic.claude-sonnet-5-5") == "Claude Sonnet 5.5"
    assert model_display_name("us.anthropic.claude-opus-5-5") == "Claude Opus 5.5"
    assert model_display_name("gemini-3.8-flash") == "gemini-3.8-flash"


@pytest.mark.parametrize("status", [403, 429])
def test_capacity_failure_on_review_and_fallback_models_fails_closed(status):
    from cpf_fcv_reviewer.mai_posit import ModelCapacityUnavailable
    from cpf_fcv_reviewer.orchestrator import safe_failure_code

    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path.split("/model/")[1])
        return httpx.Response(status, json={"error": "Quota Exceeded secret-text"})

    gateway = _fallback_gateway(handler)
    with pytest.raises(ModelCapacityUnavailable) as exc_info:
        gateway.generate(prompt_name="review", payload={}, output_type=ReviewDraft)
    assert any("opus" in path for path in seen)
    assert any("sonnet" in path for path in seen)
    assert "secret-text" not in str(exc_info.value)
    assert safe_failure_code(exc_info.value) == "model_capacity"
    assert gateway.fallback_count() == 0

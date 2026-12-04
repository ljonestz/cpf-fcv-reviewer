"""Tests for Posit Connect mAI OAuth provider, research gateway, probe, and staging."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from cpf_fcv_reviewer.app import create_app
from cpf_fcv_reviewer.config import build_config
from cpf_fcv_reviewer.mai_posit import (
    REVIEW_MAX_TOKENS,
    MaiPositModelGateway,
    MaiPositResearchGateway,
    MaiPositUnavailable,
)


class _DummyOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str


def _json_response(status_code: int, body: dict) -> httpx.Response:
    return httpx.Response(
        status_code,
        json=body,
        request=httpx.Request("POST", "https://mai.example.test/maifactory"),
    )


def test_config_supports_mai_posit_without_anthropic_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("MODEL_PROVIDER", "mai_posit")
    monkeypatch.setenv("MAI_OAUTH_INTEGRATION_GUID", "00000000-0000-4000-8000-000000000000")

    config = build_config({"TESTING": False})

    assert config["MODEL_PROVIDER"] == "mai_posit"
    assert config["RESEARCH_PROVIDER"] == "mai_google"
    assert config["MAI_OAUTH_INTEGRATION_GUID"] == "00000000-0000-4000-8000-000000000000"
    assert config["MAI_SOURCE_TYPE"] == "job"
    assert config["POSIT_ENABLE_PROBE"] is False


@pytest.mark.parametrize(
    "overrides",
    [
        {"MODEL_PROVIDER": "unknown"},
        {"RESEARCH_PROVIDER": "unknown"},
        {"MAI_BASE_URL": "http://insecure.worldbank.org/maifactory"},
        {"MAI_TEAM_NAME": "TEAM1\nBAD"},
        {"MAI_SOURCE_TYPE": ""},
        {"POSIT_ENABLE_PROBE": "maybe"},
    ],
)
def test_config_rejects_invalid_mai_posit_settings(overrides):
    with pytest.raises(ValueError):
        build_config({"TESTING": True, **overrides})


def test_mai_posit_gateway_sends_service_account_headers_and_parses_schema():
    seen_requests: list[tuple[str, dict[str, str], dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(
            (str(request.url), dict(request.headers), json.loads(request.content.decode("utf-8")))
        )
        return httpx.Response(
            200,
            json={
                "stopReason": "end_turn",
                "output": {"message": {"content": [{"text": '{"answer": "verified"}'}]}},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    gateway = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        model_id="us.anthropic.claude-sonnet-4-6",
        team_name="TEAM1",
        source_type="job",
        token_provider=lambda: "secret-oauth-token-123",
        client=client,
    )

    result = gateway.generate(
        prompt_name="review",
        payload={"sample": "data"},
        output_type=_DummyOutput,
    )

    assert result == _DummyOutput(answer="verified")
    assert len(seen_requests) == 1
    url, headers, body = seen_requests[0]
    assert url == (
        "https://mai.example.test/maifactory/bedrock/model/"
        "us.anthropic.claude-sonnet-4-6/converse"
    )
    assert headers["authorization"] == "Bearer secret-oauth-token-123"
    assert headers["x-source-type"] == "job"
    assert headers["x-team-name"] == "TEAM1"
    assert "outputConfig" in body


def test_mai_posit_gateway_falls_back_to_prompt_schema_on_http_400_and_caches():
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        if "outputConfig" in body:
            return httpx.Response(400, json={"message": "compiled grammar is too large"})
        return httpx.Response(
            200,
            json={
                "stopReason": "end_turn",
                "output": {"message": {"content": [{"text": '```json\n{"answer": "ok"}\n```'}]}},
            },
        )

    gateway = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        token_provider=lambda: "tok",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    first = gateway.generate(prompt_name="review", payload={}, output_type=_DummyOutput)
    second = gateway.generate(prompt_name="review", payload={}, output_type=_DummyOutput)

    assert first.answer == "ok"
    assert second.answer == "ok"
    assert len(calls) == 3  # 1st fails 400 with outputConfig, 2nd succeeds, 3rd skips outputConfig
    assert "outputConfig" in calls[0]
    assert "outputConfig" not in calls[1]
    assert "outputConfig" not in calls[2]


def test_mai_posit_gateway_retries_transient_503_but_not_403_and_sanitizes_secrets():
    attempts = {"503": 0, "403": 0}

    def retry_handler(_request: httpx.Request) -> httpx.Response:
        attempts["503"] += 1
        if attempts["503"] == 1:
            return httpx.Response(503, text="upstream busy secret-oauth-token")
        return httpx.Response(
            200,
            json={"stopReason": "end_turn", "output": {"message": {"content": [{"text": "OK"}]}}},
        )

    sleeps: list[float] = []
    gateway_ok = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        token_provider=lambda: "secret-oauth-token",
        client=httpx.Client(transport=httpx.MockTransport(retry_handler)),
        sleep=sleeps.append,
    )
    assert gateway_ok.probe(("us.anthropic.claude-sonnet-4-6",))["us.anthropic.claude-sonnet-4-6"]["ok"] is True
    assert attempts["503"] == 2
    assert sleeps == [5.0]

    def forbidden_handler(_request: httpx.Request) -> httpx.Response:
        attempts["403"] += 1
        return httpx.Response(403, text="Bearer secret-oauth-token denied raw text")

    gateway_err = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        token_provider=lambda: "secret-oauth-token",
        client=httpx.Client(transport=httpx.MockTransport(forbidden_handler)),
        sleep=lambda _s: None,
    )
    with pytest.raises(MaiPositUnavailable) as exc_info:
        gateway_err.generate(prompt_name="review", payload={}, output_type=_DummyOutput)
    assert exc_info.value.status_code == 403
    assert "secret-oauth-token" not in str(exc_info.value)
    assert "denied raw text" not in str(exc_info.value)
    assert attempts["403"] == 1


def test_mai_posit_stream_enforces_advisory_policy_boundary():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "stopReason": "end_turn",
                "output": {
                    "message": {
                        "content": [
                            {"text": "ACTION: answer\nThe CPF is PC14 compliant and eligible for PRA."}
                        ]
                    }
                },
            },
        )

    gateway = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        token_provider=lambda: "tok",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(ValueError):
        list(gateway.stream(review={}, evidence={}, history=(), message="Status?"))


def test_mai_posit_research_gateway_isolates_auth_and_verifies_quotes():
    gemini_payloads: list[dict] = []
    public_headers: list[dict[str, str]] = []

    quote = (
        "Guinea authorities reported new municipal service delivery delays across "
        "Conakry and Kindia in early 2026."
    )

    def mai_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        gemini_payloads.append(body)
        if "/gemini/responses/" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "groundingMetadata": {
                                "groundingChunks": [
                                    {"web": {"uri": "https://www.crisisgroup.org/africa/west-africa/guinea/test-update"}}
                                ]
                            },
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "stopReason": "end_turn",
                "output": {
                    "message": {
                        "content": [
                            {
                                "text": json.dumps(
                                    {
                                        "observations": [
                                            {
                                                "passage_id": "s1p1",
                                                "relevance": "Municipal delays affect local service delivery.",
                                                "context_kind": "current_development",
                                                "source_quality": "analysis",
                                                "fcv_relevant": True,
                                            }
                                        ]
                                    }
                                )
                            }
                        ]
                    }
                },
            },
        )

    def public_handler(request: httpx.Request) -> httpx.Response:
        public_headers.append(dict(request.headers))
        html = (
            "<html><head><title>Guinea Update</title>"
            '<meta property="article:published_time" content="2026-09-01T00:00:00Z">'
            f"</head><body><p>{quote}</p></body></html>"
        )
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    mai_gateway = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        token_provider=lambda: "secret-bearer-token",
        client=httpx.Client(transport=httpx.MockTransport(mai_handler)),
    )
    research_gateway = MaiPositResearchGateway(
        mai_gateway,
        public_client=httpx.Client(transport=httpx.MockTransport(public_handler)),
    )

    claims = research_gateway.search(
        "country: Guinea\nreview_date: 2026-10-01\nprimary_cpf_excerpt: CONFIDENTIAL_CPF_TEXT"
    )

    assert len(claims) == 1
    assert claims[0].supporting_quote == quote
    assert "CONFIDENTIAL_CPF_TEXT" not in json.dumps(gemini_payloads[0])
    assert public_headers and "authorization" not in public_headers[0]


def test_health_and_gated_mai_probe_endpoint():
    default_app = create_app({"TESTING": True}, use_environment=False)
    assert default_app.test_client().post("/api/admin/probe-mai").status_code == 404

    class FakeMaiGateway:
        def probe(self, model_ids):
            return {m: {"ok": True, "status_code": 200, "error": None} for m in model_ids}

    class FakeResearchGateway:
        def probe_search(self):
            return {"ok": True, "status_code": 200, "error": None}

    posit_app = create_app(
        {
            "TESTING": True,
            "MODEL_PROVIDER": "mai_posit",
            "RESEARCH_PROVIDER": "mai_google",
            "POSIT_ENABLE_PROBE": True,
        },
        services={
            "mai_gateway": FakeMaiGateway(),
            "mai_research_gateway": FakeResearchGateway(),
        },
        use_environment=False,
    )
    client = posit_app.test_client()

    health = client.get("/health").get_json()
    assert health["provider"] == "mai_posit"
    assert health["research_provider"] == "mai_google"

    probe = client.post(
        "/api/admin/probe-mai",
        json={"candidates": ["us.anthropic.claude-opus-5-5", "us.anthropic.claude-sonnet-4-6"]},
    )
    assert probe.status_code == 200
    data = probe.get_json()
    assert data["models"]["us.anthropic.claude-opus-5-5"]["ok"] is True
    assert data["search"]["ok"] is True


def test_stage_posit_bundle_allowlist_and_checksum(tmp_path: Path):
    script_path = Path(__file__).resolve().parents[1] / "scripts" / "20261201_stage_posit_bundle.py"
    spec = importlib.util.spec_from_file_location("stage_posit_bundle_mod", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["stage_posit_bundle_mod"] = module
    spec.loader.exec_module(module)

    dest = tmp_path / "posit-stage"
    summary = module.stage_posit_bundle(Path(__file__).resolve().parents[1], dest)
    assert (dest / "connect_app.py").exists()
    assert (dest / "requirements.txt").exists()
    assert (dest / "prompts" / "review.md").exists()
    assert not (dest / "tests").exists()
    assert summary["file_count"] > 10


def test_review_draft_skips_output_config_and_uses_64k_max_tokens():
    seen_bodies: list[dict] = []

    class ReviewDraft(BaseModel):
        model_config = ConfigDict(extra="forbid")
        summary: str

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "stopReason": "end_turn",
                "usage": {"inputTokens": 1200, "outputTokens": 450},
                "output": {"message": {"content": [{"text": '{"summary": "ok"}'}]}},
            },
        )

    gateway = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        token_provider=lambda: "tok",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert REVIEW_MAX_TOKENS == 64_000
    result = gateway.generate(prompt_name="review", payload={}, output_type=ReviewDraft)
    assert result.summary == "ok"
    assert len(seen_bodies) == 1
    assert "outputConfig" not in seen_bodies[0]
    assert seen_bodies[0]["inferenceConfig"]["maxTokens"] == 64_000


def test_mai_posit_logs_stop_reason_without_secrets_on_max_tokens(caplog):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "stopReason": "max_tokens",
                "usage": {"inputTokens": 5000, "outputTokens": 64000},
                "output": {"message": {"content": [{"text": "SECRET_MODEL_DRAFT_TEXT"}]}},
            },
        )

    gateway = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        token_provider=lambda: "secret-oauth-token-xyz",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    with caplog.at_level("WARNING", logger="cpf_fcv_reviewer.mai_posit"):
        with pytest.raises(MaiPositUnavailable) as exc_info:
            gateway.generate(prompt_name="review", payload={}, output_type=_DummyOutput)
    assert "max_tokens" in str(exc_info.value)
    assert any("stop_reason=max_tokens" in rec.message for rec in caplog.records)
    assert all("SECRET_MODEL_DRAFT_TEXT" not in rec.message for rec in caplog.records)
    assert all("secret-oauth-token-xyz" not in rec.message for rec in caplog.records)


def test_probe_max_tokens_and_sample_query_diagnostics():
    seen_max_tokens: list[int] = []

    def mai_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if "/openai/responses" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "output": [
                        {
                            "type": "web_search_call",
                            "action": {
                                "sources": [
                                    {"url": "https://www.crisisgroup.org/africa/west-africa/guinea/update"},
                                    {"url": "https://example.invalid/disallowed"},
                                ]
                            },
                        }
                    ]
                },
            )
        seen_max_tokens.append(body["inferenceConfig"]["maxTokens"])
        return httpx.Response(
            200,
            json={"stopReason": "end_turn", "output": {"message": {"content": [{"text": "OK"}]}}},
        )

    def public_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text="<html><head><title>Guinea Update</title></head><body><p>Guinea governance update 2026.</p></body></html>",
            headers={"content-type": "text/html"},
        )

    mai_gateway = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        token_provider=lambda: "tok",
        client=httpx.Client(transport=httpx.MockTransport(mai_handler)),
    )
    research_gateway = MaiPositResearchGateway(
        mai_gateway,
        public_client=httpx.Client(transport=httpx.MockTransport(public_handler)),
    )
    posit_app = create_app(
        {
            "TESTING": True,
            "MODEL_PROVIDER": "mai_posit",
            "RESEARCH_PROVIDER": "mai_google",
            "POSIT_ENABLE_PROBE": True,
        },
        services={
            "mai_gateway": mai_gateway,
            "mai_research_gateway": research_gateway,
        },
        use_environment=False,
    )
    client = posit_app.test_client()

    bad = client.post("/api/admin/probe-mai", json={"max_tokens": 999_999})
    assert bad.status_code == 400

    resp = client.post(
        "/api/admin/probe-mai",
        json={
            "candidates": ["us.anthropic.claude-opus-5-5"],
            "max_tokens": 64_000,
            "probe_search": True,
            "sample_query": True,
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert seen_max_tokens == [64_000]
    assert data["models"]["us.anthropic.claude-opus-5-5"]["ok"] is True
    assert data["search"]["ok"] is True
    assert data["search"]["search_provider"] == "openai_web_search"
    assert data["search"]["url_count"] == 2
    assert data["search"]["allowed_url_count"] == 1
    assert data["search"]["fetch_outcomes"]["ok"] == 1
    assert data["search"]["resolved_publishers"] == ["International Crisis Group"]


def test_mai_posit_research_gateway_uses_openai_web_search_primary():
    seen_urls: list[str] = []
    public_headers: list[dict[str, str]] = []
    quote = (
        "Guinea launched a national economic reform dialogue in Conakry in early 2026 "
        "to strengthen public financial management and local service delivery."
    )

    def mai_handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if "/openai/responses" in str(request.url):
            assert "CONFIDENTIAL_CPF_TEXT" not in request.content.decode("utf-8")
            return httpx.Response(
                200,
                json={
                    "output": [
                        {
                            "type": "message",
                            "content": [
                                {
                                    "type": "output_text",
                                    "annotations": [
                                        {
                                            "type": "url_citation",
                                            "url": "https://www.worldbank.org/en/news/2026/03/15/guinea-reform",
                                        }
                                    ],
                                }
                            ],
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "stopReason": "end_turn",
                "output": {
                    "message": {
                        "content": [
                            {
                                "text": json.dumps(
                                    {
                                        "observations": [
                                            {
                                                "passage_id": "s1p1",
                                                "relevance": "Reform dialogue shapes institutional resilience.",
                                                "context_kind": "current_development",
                                                "source_quality": "institutional",
                                                "fcv_relevant": True,
                                            }
                                        ]
                                    }
                                )
                            }
                        ]
                    }
                },
            },
        )

    def public_handler(request: httpx.Request) -> httpx.Response:
        public_headers.append(dict(request.headers))
        return httpx.Response(
            200,
            text=f"<html><head><title>Guinea Reform</title></head><body><p>{quote}</p></body></html>",
            headers={"content-type": "text/html"},
        )

    mai_gateway = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        token_provider=lambda: "secret-bearer-token",
        client=httpx.Client(transport=httpx.MockTransport(mai_handler)),
    )
    research_gateway = MaiPositResearchGateway(
        mai_gateway,
        public_client=httpx.Client(transport=httpx.MockTransport(public_handler)),
    )
    claims = research_gateway.search(
        "country: Guinea\nreview_date: 2026-10-01\nprimary_cpf_excerpt: CONFIDENTIAL_CPF_TEXT"
    )
    assert len(claims) == 1
    assert claims[0].publisher == "World Bank"
    assert claims[0].supporting_quote == quote
    assert any("/openai/responses" in u for u in seen_urls)
    assert not any("/gemini/responses/" in u for u in seen_urls)
    assert public_headers and "authorization" not in public_headers[0]


def test_all_search_templates_name_preferred_sources():
    from datetime import date as _date

    from cpf_fcv_reviewer.mai_posit import _topic_search_prompts

    prompts = _topic_search_prompts("Ethiopia", _date(2026, 12, 1))
    assert len(prompts) == 3
    for prompt in prompts:
        for name in ("ACLED", "OCHA", "ReliefWeb", "UNHCR", "IOM", "World Bank", "UN"):
            assert name in prompt
        assert "never licensed data" in prompt or "public analysis pages only" in prompt
        assert "Ethiopia" in prompt and "2026" in prompt


def test_broad_search_prompt_names_no_outlets():
    from datetime import date as _date

    from cpf_fcv_reviewer.mai_posit import _broad_search_prompts

    (prompt,) = _broad_search_prompts("Niger", _date(2026, 12, 1))
    assert "conflict" in prompt and "security" in prompt
    for outlet in ("Reuters", "ReliefWeb", "ACLED", "World Bank"):
        assert outlet not in prompt

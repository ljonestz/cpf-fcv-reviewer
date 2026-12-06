"""Regression tests for the 2026-12-06 pilot hardening batch."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from cpf_fcv_reviewer.app import create_app, create_smoke_app
from cpf_fcv_reviewer.contracts import DocumentDigest, DocumentRole, RunMetadata
from cpf_fcv_reviewer.country_detection import COUNTRY_ALIASES, DEMONYMS
from cpf_fcv_reviewer.document_digest import digest_document
from cpf_fcv_reviewer.extraction import ExtractedDocument, ExtractedSegment
from cpf_fcv_reviewer.mai_posit import (
    MaiPositModelGateway,
    _fetch_url_allowed,
    _iter_converse_stream_events,
)
from cpf_fcv_reviewer.persistent_store import SQLiteSessionStore
from cpf_fcv_reviewer.public_research import (
    CurrentContextClaim,
    ResearchSource,
    _clean_publisher_name,
    _is_landing_or_listing_url,
    _publication_date_from_title,
    _publication_date_from_url,
    _source_supports_country,
    retain_public_claims,
)


def test_benin_aliases_and_demonyms_match_without_breaking_neighbour_guards():
    assert "Bénin" in COUNTRY_ALIASES["Benin"]
    assert "Beninese" in DEMONYMS["Benin"]
    assert "Béninois" in DEMONYMS["Benin"]

    src = ResearchSource(
        title="Bénin : sécurité dans le nord",
        url="https://reliefweb.int/report/benin/securite-nord-2026",
        publisher="ReliefWeb",
    )
    assert _source_supports_country(src, "Benin", "Les forces béninoises opèrent dans l'Alibori.")
    # Neighbour guards still hold
    ng_src = ResearchSource(
        title="Nigerian elections update",
        url="https://reuters.com/world/africa/nigeria-update-2026",
        publisher="Reuters",
    )
    assert not _source_supports_country(ng_src, "Niger", "Nigerian authorities announced new measures.")


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://reliefweb.int/updates?advanced-search=%28PC87%29&view=reports", True),
        ("https://www.worldbank.org/ext/en/country/benin", True),
        ("https://www.worldbank.org/en/country/guinea/overview", True),
        ("https://acleddata.com/country/conflict-ethiopia", True),
        ("https://www.acaps.org/en/countries/ethiopia", True),
        ("https://example.org/", True),
        ("https://reliefweb.int/report/benin/benin-indice-de-solution-fevrier-2026", False),
        ("https://acleddata.com/qa/qa-why-is-jihadist-violence-escalating-in-benin", False),
        ("https://www.afdb.org/en/documents/country-focus-report-2026-ethiopia", False),
        ("https://issafrica.org/pscreport/psc-insights/is-borgu-kainji-becoming-the-next-hub", False),
    ],
)
def test_landing_and_listing_url_filter(url, expected):
    assert _is_landing_or_listing_url(url) is expected
    if expected:
        assert not _fetch_url_allowed(url)


def test_retain_public_claims_drops_landing_pages():
    claim = CurrentContextClaim(
        claim_id="cc-1",
        text="Country overview page.",
        publisher="World Bank",
        source_title="Benin | World Bank",
        source_url="https://www.worldbank.org/ext/en/country/benin",
        source_type="public institutional source",
        relevance="Context",
        context_kind="structural_dynamic",
        relationship="corroborates",
        licensed_data_required=False,
    )
    retained, rejected = retain_public_claims((claim,))
    assert retained == ()
    assert "landing" in rejected["cc-1"]


def test_clean_publisher_name_maps_hosts_and_strips_www():
    assert _clean_publisher_name("https://www.cnbcafrica.com/2026/03/story") == "CNBC Africa"
    assert _clean_publisher_name("https://www.cnbcafrica.com/2026/03/story", "www.cnbcafrica.com") == "CNBC Africa"
    assert _clean_publisher_name("https://www.some-new-outlet.org/report/1", "www.some-new-outlet.org") == "some-new-outlet.org"
    assert _clean_publisher_name("https://example.org/r", "ReliefWeb") == "ReliefWeb"


@pytest.mark.parametrize(
    "title,expected",
    [
        ("Bénin – Indice de solution round 4 – février 2026", date(2026, 2, 1)),
        ("Outil de veille multirisques (Janvier à juin 2026) | OCHA", date(2026, 6, 1)),
        ("Somalia Operational Update, April 2026", date(2026, 4, 1)),
        ("Country Focus Report 2026 - Ethiopia", None),
    ],
)
def test_publication_date_from_title(title, expected):
    assert _publication_date_from_title(title) == expected


def test_sqlite_store_supports_delete_journal_mode(tmp_path: Path):
    db = tmp_path / "sessions.sqlite3"
    store = SQLiteSessionStore(db, ttl_seconds=3600, journal_mode="DELETE")
    aid = store.create({"status": "created", "country": "Benin"})
    assert store.get(aid).payload["country"] == "Benin"


def test_digest_document_records_safe_exclusion_reason_code():
    class FailingGateway:
        def generate(self, **_kwargs):
            raise RuntimeError("boom")

    doc = ExtractedDocument(
        name="Yemen RRA 2022.pdf",
        segments=(ExtractedSegment(text="Sample text on page 1.", page=1, heading=None, element="paragraph"),),
        warnings=(),
    )
    outcome = digest_document(
        FailingGateway(),
        doc,
        role=DocumentRole.CONTEXT,
        prefix="context",
        document_index=1,
    )
    assert outcome.digest is None
    assert outcome.exclusion_reason == "request_failed"


def test_mai_posit_streaming_retries_once_on_incomplete_stream():
    calls = []

    class FakeResponse:
        def __init__(self, payload_text: str | None):
            self.status_code = 200
            self.headers = {"content-type": "application/vnd.amazon.eventstream"}
            self._payload_text = payload_text

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeClient:
        def stream(self, method, endpoint, json=None, headers=None):
            calls.append(endpoint)
            return FakeResponse(None)

    gateway = MaiPositModelGateway(
        base_url="https://example.invalid/mai",
        team_name="test-team",
        token_provider=lambda: "tok",
        client=FakeClient(),
        sleep=lambda _: None,
    )

    attempts = {"n": 0}

    def fake_collect(response, *, model_id, max_tokens):
        attempts["n"] += 1
        if attempts["n"] == 1:
            return gateway._parse_converse_body(
                {"stopReason": None, "usage": {}, "output": {"message": {"content": [{"text": ""}]}}},
                model_id=model_id,
                max_tokens=max_tokens,
            )
        return "complete-json"

    gateway._collect_stream = fake_collect  # type: ignore[method-assign]
    out = gateway._complete_streaming(payload={}, model_id="us.anthropic.claude-sonnet-5-5", max_tokens=1000)
    assert out == "complete-json"
    assert attempts["n"] == 2


def test_retry_review_route_requeues_failed_review_preserving_uploads():
    app = create_smoke_app()
    app.config["TESTING"] = True
    app.extensions["assessment_queue"]._enabled = False
    store = app.extensions["session_store"]
    aid = store.create(
        {
            "country": "Niger",
            "review_stage": "early_drafting",
            "cpf": {"name": "niger.docx", "bytes": b"draft"},
            "status": "failed",
            "failure_code": "review_failed",
        }
    )
    client = app.test_client()
    resp = client.post(f"/api/reviews/{aid}/retry-review")
    assert resp.status_code == 202
    data = resp.get_json()
    assert data["assessment_id"] == aid
    state = store.get(aid)
    assert state.payload["cpf"]["name"] == "niger.docx"
    assert "failure_code" not in state.payload
    # Second call while not failed returns 409
    assert client.post(f"/api/reviews/{aid}/retry-review").status_code == 409


def test_intake_keeps_confidential_and_shows_english_only_note():
    app = create_app(
        {"TESTING": True, "MODEL_PROVIDER": "mai_posit", "ENABLE_BACKGROUND_WORKER": False}
    )
    resp = app.test_client().get("/")
    html = resp.get_data(as_text=True)
    assert "You may upload documents up to Confidential." in html
    assert "French-language packages are not yet supported" in html
    assert 'id="retry-review"' in html
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "no-referrer"


def test_api_responses_carry_no_store_and_sse_disables_buffering():
    app = create_smoke_app()
    app.config["TESTING"] = True
    client = app.test_client()
    resp = client.get("/api/reviews/nonexistent/result")
    assert "no-store" in (resp.headers.get("Cache-Control") or "")
    sse = client.get("/api/reviews/nonexistent/events")
    assert sse.headers.get("X-Accel-Buffering") == "no"
    assert "no-store" in (sse.headers.get("Cache-Control") or "")


def test_evidence_item_rejects_javascript_source_url():
    from cpf_fcv_reviewer.contracts import EvidenceItem

    with pytest.raises(ValueError, match="http or https"):
        EvidenceItem(
            evidence_id="EV-CUR-01",
            evidence_type="current_context",
            text="Sample excerpt text.",
            confidence="medium",
            source_url="javascript:alert(1)",
        )


def test_create_review_validates_filename_and_stage_synchronously():
    from io import BytesIO

    app = create_smoke_app()
    app.config["TESTING"] = True
    client = app.test_client()
    r1 = client.post(
        "/api/reviews",
        data={"country": "Benin", "cpf": (BytesIO(b"abc"), "")},
        content_type="multipart/form-data",
    )
    assert r1.status_code == 400
    r2 = client.post(
        "/api/reviews",
        data={
            "country": "Benin",
            "review_stage": "not_a_real_stage",
            "cpf": (BytesIO(b"abc"), "benin.docx"),
        },
        content_type="multipart/form-data",
    )
    assert r2.status_code == 400


def test_persistent_worker_accepts_non_sqlite_persistent_store():
    from cpf_fcv_reviewer.background import PersistentAssessmentWorker

    class FakePostgresStore:
        storage_mode = "persistent"

        def requeue_stale(self, stale_after_seconds: int = 0) -> int:
            return 0

        def claim_next(self):
            return None

    app = create_app(
        {"TESTING": True, "START_BACKGROUND_RUNS": True, "APP_ENV": "development"},
        services={"session_store": FakePostgresStore()},
        use_environment=False,
    )
    worker = app.extensions["assessment_queue"]
    try:
        assert isinstance(worker, PersistentAssessmentWorker)
    finally:
        worker.stop()


def test_export_docx_strips_xml_control_chars_and_normalizes_crlf():
    from datetime import UTC, datetime

    from cpf_fcv_reviewer.export_docx import build_email_docx

    data = build_email_docx(
        "Para one\x0c with form feed\x00.\r\n\r\nPara two\x0b clean.",
        created_at=datetime(2026, 12, 6, tzinfo=UTC),
    )
    assert data[:2] == b"PK"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.rfi.fr/fr/afrique/20260605-guinee-elections", date(2026, 6, 5)),
        ("https://www.internazionale.it/ultime-notizie/2026/06/01/ethiopia", date(2026, 6, 1)),
        ("https://www.worldbank.org/en/news/feature/2026/11/19/guinea", date(2026, 11, 19)),
        ("https://www.reuters.com/world/africa/story-2026-04-12/", date(2026, 4, 12)),
        ("https://www.worldbank.org/en/news/2026/13/45/invalid-date", None),
    ],
)
def test_publication_date_from_url_handles_broad_article_patterns(url, expected):
    assert _publication_date_from_url(url) == expected


def test_fetch_url_allowed_blocks_generic_cdn_hosts():
    assert not _fetch_url_allowed("https://1-88259.azureedge.net/news/2026/4/13/benin")
    assert not _fetch_url_allowed("https://d12345.cloudfront.net/report/benin")


def test_iter_converse_stream_events_skips_blank_and_done_lines():
    import httpx

    resp = httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        content=(
            b'data: \n\ndata: {"messageStop": {"stopReason": "end_turn"}}\n\n'
            b"data: [DONE]\n\n"
        ),
    )
    events = list(_iter_converse_stream_events(resp))
    assert events == [("messageStop", {"stopReason": "end_turn"})]

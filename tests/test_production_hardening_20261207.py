"""Regression tests for the 2026-12-07 production-readiness fixes."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import httpx
import pytest

from cpf_fcv_reviewer.app import create_smoke_app
from cpf_fcv_reviewer.export_docx import _is_sentence_boundary, _sentence_parts, _xml_safe
from cpf_fcv_reviewer.mai_posit import MaiPositModelGateway, _IncompleteStreamError
from cpf_fcv_reviewer.persistent_store import SQLiteSessionStore
from cpf_fcv_reviewer.public_research import ResearchSource, _source_supports_country

ROOT = Path(__file__).resolve().parents[1]
APP_JS = ROOT / "src" / "cpf_fcv_reviewer" / "static" / "app.js"
HTML = ROOT / "src" / "cpf_fcv_reviewer" / "templates" / "index.html"


def _frame(event_type: str, payload: bytes) -> bytes:
    name = b":event-type"
    value = event_type.encode()
    headers = bytes([len(name)]) + name + bytes([7]) + struct.pack(">H", len(value)) + value
    total = 12 + len(headers) + len(payload) + 4
    prelude = struct.pack(">II", total, len(headers))
    prelude_crc = struct.pack(">I", zlib.crc32(prelude) & 0xFFFFFFFF)
    body = prelude + prelude_crc + headers + payload
    return body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def _gateway():
    return MaiPositModelGateway(
        base_url="https://example.invalid/mai",
        team_name="test-team",
        token_provider=lambda: "tok",
        client=httpx.Client(),
        sleep=lambda _: None,
    )


def test_stream_cut_mid_frame_is_an_incomplete_stream_eligible_for_retry():
    gateway = _gateway()
    whole = _frame("contentBlockDelta", b'{"delta": {"text": "partial"}}')
    response = httpx.Response(
        200,
        headers={"content-type": "application/vnd.amazon.eventstream"},
        content=whole + whole[: len(whole) // 2],
    )
    with pytest.raises(_IncompleteStreamError):
        gateway._collect_stream(response, model_id="m", max_tokens=100)


def test_sse_stream_cut_mid_json_line_is_an_incomplete_stream():
    gateway = _gateway()
    response = httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        content=b'data: {"contentBlockDelta": {"delta": {"text": "a"}}}\n\ndata: {"messageSt',
    )
    with pytest.raises(_IncompleteStreamError):
        gateway._collect_stream(response, model_id="m", max_tokens=100)


@pytest.mark.parametrize(
    ("text", "expected_first"),
    [
        (
            "See the CPF (p. 14) on land tenure. Then act on it.",
            "See the CPF (p. 14) on land tenure.",
        ),
        ("Use e.g. the PRA top-up first. Next, sequence.", "Use e.g. the PRA top-up first."),
        ("U.S. support is small. It may grow.", "U.S. support is small."),
        ("Ends here. and continues in lower case.", "Ends here. and continues in lower case."),
    ],
)
def test_lead_sentence_split_ignores_abbreviations(text, expected_first):
    assert _sentence_parts(text)[0] == expected_first


def test_sentence_boundary_rejects_list_numerals():
    text = "1. Do this first"
    assert not _is_sentence_boundary(text, 1, 2)


def test_xml_safe_strips_surrogates_and_noncharacters():
    assert _xml_safe("a\x0cb\ud800c￿d￾") == "abcd"


def test_french_neighbour_names_do_not_pass_as_guinea():
    for title, excerpt in (
        ("Guinée-Bissau : crise politique", "En Guinée-Bissau, la crise politique persiste."),
        ("Guinée équatoriale : élections", "La Guinée équatoriale organise des élections."),
    ):
        source = ResearchSource(
            title=title, url="https://example.test/a", publisher="Example", excerpt=excerpt
        )
        assert not _source_supports_country(source, "Guinea", excerpt)
    source = ResearchSource(
        title="Guinée : manifestations à Conakry",
        url="https://example.test/b",
        publisher="Example",
        excerpt="En Guinée, des manifestations ont eu lieu à Conakry.",
    )
    assert _source_supports_country(source, "Guinea", source.excerpt)


def _failed_review(store, code="review_failed"):
    return store.create(
        {
            "country": "Niger",
            "review_stage": "early_drafting",
            "cpf": {"name": "niger.docx", "bytes": b"draft"},
            "status": "failed",
            "failure_code": code,
        }
    )


def test_retry_review_is_limited_to_one_retry_per_assessment():
    app = create_smoke_app()
    app.config["TESTING"] = True
    app.extensions["assessment_queue"]._enabled = False
    store = app.extensions["session_store"]
    aid = _failed_review(store)
    client = app.test_client()
    assert client.post(f"/api/reviews/{aid}/retry-review").status_code == 202
    store.update(aid, status="failed", failure_code="review_failed")
    second = client.post(f"/api/reviews/{aid}/retry-review")
    assert second.status_code == 409
    assert second.get_json() == {"error": "retry_limit"}


def test_schema_invalid_failure_is_retryable_once():
    app = create_smoke_app()
    app.config["TESTING"] = True
    app.extensions["assessment_queue"]._enabled = False
    store = app.extensions["session_store"]
    aid = _failed_review(store, "review_schema_invalid")
    assert app.test_client().post(f"/api/reviews/{aid}/retry-review").status_code == 202


def test_progress_events_refresh_running_heartbeat(tmp_path: Path, monkeypatch):
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(SQLiteSessionStore, "_now", staticmethod(lambda: clock["now"]))
    store = SQLiteSessionStore(tmp_path / "s.sqlite3", ttl_seconds=86_400)
    aid = store.create({"status": "queued"})
    claimed = store.claim_next()
    assert claimed == aid
    clock["now"] += 1_500
    store.emit(aid, "step_start", {"step": "review"})
    assert store.requeue_stale(1_200) == 0


def test_frontend_restores_review_from_tab_copy_when_server_lost_it():
    javascript = APP_JS.read_text(encoding="utf-8")
    assert "async function rehydrateFromCache()" in javascript
    assert 'response.status === 410 && await rehydrateFromCache()' in javascript
    assert "sessionStorage.removeItem(sessionCacheKey);" in javascript
    assert '"retry_limit"' in javascript


def test_retention_wording_is_honest_about_temporary_storage():
    html = HTML.read_text(encoding="utf-8")
    assert "Reviews are kept for 24 hours" not in html
    assert "Reviews are held temporarily" in html


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Benin CPF CN Review_DN_April4 2025_Final.docx", True),
        ("PCN review DN.docx", True),
        ("Concept Review Decision Note.docx", True),
        ("Benin CPF Supporting documents ROC _ April 21.docx", False),
        ("DNS settings for CN servers.docx", False),
    ],
)
def test_prior_comment_file_names_include_wbg_dn_shorthand(name, expected):
    from cpf_fcv_reviewer.prior_comments import _PRIOR_NAME

    assert bool(_PRIOR_NAME.search(name)) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Comment text not supplied in the review package", False),
        ("Earlier comment unavailable", False),
        ("", False),
        (None, False),
        ("Concept review comment 3: selectivity of outcome areas", True),
    ],
)
def test_placeholder_comment_references_are_hidden(value, expected):
    from cpf_fcv_reviewer.export_docx import is_informative_comment_reference

    assert is_informative_comment_reference(value) is expected


def test_basis_drops_prior_comments_unavailable_claim_when_follow_through_exists(
    make_valid_result,
):
    from cpf_fcv_reviewer.export_docx import basis_limitation_groups

    claim = (
        "Earlier review comments were not supplied in readable form, "
        "so comment references are placeholders."
    )
    result, _ = make_valid_result
    result = result.model_copy(update={"limitations": (*result.limitations, claim)})
    kept = basis_limitation_groups(result)
    dropped = basis_limitation_groups(result, prior_comments_checked=True)
    assert any(claim in item for items in kept.values() for item in items)
    assert not any(claim in item for items in dropped.values() for item in items)


def test_frontend_mirrors_comment_reference_and_prior_comment_filters():
    javascript = APP_JS.read_text(encoding="utf-8")
    assert "function isInformativeCommentReference(value)" in javascript
    assert "result.prior_comment_report && PRIOR_COMMENTS_UNAVAILABLE.test(entry)" in javascript


def test_assistant_paragraphs_reflow_model_line_breaks():
    css = "".join(
        p.read_text(encoding="utf-8") for p in (APP_JS.parent).glob("*.css")
    )
    assert ".assistant-message p, .assistant-message li { white-space: normal; }" in css



def test_documents_reviewed_notes_withheld_prior_comments():
    from cpf_fcv_reviewer.export_docx import PRIOR_COMMENTS_WITHHELD_NOTE

    assert "Earlier comments: follow-through" in PRIOR_COMMENTS_WITHHELD_NOTE
    javascript = APP_JS.read_text(encoding="utf-8")
    assert f"result.prior_comment_report ? '{PRIOR_COMMENTS_WITHHELD_NOTE}'" in javascript

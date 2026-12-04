from __future__ import annotations

import json
import re
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from docx import Document

from cpf_fcv_reviewer.app import create_app
from cpf_fcv_reviewer.contracts import (
    CmuDownstreamNote,
    CoreFinding,
    CoreQuestion,
    CorporateCheckpoint,
    CorporateCheckpoints,
    ReviewDraft,
    ReviewResult,
    SectionSegues,
)
from cpf_fcv_reviewer.export_docx import build_docx
from cpf_fcv_reviewer.mai_posit import MaiPositModelGateway, MaiPositResearchGateway
from cpf_fcv_reviewer.prompts import load_prompt
from cpf_fcv_reviewer.public_research import is_standard_trusted_host
from cpf_fcv_reviewer.review_profiles import CORE_QUESTION_EXPLANATIONS, CORE_QUESTION_LABELS
from cpf_fcv_reviewer.runtime import build_runtime_services
from cpf_fcv_reviewer.validators import (
    DETERMINATION_PATTERNS,
    assert_no_unsupported_policy_claims,
    validate_review,
)


def test_v2_1_payload_remains_backward_compatible_without_phase2_fields(make_valid_result):
    result, _ = make_valid_result
    raw = result.model_dump(mode="json")
    raw.pop("corporate_checkpoints", None)
    raw.pop("cmu_downstream_notes", None)

    restored = ReviewResult.model_validate(raw)

    assert restored.corporate_checkpoints is None
    assert restored.cmu_downstream_notes == ()


def test_core_question_2_is_renamed_and_no_em_dashes_added():
    assert CORE_QUESTION_LABELS[CoreQuestion.ACTIONS_COMMITMENT] == (
        "Priority reforms and government commitment"
    )
    explanation = CORE_QUESTION_EXPLANATIONS[CoreQuestion.ACTIONS_COMMITMENT]
    assert "priority reforms" in explanation.casefold()
    assert "\u2014" not in explanation


@pytest.mark.parametrize(
    "bad_text",
    [
        "The CPF meets the IDA21 FCV Policy Commitment.",
        "It does not meet IDA21 FCV Policy Commitment requirements.",
        "The IDA21 FCV Policy Commitment is satisfied in full.",
    ],
)
def test_determination_patterns_block_ida21_compliance_verdicts(bad_text):
    assert DETERMINATION_PATTERNS
    with pytest.raises(ValueError, match="Unsupported policy or determination language"):
        assert_no_unsupported_policy_claims(bad_text, set())


def test_validator_checks_corporate_checkpoints_and_cmu_notes_evidence(make_valid_result):
    result, _ = make_valid_result
    annotated = result.model_copy(
        update={
            "corporate_checkpoints": CorporateCheckpoints(
                ida21_fcv_policy_commitment=CorporateCheckpoint(
                    note="Outcome areas trace key drivers; check ev-missing.",
                    evidence_ids=("ev-missing",),
                ),
                fcv_envelope_alignment=CorporateCheckpoint(
                    note="The CPF complies with PC14 per FCV Envelope Secretariat.",
                    evidence_ids=("ev-1",),
                ),
            ),
            "cmu_downstream_notes": (
                CmuDownstreamNote(
                    title="Check subnational targeting",
                    note="Confirm ev-other with the CMU.",
                    category="cmu_check",
                    evidence_ids=("ev-other",),
                ),
            ),
        }
    )

    issues = validate_review(
        annotated,
        evidence_ids={"ev-1"},
        prohibited_terms=set(),
    )
    codes = {issue.code for issue in issues}
    assert "unknown_assessment_evidence" in codes
    assert "prohibited_policy_language" in codes


def test_review_engine_scrubs_raw_evidence_ids_in_phase2_fields(make_valid_result):
    result, evidence = make_valid_result
    draft_payload = result.model_dump(mode="json", exclude={"metadata", "document_coverage"})
    draft_payload["coverage_note"] = result.document_coverage.coverage_note
    draft_payload["corporate_checkpoints"] = {
        "ida21_fcv_policy_commitment": {
            "note": "See primary-001 for details.",
            "evidence_ids": ["primary-001"],
        },
        "fcv_envelope_alignment": {
            "note": "Check with FCV Envelope Secretariat.",
            "evidence_ids": [],
        },
    }
    draft_payload["cmu_downstream_notes"] = [
        {
            "title": "Follow up on primary-001",
            "note": "Verify delivery assumptions in primary-001.",
            "category": "cmu_check",
            "evidence_ids": ["primary-001"],
        }
    ]
    from cpf_fcv_reviewer.review_engine import _scrub_raw_evidence_ids_from_narrative

    draft = ReviewDraft.model_validate(draft_payload)
    scrubbed = _scrub_raw_evidence_ids_from_narrative(draft, {"primary-001", *evidence})
    assert "primary-001" not in scrubbed.corporate_checkpoints.ida21_fcv_policy_commitment.note
    assert "primary-001" not in scrubbed.cmu_downstream_notes[0].title
    assert "primary-001" not in scrubbed.cmu_downstream_notes[0].note


def test_no_personal_staff_names_and_no_em_dashes_in_phase2_surfaces():
    forbidden_names = ("thamesha", "tamesha", "neelam", "rebecca", "bahar")
    paths = (
        Path("prompts/review.md"),
        Path("prompts/repair.md"),
        Path("src/cpf_fcv_reviewer/review_profiles.py"),
        Path("src/cpf_fcv_reviewer/templates/index.html"),
        Path("src/cpf_fcv_reviewer/export_docx.py"),
        Path("src/cpf_fcv_reviewer/smoke.py"),
    )
    for path in paths:
        lowered = path.read_text(encoding="utf-8").casefold()
        for name in forbidden_names:
            assert name not in lowered, f"Unexpected individual name '{name}' in {path}"
    for path in (
        Path("src/cpf_fcv_reviewer/templates/index.html"),
        Path("src/cpf_fcv_reviewer/smoke.py"),
    ):
        assert "\u2014" not in path.read_text(encoding="utf-8"), f"Em dash found in {path}"
    from cpf_fcv_reviewer import export_docx

    for value in (
        export_docx.ADVISORY_NOTE,
        export_docx.RECOMMENDATION_NOTE,
        export_docx.FIT_HEADING,
        export_docx.NO_DETERMINATION_LINE,
    ):
        assert "\u2014" not in value


def test_phase2_review_prompt_contains_analytical_upgrades():
    prompt = load_prompt("review").casefold()
    for required in (
        "country development challenges -> portfolio implications -> required adjustments",
        "fragility trajectory",
        "cost of inaction",
        "trajectory-shifting actions",
        "at-risk analytical lens",
        "proposed analytical lens",
        "jobs agenda",
        "bank-ifc collaboration",
        "political economy bottlenecks",
        "corporate_checkpoints",
        "ida21 fcv policy commitment",
        "fcv envelope secretariat",
        "cmu_downstream_notes",
        "priority reforms and government commitment",
    ):
        assert required in prompt


def test_provider_aware_landing_page_renders_internal_and_public_variants():
    internal_app = create_app(
        {
            "TESTING": True,
            "MODEL_PROVIDER": "mai_posit",
        }
    )
    public_app = create_app(
        {
            "TESTING": True,
            "MODEL_PROVIDER": "anthropic",
        }
    )

    internal_html = internal_app.test_client().get("/").get_data(as_text=True)
    public_html = public_app.test_client().get("/").get_data(as_text=True)

    assert "Internal Pilot" in internal_html
    assert "Internal WBG pilot (mAI Factory DEV)." in internal_html
    assert "Public version." not in internal_html
    assert "Public version." in public_html
    assert "Internal WBG pilot (mAI Factory DEV)." not in public_html


def test_mai_posit_splits_review_and_helper_model_gateways(monkeypatch, tmp_path):
    created_models: list[str] = []

    class FakeMaiGateway:
        def __init__(self, *, model_id: str, **_kwargs):
            self.model_id = model_id
            created_models.append(model_id)

    class FakeResearchGateway:
        def __init__(self, mai_gateway, **_kwargs):
            self.mai = mai_gateway

    monkeypatch.setattr("cpf_fcv_reviewer.mai_posit.MaiPositModelGateway", FakeMaiGateway)
    monkeypatch.setattr("cpf_fcv_reviewer.mai_posit.MaiPositResearchGateway", FakeResearchGateway)

    registry = Path("tests/fixtures/registry_bundle.synthetic.json")
    services = build_runtime_services(
        {
            "MODEL_PROVIDER": "mai_posit",
            "RESEARCH_PROVIDER": "mai_google",
            "MAI_BASE_URL": "https://example.invalid/maifactory",
            "MAI_OAUTH_INTEGRATION_GUID": "guid-1",
            "MAI_REVIEW_MODEL_ID": "us.anthropic.claude-opus-5-5",
            "MAI_MODEL_ID": "us.anthropic.claude-sonnet-5-5",
            "MAI_GEMINI_MODEL_ID": "gemini-3.8-flash",
            "MAI_TEAM_NAME": "TEAM1",
            "MAI_SOURCE_TYPE": "job",
            "REGISTRY_BUNDLE_PATH": str(registry),
            "REGISTRY_BUNDLE_SHA256": sha256(registry.read_bytes()).hexdigest(),
            "ALLOW_SYNTHETIC_REGISTRY": True,
            "RESEARCH_ATTEMPT_TIMEOUT_SECONDS": 5.0,
            "RESEARCH_MAX_ATTEMPTS": 1,
            "RESEARCH_MINIMUM_CLAIMS": 4,
            "RESEARCH_MINIMUM_PUBLISHERS": 2,
            "RESEARCH_TOTAL_BUDGET_SECONDS": 15.0,
            "RESEARCH_RETRY_BACKOFF_SECONDS": 0.0,
            "RELIEFWEB_APP_NAME": "",
            "PERSISTENCE_PATH": str(tmp_path / "db.sqlite"),
        }
    )

    assert services["mai_gateway"].model_id == "us.anthropic.claude-opus-5-5"
    assert services["follow_on_gateway"].model_id == "us.anthropic.claude-sonnet-5-5"
    assert services["mai_research_gateway"].mai.model_id == "us.anthropic.claude-sonnet-5-5"
    assert created_models == [
        "us.anthropic.claude-opus-5-5",
        "us.anthropic.claude-sonnet-5-5",
    ]


def test_docx_includes_phase2_sections_and_omits_email_by_default(make_valid_result):
    result, evidence = make_valid_result
    result = result.model_copy(
        update={
            "core_findings": tuple(
                CoreFinding(
                    question=question,
                    assessment=f"Detailed prose for {question.value}.",
                    summary=f"Summary prose for {question.value}.",
                    basis="assessed",
                    evidence_ids=("ev-1",),
                )
                for question in CoreQuestion
            ),
            "corporate_checkpoints": CorporateCheckpoints(
                ida21_fcv_policy_commitment=CorporateCheckpoint(
                    note="Qualitative IDA21 FCV Policy Commitment observation.",
                    evidence_ids=("ev-1",),
                ),
                fcv_envelope_alignment=CorporateCheckpoint(
                    note="Coordinate FCV Envelope milestones with the FCV Envelope Secretariat.",
                    evidence_ids=(),
                ),
            ),
            "cmu_downstream_notes": (
                CmuDownstreamNote(
                    title="Verify community targeting with CMU",
                    note="Confirm delivery unit staffing for lagging communes.",
                    category="cmu_check",
                    evidence_ids=("ev-1",),
                ),
            ),
        }
    )

    docx_bytes = build_docx(result, evidence=evidence, hydrated_referrals=())
    paragraphs = [p.text for p in Document(BytesIO(docx_bytes)).paragraphs]
    text = "\n".join(paragraphs)

    assert "Corporate checkpoints" in paragraphs
    # No Envelope evidence: the notes render as plain paragraphs without sub-headings.
    assert "IDA21 FCV Policy Commitment" not in paragraphs
    assert "FCV Envelope alignment" not in paragraphs
    assert "Qualitative IDA21 FCV Policy Commitment observation." in paragraphs
    assert any(p.startswith("2. Which priority reforms and trajectory-shifting actions") for p in paragraphs)
    assert "Draft review comments" not in paragraphs
    assert "Building on the strategic overview" not in text
    assert "Moving from corporate alignment" not in text
    assert "Annex A. Basis and limitations" in paragraphs
    assert "Evidence base and verification flags" not in paragraphs
    assert any(p.startswith("Documents reviewed.") for p in paragraphs)
    assert "Before the meeting and for operations" in paragraphs
    assert "Before the meeting" in paragraphs
    assert "Confirm delivery unit staffing for lagging communes." in paragraphs
    assert "Verify community targeting with CMU" not in paragraphs


def test_phase2_5_priority_and_cmu_lead_ins_render_below_headings_in_docx(make_valid_result):
    result, evidence = make_valid_result
    segues = SectionSegues(
        rra_and_strategy="Guinea's CPF ties mining-corridor stability to governance delivery across three northern prefectures.",
        corporate_checkpoints="Against those country drivers, the checkpoints below test IDA21 policy commitments in Guinea.",
        core_questions="Moving from corporate benchmarks into the analytical core, the four questions probe how well Guinea's CPF addresses structural exclusion.",
        priority_measures="Taken together, these analytical gaps point to targeted adjustments that ROC reviewers can request in the Guinea program.",
        cmu_downstream="Beyond formal ROC conditions, these operational notes flag implementation risks for the Guinea country team.",
    )
    pa_id = result.priority_areas[0].priority_area_id
    findings = tuple(
        CoreFinding(
            question=q,
            assessment="Partially addresses",
            summary="Guinea's draft names fragility drivers without linking them to prefectural allocations.",
            basis="assessed",
            evidence_ids=("ev-1",),
            priority_area_ids=(pa_id,),
        )
        for q in CoreQuestion
    )
    enriched = result.model_copy(
        update={
            "core_findings": findings,
            "corporate_checkpoints": CorporateCheckpoints(
                ida21_fcv_policy_commitment=CorporateCheckpoint(
                    note="The draft partially reflects drivers but needs stronger targeting in border prefectures.",
                    evidence_ids=("ev-1",),
                ),
                fcv_envelope_alignment=CorporateCheckpoint(
                    note="Allocation triggers are referenced at a high level and require operational follow-up.",
                    evidence_ids=("ev-1",),
                ),
            ),
            "section_segues": segues,
            "cmu_downstream_notes": (
                CmuDownstreamNote(
                    title="Verify mining corridor grievance channels",
                    note="Confirm local grievance redress links directly with prefectural authorities.",
                    category="cmu_check",
                    evidence_ids=("ev-1",),
                ),
            ),
        }
    )

    docx_bytes = build_docx(enriched, evidence=evidence, hydrated_referrals=())
    paragraphs = [p.text for p in Document(BytesIO(docx_bytes)).paragraphs if p.text.strip()]

    for heading, expected_segue in (
        ("Priority measures to strengthen the draft CPF", segues.priority_measures),
        ("Before the meeting and for operations", segues.cmu_downstream),
    ):
        idx = paragraphs.index(heading)
        assert expected_segue in paragraphs[idx + 1 : idx + 3]

    # The three retired lead-ins are no longer rendered.
    for retired in (segues.rra_and_strategy, segues.corporate_checkpoints, segues.core_questions):
        assert retired not in paragraphs


def test_phase2_5_import_session_restores_review_and_exports_docx(make_valid_result):
    result, evidence = make_valid_result
    app = create_app({"TESTING": True})
    client = app.test_client()
    evidence_items = evidence.values() if isinstance(evidence, dict) else evidence

    payload = {
        "schema_version": "cpf_screener_session_v1",
        "country": "Guinea",
        "result": {
            **result.model_dump(mode="json"),
            "evidence_by_id": {item.evidence_id: item.model_dump(mode="json") for item in evidence_items},
            "peer_email": None,
            "email_text": "",
            "email_edited": False,
            "email_stale": False,
            "email_error": None,
            "email_fallback": False,
            "prior_comment_report": None,
            "prior_comment_error": None,
            "assistant_history": [],
        },
        "evidence_by_id": {item.evidence_id: item.model_dump(mode="json") for item in evidence_items},
        "assistant_history": [
            {"role": "user", "text": "Which priority actions matter most for ROC?"},
            {"role": "assistant", "text": "Priority 1 focuses on conflict-sensitive targeting."},
        ],
    }

    imported = client.post("/api/reviews/import-session", json=payload)
    assert imported.status_code == 200
    body = imported.get_json()
    assert body["country"] == "Guinea"
    assessment_id = body["assessment_id"]
    assert body["result"]["overall_read"] == result.overall_read

    export_resp = client.get(f"/api/reviews/{assessment_id}/export.docx")
    assert export_resp.status_code == 200
    doc_text = "\n".join(p.text for p in Document(BytesIO(export_resp.data)).paragraphs)
    assert "Overall assessment" in doc_text
    assert "Priority areas for strengthening" in doc_text


def test_phase2_5_trusted_hosts_and_web_search_diversity_with_provider_fallback():
    assert is_standard_trusted_host("https://www.reuters.com/world/africa/example-2026-03-01/")
    assert is_standard_trusted_host("https://acleddata.com/report/guinea-2026")
    assert is_standard_trusted_host("https://documents.worldbank.org/en/publication/example")
    assert not is_standard_trusted_host("https://random-blog.blogspot.com/2026/post")
    assert not is_standard_trusted_host("https://x.com/user/status/123")

    query_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "maifactory" in url:
            body = json.loads(request.content.decode("utf-8"))
            if "openai/responses" in url:
                query = body.get("input", "")
                query_calls.append(str(query))
                idx = len(query_calls)
                if idx == 1:
                    return httpx.Response(
                        200,
                        json={
                            "output": [
                                {
                                    "type": "message",
                                    "content": [
                                        {
                                            "type": "output_text",
                                            "text": (
                                                "Reuters reported election unrest in Conakry on 2026-03-14 ahead of constitutional milestones [1]. "
                                                "UN OCHA noted humanitarian funding pressures across Upper Guinea on 2026-02-20 [2]."
                                            ),
                                            "annotations": [
                                                {
                                                    "type": "url_citation",
                                                    "url": "https://www.reuters.com/world/africa/guinea-update-2026",
                                                    "title": "Guinea political transition update",
                                                },
                                                {
                                                    "type": "url_citation",
                                                    "url": "https://www.unocha.org/publications/report/guinea/situation-2026",
                                                    "title": "Guinea Humanitarian Update",
                                                },
                                            ],
                                        }
                                    ],
                                }
                            ]
                        },
                    )
                if idx == 2:
                    return httpx.Response(
                        200,
                        json={
                            "output": [
                                {
                                    "type": "message",
                                    "content": [
                                        {
                                            "type": "output_text",
                                            "text": "Crisis Group tracked constitutional dialogue tensions across Guinea on 2026-01-18 [1].",
                                            "annotations": [
                                                {
                                                    "type": "url_citation",
                                                    "url": "https://www.crisisgroup.org/africa/west-africa/guinea/briefing-2026",
                                                    "title": "Guinea Dialogue Briefing",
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
                        "output": [
                            {
                                "type": "message",
                                "content": [
                                    {
                                        "type": "output_text",
                                        "text": "IMF completed macroeconomic and governance review discussions in Guinea on 2026-02-25 [1].",
                                        "annotations": [
                                            {
                                                "type": "url_citation",
                                                "url": "https://www.imf.org/en/Countries/GIN/guinea-review-2026",
                                                "title": "Guinea Economic Assessment",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    },
                )
            if "gemini/responses" in url:
                return httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {"parts": [{"text": "No additional Gemini sources."}]},
                                "groundingMetadata": {"groundingChunks": []},
                            }
                        ]
                    },
                )
            # Anthropic normalization call
            user_text = body["messages"][0]["content"][0]["text"]
            passage_ids = list(dict.fromkeys(re.findall(r'"(s\d+p\d+)"', user_text)))
            observations = [
                {
                    "passage_id": pid,
                    "relevance": "Shapes current political, humanitarian, and macroeconomic transition risks in Guinea.",
                    "context_kind": "current_development",
                    "source_quality": "reporting",
                    "fcv_relevant": True,
                }
                for pid in passage_ids
            ]
            return httpx.Response(
                200,
                json={
                    "stopReason": "end_turn",
                    "output": {
                        "message": {
                            "content": [
                                {
                                    "text": json.dumps({"observations": observations})
                                }
                            ]
                        }
                    },
                },
            )
        if "reuters.com" in url:
            return httpx.Response(403, text="Cloudflare challenge", request=request)
        if "unocha.org" in url:
            html = (
                '<html><head><title>Guinea Humanitarian Update</title>'
                '<meta property="article:published_time" content="2026-02-20T09:00:00Z">'
                '<meta property="article:modified_time" content="2026-04-02T10:00:00Z">'
                '</head><body><article><p>UN OCHA detailed localized displacement and food price pressures across Upper Guinea border prefectures in 2026.</p></article></body></html>'
            )
            return httpx.Response(200, text=html, headers={"content-type": "text/html"}, request=request)
        return httpx.Response(403, text="Forbidden", request=request)

    mai_client = httpx.Client(transport=httpx.MockTransport(handler))
    public_client = httpx.Client(transport=httpx.MockTransport(handler))
    mai_gateway = MaiPositModelGateway(
        base_url="https://mai.example.test/maifactory",
        team_name="TEAM1",
        source_type="job",
        token_provider=lambda: "token-123",
        client=mai_client,
    )
    gateway = MaiPositResearchGateway(
        mai_gateway=mai_gateway,
        public_client=public_client,
    )
    claims = gateway.search(
        "country: Guinea\nreview_date: 2026-10-01\nprimary_cpf_excerpt: SYNTHETIC_EXCERPT"
    )

    assert len(query_calls) == 3
    assert len(claims) >= 3
    verifications = {claim.source_url: claim.verification for claim in claims}
    assert verifications["https://www.unocha.org/publications/report/guinea/situation-2026"] == "verified"
    assert verifications["https://www.reuters.com/world/africa/guinea-update-2026"] == "partially_verified"
    assert verifications["https://www.crisisgroup.org/africa/west-africa/guinea/briefing-2026"] == "partially_verified"
    assert len({claim.publisher for claim in claims}) >= 3

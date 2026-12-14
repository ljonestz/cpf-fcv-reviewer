# ruff: noqa: E501
"""Track O (pilot output): readout summary, priority labels, stage-aware close,
deduplicated Basis, cited-only sources and non-ASCII round trips."""

import json
import re
import textwrap
from datetime import date
from io import BytesIO
from pathlib import Path

from docx import Document
from test_frontend_download import COMMON_HARNESS, run_node

from cpf_fcv_reviewer import export_docx
from cpf_fcv_reviewer.contracts import (
    BeforeReview,
    CmuDownstreamNote,
    CoreFinding,
    CoreQuestion,
    EvidenceItem,
    ReviewDraft,
    ReviewResult,
)
from cpf_fcv_reviewer.persistent_store import _decode, _encode
from cpf_fcv_reviewer.review_engine import REPAIRABLE_ISSUE_CODES, _preserve_readout_fields
from cpf_fcv_reviewer.review_profiles import (
    STAGE_CLOSE_LABELS,
    STAGE_FOR_LABELS,
    STAGE_RAISE_LABELS,
    emphasis_label,
    stage_close_label,
    stage_later_label,
)
from cpf_fcv_reviewer.runtime import MECHANICAL_REPAIR_RETRY_CODES
from cpf_fcv_reviewer.validators import readout_overview_repeats, validate_review

JS = Path("src/cpf_fcv_reviewer/static/app.js")
HTML = Path("src/cpf_fcv_reviewer/templates/index.html")
NEW_FIELDS = ("readout_overview", "before_review", "review_close")


def _with_areas(result, emphases):
    base = result.priority_areas[0]
    areas = tuple(
        base.model_copy(update={"priority_area_id": f"pa-{i}", "heading": f"Area {i}", "emphasis": e})
        for i, e in enumerate(emphases, start=1)
    )
    return areas


def _core_result(result, **updates):
    findings = tuple(
        CoreFinding(question=q, assessment=f"Finding {q.value}.", basis="assessed", evidence_ids=("ev-1",))
        for q in CoreQuestion
    )
    return result.model_copy(update={"core_findings": findings, **updates})


# --- Schema compatibility -------------------------------------------------

def test_old_format_session_without_new_fields_still_loads(make_valid_result):
    result, _ = make_valid_result
    payload = result.model_dump(mode="json")
    for key in NEW_FIELDS:
        payload.pop(key)
    for area in payload["priority_areas"]:
        area.pop("emphasis")
    loaded = ReviewResult.model_validate(payload)
    assert loaded.readout_overview == ""
    assert loaded.before_review is None
    assert loaded.review_close == ""
    assert loaded.priority_areas[0].emphasis is None
    assert emphasis_label(loaded.metadata.review_stage, None) == ""


def test_old_format_saved_session_imports_and_exports(completed_coordinator_review):
    app, client, assessment_id = completed_coordinator_review
    result = client.get(f"/api/reviews/{assessment_id}/result").get_json()
    evidence = result.pop("evidence_by_id")
    for key in NEW_FIELDS:
        result.pop(key, None)
    for area in result["priority_areas"]:
        area.pop("emphasis", None)
    imported = client.post("/api/reviews/import-session", json={
        "format": "cpf-screener-session", "version": 1, "country": "Benin",
        "result": {k: v for k, v in result.items() if k in ReviewResult.model_fields},
        "evidence_by_id": evidence,
    })
    assert imported.status_code == 200, imported.get_json()
    new_id = imported.get_json()["assessment_id"]
    exported = client.get(f"/api/reviews/{new_id}/export.docx")
    assert exported.status_code == 200
    paragraphs = [p.text for p in Document(BytesIO(exported.data)).paragraphs]
    # Older sessions fall back to the earlier close and a country-named fit heading.
    assert "Fit with Benin's fragility context and the FCV Strategy" in paragraphs
    assert not any(p.startswith("Before the ROC/OC") for p in paragraphs)


# --- Priority labels --------------------------------------------------------

def test_more_than_two_raise_labels_are_downgraded_in_rank_order(make_valid_result):
    result, _ = make_valid_result
    areas = _with_areas(result, ["consider", "raise", "raise", "raise", "raise"])
    capped = result.model_copy(update={"priority_areas": areas})
    rebuilt = ReviewResult.model_validate(capped.model_dump(mode="json"))
    assert [a.emphasis for a in rebuilt.priority_areas] == [
        "consider", "raise", "raise", "consider", "consider"
    ]
    draft_payload = rebuilt.model_dump(mode="json", exclude={"metadata", "document_coverage"})
    draft_payload["priority_areas"] = [
        {**a, "emphasis": "raise"} for a in draft_payload["priority_areas"]
    ]
    draft_payload["coverage_note"] = "Coverage."
    draft = ReviewDraft.model_validate(draft_payload)
    assert [a.emphasis for a in draft.priority_areas].count("raise") == 2


def test_stage_labels_are_application_owned_and_match_the_frontend():
    assert stage_close_label("roc_oc") == "Before the ROC/OC"
    assert stage_close_label("concept_review") == "Before the Concept Review"
    assert stage_close_label("early_drafting") == "Before the next review"
    assert stage_later_label("finalization") == "Later"
    assert stage_later_label("response_to_comments") == "Later"
    assert stage_later_label("decision_review") == "After approval"
    assert emphasis_label("roc_oc", "raise") == "Raise at the ROC/OC"
    assert emphasis_label("roc_oc", "consider") == "Consider"
    javascript = JS.read_text(encoding="utf-8")
    for name, mapping in (
        ("STAGE_CLOSE_LABELS", STAGE_CLOSE_LABELS),
        ("STAGE_FOR_LABELS", STAGE_FOR_LABELS),
        ("STAGE_RAISE_LABELS", STAGE_RAISE_LABELS),
    ):
        block = javascript.split(f"const {name} = {{", 1)[1].split("};", 1)[0]
        assert dict(re.findall(r'(\w+): "([^"]+)"', block)) == dict(mapping)
    assert "Must" not in "".join(STAGE_RAISE_LABELS.values())


# --- readout_overview validator --------------------------------------------

def test_readout_overview_copy_is_an_advisory_repair_eligible_issue(make_valid_result):
    result, _ = make_valid_result
    copied = result.model_copy(update={
        "readout_overview": "Guinea faces local tensions.\n\nthe cpf has a useful foundation, but needs a clearer delivery narrative",
    })
    assert readout_overview_repeats(copied)
    issues = validate_review(copied, evidence_ids={"ev-1"}, prohibited_terms=set())
    issue = next(i for i in issues if i.code == "readout_overview_repeats_overall_read")
    assert issue.severity == "advisory"
    assert issue.code in REPAIRABLE_ISSUE_CODES
    assert issue.code not in MECHANICAL_REPAIR_RETRY_CODES
    reworded = result.model_copy(update={
        "readout_overview": "The foundation is useful. The chair should ask for a clearer delivery story.",
    })
    assert not readout_overview_repeats(reworded)
    assert not readout_overview_repeats(result)


def test_repair_keeps_readout_fields_the_repair_draft_omitted(make_valid_result):
    result, _ = make_valid_result
    original = result.model_copy(update={
        "readout_overview": "Overview.", "review_close": "Close.",
        "before_review": BeforeReview(for_review="Settle it.", after_approval="Later work."),
        "priority_areas": _with_areas(result, ["raise"]),
    })
    payload = original.model_dump(mode="json", exclude={"metadata", "document_coverage"})
    for key in NEW_FIELDS:
        payload.pop(key)
    payload["priority_areas"][0].pop("emphasis")
    payload["coverage_note"] = "Coverage."
    repaired = _preserve_readout_fields(original, ReviewDraft.model_validate(payload))
    assert repaired.readout_overview == "Overview."
    assert repaired.review_close == "Close."
    assert repaired.before_review == original.before_review
    assert repaired.priority_areas[0].emphasis == "raise"


# --- Word export ------------------------------------------------------------

def _current(evidence_id, *, url, title, when):
    return EvidenceItem(
        evidence_id=evidence_id, evidence_type="current_context", text=f"Text {evidence_id}.",
        confidence="medium", source_url=url, source_title=title, source_publisher="United Nations",
        source_date=when, supporting_quote=f"Text {evidence_id}.", verification="verified",
    )


def _pilot_docx(make_valid_result, *, evidence_extra=None, cite=("ev-1", "current-001")):
    result, evidence = make_valid_result
    areas = _with_areas(result, ["raise", "consider"])
    areas = tuple(a.model_copy(update={"evidence_ids": cite}) for a in areas)
    staged = _core_result(
        result,
        metadata=result.metadata.model_copy(update={"review_stage": "roc_oc"}),
        priority_areas=areas,
        readout_overview="Para one.\n\nPara two.",
        before_review=BeforeReview(for_review="Settle the scenarios.", after_approval="The PLR can carry indicators."),
        review_close="Shared aim. Not all now.\n\nQuestions. Priority measure 1.\n\nThe PLR follows.",
        cmu_downstream_notes=(
            CmuDownstreamNote(title="Old check", note="A CMU check that must not appear.", category="cmu_check"),
            CmuDownstreamNote(title="Ops", note="Operations note. Second sentence.", category="downstream_operations"),
        ),
        limitations=(
            "This is a limited FCV diagnostic-framing assessment. RRA alignment was not assessed or rated.",
            "No CLR or PLR was supplied, so commitment could not be assessed.",
            "Current-context evidence covers a small number of recent observations.",
            "One figure in the package was detected but is not readable as text.",
            "Part or all of this review ran on Claude Sonnet 5.5 because Claude Opus 5.5 had reached its usage limit. Output quality may differ.",
            "No CLR or PLR was supplied, so commitment could not be assessed.",
        ),
    )
    all_evidence = {
        **evidence,
        "current-001": _current("current-001", url="https://news.un.org/es/story/1", title="Yemen: la escalada", when=date(2026, 12, 2)),
        **(evidence_extra or {}),
    }
    data = export_docx.build_docx(staged, evidence=all_evidence, hydrated_referrals=(), country="Yemen")
    return Document(BytesIO(data))


def test_word_export_has_caution_line_labels_close_and_ordered_basis(make_valid_result):
    document = _pilot_docx(make_valid_result, evidence_extra={
        "current-002": _current("current-002", url="https://www.worldbank.org/u", title="Uncited", when=None),
    })
    paragraphs = [p.text for p in document.paragraphs]
    cautions = [p for p in paragraphs if "LLMs are not magic" in p]
    assert cautions == [f"{export_docx.WORD_CAUTION_TITLE} {export_docx.WORD_CAUTION}"]
    assert export_docx.FIRST_PASS_NOTE in cautions[0]
    assert export_docx.RECOMMENDATION_NOTE not in paragraphs
    assert not any(export_docx.MODEL_NOTE in p for p in paragraphs)
    assert "Fit with Yemen's fragility context and the FCV Strategy" in paragraphs

    headings = [p for p in document.paragraphs if p.style.name == "Heading 2" and p.text.startswith(("1. Area", "2. Area"))]
    assert headings[0].text.endswith("Raise at the ROC/OC") and headings[1].text.endswith("Consider")
    label_run = headings[0].runs[-1]
    assert not label_run.bold and label_run.font.color.rgb == export_docx.MUTED

    assert "Before the ROC/OC and for operations" in paragraphs
    close = paragraphs.index("Before the ROC/OC and for operations")
    assert paragraphs[close + 1] == "Before the ROC/OC"
    assert paragraphs.index("For operations") > close
    assert not any("A CMU check that must not appear." in p for p in paragraphs)
    assert "Before the meeting and for operations" not in paragraphs

    basis = paragraphs[paragraphs.index(export_docx.BASIS_ANNEX_HEADING):]
    order = ["Purpose and boundary.", "Documents reviewed.", "Documents not available.", "Time limits.", "External sources.", "Model note."]
    positions = [next(i for i, p in enumerate(basis) if p.startswith(label)) for label in order]
    assert positions == sorted(positions)
    assert export_docx.ABSENCE_RULE in basis[positions[2]]
    assert "limited FCV diagnostic-framing" in basis[positions[0]]
    assert sum("No CLR or PLR was supplied" in p for p in basis) == 1
    assert basis[positions[5]].endswith(export_docx.FALLBACK_MODEL_LINE)
    assert not any("usage limit" in p for p in basis)
    assert basis[-1] == export_docx.CLOSING_BOUNDARY
    # Only the cited source is listed (Yemen regression).
    sources = [p for p in basis if p.startswith("1. United Nations")]
    assert sources and "2026-12-02" in sources[0]
    assert not any("Uncited" in p for p in basis)


def test_basis_never_says_no_sources_when_the_body_cites_current_context(make_valid_result):
    result, evidence = make_valid_result
    cited = result.priority_areas[0].model_copy(update={"evidence_ids": ("ev-1", "current-009")})
    staged = _core_result(result, priority_areas=(cited,))
    # Cited current-context evidence without its details is reported as unresolved,
    # never as "no sources".
    sources, unresolved = export_docx.cited_external_sources(staged, evidence)
    assert sources == [] and unresolved
    # With nothing current cited, the short "no sources" line is used.
    plain = _core_result(result)
    paragraphs = [p.text for p in Document(BytesIO(export_docx.build_docx(
        plain, evidence=evidence, hydrated_referrals=(),
    ))).paragraphs]
    assert export_docx.NO_EXTERNAL_SOURCES_LINE in paragraphs
    assert export_docx.cited_external_sources(plain, evidence) == ([], False)


def test_undated_source_is_marked_page_undated():
    item = _current("current-003", url="https://example.org/a", title="Blog", when=None)
    line = export_docx.external_source_line(1, item)
    assert "(page undated)" in line
    assert "Outside the standard trusted list" in line


def test_caution_box_second_line_matches_word_export():
    html = HTML.read_text(encoding="utf-8")
    caveat = html.split('class="llm-caveat screener-caveat"', 1)[1].split("</aside>", 1)[0]
    lines = re.findall(r"<p>(.*?)</p>", caveat)
    assert lines[1] == export_docx.FIRST_PASS_NOTE


# --- Website renderers ------------------------------------------------------

PILOT_HARNESS = COMMON_HARNESS + r'''
function textOf(n) { return n.textContent || ""; }
const base = {
  metadata: {review_stage: "roc_oc", current_evidence_limitation: null},
  overall_read: "Detailed overall paragraph.",
  alignment_readout: "RRA.", strategy_readout: "Strategy.",
  core_findings: [{question: "drivers_priorities", assessment: "F.", evidence_ids: ["current-001"]}],
  priority_areas: [
    {priority_area_id: "p1", heading: "First", assessment: "A.", why_it_matters: "W.", recommended_action: "R.", readout_summary: "S1.", illustrative_wording: "", evidence_ids: ["current-001"], emphasis: "raise"},
    {priority_area_id: "p2", heading: "Second", assessment: "A.", why_it_matters: "W.", recommended_action: "R.", readout_summary: "S2.", illustrative_wording: "", evidence_ids: [], emphasis: "consider"},
  ],
  cmu_downstream_notes: [
    {title: "Check annex", category: "cmu_check", note: "Check the annex."},
    {title: "Ops", category: "downstream_operations", note: "Operations note."},
  ],
  limitations: ["No PLR was supplied.", "Part or all of this review ran on X because Y had reached its usage limit."],
  document_coverage: {primary_document: "Yemen CPF.docx", package_documents: [], context_documents: [], coverage_note: "Note."},
  evidence_by_id: {
    "current-001": {evidence_type: "current_context", source_url: "https://news.un.org/es/story/1", source_title: "Yemen: la escalada de los combates", source_publisher: "United Nations", source_date: "2026-12-02"},
    "current-004": {evidence_type: "current_context", source_url: "https://freedomhouse.org/x", source_title: "Uncited report", source_publisher: "Freedom House"},
  },
};
const pilot = {...base,
  readout_overview: "Chair paragraph one.\n\nChair paragraph two.",
  before_review: {for_review: "Settle the scenarios.", after_approval: "The PLR can carry indicators."},
  review_close: "Shared aim.\n\nQuestions for the meeting.\n\nWhat can follow.",
};
global.fetch = async () => ({ok: true, status: 200, json: async () => pilot});
require(process.argv[1]);
const hooks = window.__cpfFcvReviewerTestHooks;
'''


def test_website_renders_new_readout_labels_close_and_cited_sources():
    harness = textwrap.dedent(
        PILOT_HARNESS
        + r'''
        nodes["#country"].value = "Yemen";
        const echoedPilot = {...base,
          readout_overview: "Chair paragraph one.\n\nChair paragraph two.",
          before_review: {
            for_review: "At this ROC/OC, settle the scenarios.",
            after_approval: "The PLR can carry indicators.",
          },
          review_close: "Shared aim.\n\nQuestions for the meeting.\n\nWhat can follow.",
        };
        const s = textOf(hooks.renderFiveMinuteReadout(echoedPilot));
        const d = textOf(hooks.renderDetailedAnalysis(echoedPilot));
        const must = (cond, msg) => { if (!cond) { console.error(msg + "\n" + s + "\n---\n" + d); process.exit(1); } };
        must(s.includes("Chair paragraph one.") && !s.includes("Detailed overall paragraph."), "readout_overview not used");
        must(s.includes("First Raise at the ROC/OC") && s.includes("Second Consider"), "readout labels missing");
        must(s.includes("Before the ROC/OC") && s.includes("For the ROC/OC: Settle the scenarios.") && !s.includes("At this ROC/OC") && s.includes("After approval: The PLR can carry indicators."), "readout close wrong");
        must(!s.includes("Check annex") && !s.includes("The detailed analysis sets out"), "old close still shown");
        must(d.includes("Fit with Yemen's fragility context"), "country heading missing");
        must(d.includes("First Raise at the ROC/OC"), "detailed label missing");
        must(d.includes("Before the ROC/OC and for operations") && d.includes("Shared aim.") && d.includes("For operations") && !d.includes("Check the annex."), "detailed close wrong");
        const basis = d.slice(d.lastIndexOf("Basis and limitations"));
        const order = ["Purpose and boundary.", "Documents reviewed.", "Documents not available.", "External sources.", "Model note."];
        let cursor = 0;
        for (const label of order) { const i = basis.indexOf(label, cursor); must(i >= cursor, "basis order: " + label); cursor = i; }
        must(basis.includes("Yemen: la escalada de los combates") && !basis.includes("Uncited report"), "sources not cited-only");
        must(!basis.includes("No external public sources"), "Yemen contradiction");
        must(basis.includes("Part of this review used a fallback model; quality may differ.") && !basis.includes("usage limit"), "fallback line");
        must(basis.trim().endsWith("not a compliance, eligibility, adequacy or clearance decision."), "closing boundary");
        '''
    )
    completed = run_node(harness)
    assert completed.returncode == 0, completed.stderr + completed.stdout


def test_website_falls_back_for_old_sessions():
    harness = textwrap.dedent(
        PILOT_HARNESS
        + r'''
        const old = {...base, priority_areas: base.priority_areas.map(({emphasis, ...rest}) => rest)};
        const s = textOf(hooks.renderFiveMinuteReadout(old));
        const d = textOf(hooks.renderDetailedAnalysis(old));
        const must = (cond, msg) => { if (!cond) { console.error(msg + "\n" + s + "\n---\n" + d); process.exit(1); } };
        must(s.includes("Detailed overall paragraph."), "overall_read fallback missing");
        must(!s.includes("Raise at") && !s.includes("Consider"), "labels shown for old session");
        must(s.includes("Before the meeting") && s.includes("Check annex") && s.includes("The detailed note sets out"), "old close missing");
        must(d.includes("Before the meeting and for operations") && d.includes("Check the annex."), "old detailed close missing");
        '''
    )
    completed = run_node(harness)
    assert completed.returncode == 0, completed.stderr + completed.stdout


# --- Non-ASCII ------------------------------------------------------------

def test_session_store_round_trips_non_ascii_quotes():
    quote = 'los hutíes tomaron posiciones estratégicas [English translation: the Houthis took positions]'
    assert _decode(_encode({"result": {"overall_read": quote}})) == {"result": {"overall_read": quote}}


# --- Prompt guardrails (item 8) -------------------------------------------

def test_review_prompt_carries_pilot_prose_rules_and_keeps_guardrails():
    from cpf_fcv_reviewer.prompts import load_prompt

    prompt = " ".join(load_prompt("review").split())
    assert prompt.startswith("Version: 4.6.1")
    for phrase in (
        '"parts ways", "carry weight"', '"drivers-to-outcomes"', '"rather than a slogan"',
        '"working filter"', '"equally specific"', '"the supplied text"', '"coherent logic"',
        '"defensible basis"', "No meta lead-ins", 'State consequences conditionally ("could", "may")',
        "No endorsement phrasing", "Vary paragraph openings too", "Keep priority measures at CPF strategic level",
        "readout_overview: 110-140 words in two paragraphs", "must never repeat any of its sentences",
        'emphasis: "raise" for at most two measures', "before_review", "review_close",
        "a ROC/OC covers decision-critical inconsistencies and final text only",
        "An item can wait only if the PLR, annual business planning or a named operation will carry it",
        "[English translation: ...]", "Select 3-4 material",
        "The draft CPF builds...", "The central weakness is...",
        "Keep country-level development, poverty, unemployment, or conflict statistics out of overall_read and readout_overview",
        "put one main idea or at most two closely linked gaps in a sentence",
        "avoid sentences with long lists of three or more items",
        '"Against that..."',
        # Existing guardrails stay intact.
        "You must not determine policy applicability, compliance, clearance, eligibility",
        "Do not make any policy, compliance, eligibility, endorsement, or clearance determination.",
        "Use only supplied evidence identifiers and real supplied locators.",
    ):
        assert phrase in prompt, phrase
    rules = prompt.split("Never use these phrases", 1)[0]
    assert "parts ways" not in rules.split("Reader, voice and report flow", 1)[1]


def test_review_prompt_varies_openers_and_requires_action_led_headings():
    from cpf_fcv_reviewer.prompts import load_prompt

    prompt = " ".join(load_prompt("review").split())
    for phrase in (
        'Never open an answer with a bare one- or two-word verdict such as "Partly.",',
        '"partly" may open at most one of them',
        "never a bare \"Partly.\"",
        "Each priority_areas heading is also action-led: it starts with a verb",
        '"driver-to-outcome" (and "driver-to-result")', '"well developed"',
    ):
        assert phrase in prompt, phrase
    assert 'A short verdict ("Largely yes' not in prompt


def _basis_result(make_valid_result, coverage_note, limitations):
    result, _ = make_valid_result
    return result.model_copy(update={
        "document_coverage": result.document_coverage.model_copy(update={"coverage_note": coverage_note}),
        "limitations": tuple(limitations),
    })


ETHIOPIA_LIKE_NOTE = (
    "The draft CPF was read as the principal lens. No results framework, annex or CLR was "
    "available, and missing items are not treated as evidence of absence. Strategy ratings rest "
    "on approved Strategy statements; staffing was not assessed as a drafting gap."
)
ETHIOPIA_LIKE_LIMITATIONS = (
    "Strategy staffing and capability commitments are corporate matters and were not assessed as drafting gaps.",
    "The CLR and PLR were not supplied, so demonstrated commitment could not be compared.",
    "Part or all of this review ran on X because Y had reached its usage limit.",
    "This is an advisory analytical review. It makes no determination on policy applicability, compliance or clearance.",
    "The note is advisory and qualitative, and makes no policy, compliance, eligibility or classification determination.",
)


def test_basis_drops_near_duplicates_and_absence_restatements(make_valid_result):
    result = _basis_result(make_valid_result, ETHIOPIA_LIKE_NOTE, ETHIOPIA_LIKE_LIMITATIONS)
    note = export_docx.basis_coverage_note(result)
    assert "evidence of absence" not in note and "staffing was not assessed" in note
    groups = export_docx.basis_limitation_groups(result)
    flat = [item for items in groups.values() for item in items]
    assert not any("staffing and capability" in item for item in flat)
    assert not any("no determination" in item for item in flat)
    assert any("CLR and PLR were not supplied" in item for item in groups["missing"])
    assert groups["fallback"], "the fallback note is never treated as a duplicate"


def test_website_basis_dedupe_matches_word_export():
    harness = textwrap.dedent(
        COMMON_HARNESS
        + r'''
        require(process.argv[1]);
        const hooks = window.__cpfFcvReviewerTestHooks;
        const r = {metadata: {}, document_coverage: {coverage_note: NOTE}, limitations: LIMS};
        const note = hooks.basisCoverageNote(r);
        const groups = hooks.basisLimitationGroups(r);
        const flat = Object.values(groups).flat();
        const ok = !note.includes("evidence of absence") && note.includes("staffing was not assessed")
          && !flat.some((x) => x.includes("staffing and capability"))
          && !flat.some((x) => x.includes("no determination"))
          && groups.missing.some((x) => x.includes("CLR and PLR were not supplied"))
          && groups.fallback.length === 1;
        if (!ok) { console.error(JSON.stringify({note, groups})); process.exit(1); }
        '''
    ).replace("NOTE", json.dumps(ETHIOPIA_LIKE_NOTE)).replace("LIMS", json.dumps(list(ETHIOPIA_LIKE_LIMITATIONS)))
    completed = run_node(harness)
    assert completed.returncode == 0, completed.stderr

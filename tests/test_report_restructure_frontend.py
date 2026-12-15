# ruff: noqa: E501
import textwrap
from pathlib import Path

from test_frontend_download import COMMON_HARNESS, run_node

JS = Path("src/cpf_fcv_reviewer/static/app.js")
HTML = Path("src/cpf_fcv_reviewer/templates/index.html")


def _function_source(javascript: str, name: str) -> str:
    body = javascript.replace("\r\n", "\n").split(f"function {name}(", 1)[1]
    return body.split("\nfunction ", 1)[0].split("\nconst ", 1)[0]


def test_five_minute_renderer_is_plain_overall_measures_and_before_meeting():
    javascript = JS.read_text(encoding="utf-8")
    renderer = _function_source(javascript, "renderFiveMinuteReadout")

    assert "readout_summary" in renderer
    assert "firstSentences(area.recommended_action, 2)" in renderer
    assert '"Overall assessment"' in renderer
    assert '"Priority measures"' in renderer
    assert '"Before the meeting"' in renderer
    assert "The detailed note sets out the full reasoning" in renderer
    for retired in (
        "renderReadoutPanel",
        "renderReadoutBlock",
        "renderCorporateCheckpoints",
        "renderCoreFindings",
        "renderBasisAndLimitations",
        "fr-pair",
        "framing",
        "Evidence",
    ):
        assert retired not in renderer
    assert "fr-scorecard" in renderer
    assert "fr-sc-count" in renderer
    assert "renderPrioritySummaryTable" in javascript
    assert "fr-pri-table" in javascript


def test_detailed_renderer_section_order_headings_and_basis_last():
    javascript = JS.read_text(encoding="utf-8")
    renderer = _function_source(javascript, "renderDetailedAnalysisView")

    markers = [
        '"sec-overall"',
        "fitHeading()",
        "How well does the draft ${docType} respond to the RRA and current FCV dynamics?",
        "How does the draft ${docType} contribute to current FCV Strategy priorities?",
        "Assessment against the four review questions",
        "Corporate checkpoints",
        "Priority measures to strengthen the draft ${docType}",
        "closeTitle",
        "renderPriorComments(result)",
        "renderBasisAndLimitations(result, numbers.get",
    ]
    positions = [renderer.index(marker, renderer.index("const fragment")) for marker in markers[:1]]
    cursor = positions[0]
    for marker in markers[1:]:
        # Section bodies come after the TOC list, so search from the body start.
        cursor = renderer.index(marker, cursor)
    assert "CPF / CEN" not in renderer
    assert "Basis and important limitations" not in javascript
    assert "Evidence base and verification flags" not in javascript
    assert "renderEvidenceAnnex" not in javascript
    assert "evidence-annex" not in javascript
    assert "evidence-annex" not in HTML.read_text(encoding="utf-8")


def test_no_where_to_act_destination_pill_or_removed_labels_in_core_layout():
    javascript = JS.read_text(encoding="utf-8")
    assert "Where to act" not in javascript
    assert "DESTINATION_LABELS" not in javascript
    assert "fr-pill" not in javascript
    assert "FALLBACK_SEGUES" not in javascript
    assert "Illustrative wording" in javascript
    assert "area.illustrative_wording" in javascript


def test_framing_only_in_basis_and_limitations_and_not_in_results_header():
    javascript = JS.read_text(encoding="utf-8")
    render_result = _function_source(javascript, "renderResult")
    assert "proposed_context_framing" not in render_result
    assert "context-framing" not in javascript
    assert "not an official classification" in javascript
    assert javascript.count("proposed_context_framing") == javascript.count(
        "result.proposed_context_framing"
    )
    basis = _function_source(javascript, "renderFramingParagraph")
    assert "Framing used for this review" in basis
    assert "coordinator_override" in basis


def test_single_word_download_without_summary_view_and_zero_inner_html():
    javascript = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    assert "view=summary" not in javascript
    assert "export-readout-docx" not in javascript
    assert "export-readout-docx" not in html
    assert "Download five-minute readout" not in html
    assert 'id="export-docx" type="button">Download Word report</button>' in html
    assert "innerHTML" not in javascript


def test_new_ui_strings_have_no_em_dashes():
    javascript = JS.read_text(encoding="utf-8")
    for name in (
        "renderFiveMinuteReadout",
        "renderBasisAndLimitations",
        "renderDetailedAnalysisView",
        "renderPriorityAreas",
        "renderCmuDownstreamNotes",
        "renderCorporateCheckpoints",
        "basisLimitationGroups",
        "renderFramingParagraph",
    ):
        assert "—" not in _function_source(javascript, name), name


RENDER_HARNESS = COMMON_HARNESS + r'''
function allNodes(root, out = []) {
  out.push(root);
  for (const child of root.children || []) if (child && typeof child === "object") allNodes(child, out);
  return out;
}
function textOf(n) { return n.textContent || ""; }
const result = {
  metadata: {review_stage: "roc_oc"},
  overall_read: "Overall paragraph.",
  alignment_readout: "RRA readout prose.",
  strategy_readout: "Strategy readout prose.",
  core_findings: [
    {question: "drivers_priorities", assessment: "Finding one."},
    {question: "actions_commitment", assessment: "Finding two."},
    {question: "program_implications", assessment: "Finding three."},
    {question: "if_then_calibration", assessment: "Finding four."},
  ],
  corporate_checkpoints: {
    ida21_fcv_policy_commitment: {note: "IDA note.", evidence_ids: []},
    fcv_envelope_alignment: {note: "Envelope note.", evidence_ids: []},
  },
  priority_areas: [
    {
      priority_area_id: "p1", heading: "Make screening visible", assessment: "Assess one.",
      why_it_matters: "Matters one.", recommended_action: "Do the first thing. Then the second thing. Then a third.",
      readout_summary: "Short summary one.", illustrative_wording: "Proposed text one.",
      destination: "cpf_text", evidence_ids: [],
    },
    {
      priority_area_id: "p2", heading: "Name an owner", assessment: "Assess two.",
      why_it_matters: "Matters two.", recommended_action: "Act two. Follow up two. Extra two.",
      readout_summary: "", illustrative_wording: "", destination: "cpf_text", evidence_ids: [],
    },
  ],
  section_segues: {priority_measures: "Lead-in for measures.", cmu_downstream: ""},
  cmu_downstream_notes: [
    {title: "Confirm annexes", category: "cmu_check", note: "Check the annexes."},
    {title: "Operational note", category: "downstream_operations", note: "Operations note."},
  ],
  proposed_context_framing: {category: "at_risk", rationale: "Prevention lens.", confidence: "medium", origin: "model"},
  limitations: ["Retrieved 3 sources without publication dates.", "Annexes not supplied.", "annexes  not supplied."],
  document_coverage: {primary_document: "guinea cpf.pdf", package_documents: [], context_documents: [], coverage_note: "Note."},
  evidence_by_id: {
    e1: {evidence_type: "current_context", source_url: "https://www.worldbank.org/x", source_title: "WB", source_publisher: "World Bank", verification: "partially_verified"},
  },
};
global.fetch = async () => ({ok: true, status: 200, json: async () => result});
require(process.argv[1]);
const hooks = window.__cpfFcvReviewerTestHooks;
'''


def test_rendered_tabs_follow_the_restructured_contract():
    harness = textwrap.dedent(
        RENDER_HARNESS
        + r'''
        (async () => {
          const summary = hooks.renderFiveMinuteReadout(result);
          const detailed = hooks.renderDetailedAnalysis(result);
          const s = textOf(summary);
          const d = textOf(detailed);
          const must = (cond, msg) => { if (!cond) throw Error(msg + "\n" + s + "\n---\n" + d); };

          must(s.includes("Short summary one."), "readout_summary missing");
          must(s.includes("Act two. Follow up two."), "fallback first two sentences missing");
          must(!s.includes("Extra two."), "fallback exceeded two sentences");
          must(s.includes("Confirm annexes") && !s.includes("Operational note"), "before-meeting list wrong");
          must(!s.includes("IDA note.") && !s.includes("Finding one.") && !s.includes("Prevention lens."), "five-minute tab leaked detailed content");
          must(!s.includes("RRA readout prose."), "five-minute tab shows panels");

          const order = [
            "Overall assessment", "Fit with the country's fragility context and the FCV Strategy",
            "How well does the draft CPF respond", "Assessment against the four review questions",
            "1. Does the CPF show", "IDA note.", "Priority measures to strengthen the draft CPF",
            "Lead-in for measures.", "1Make screening visible", "Before the meeting and for operations",
            "Before the meeting", "For operations", "Basis and limitations",
          ];
          let cursor = d.indexOf("Basis and limitations") >= 0 ? d.indexOf("Overall assessment", d.indexOf("Overall assessment") + 1) : 0;
          for (const marker of order.slice(1)) {
            const found = d.indexOf(marker, cursor);
            must(found >= 0, "missing or out of order: " + marker);
            cursor = found;
          }
          must(d.indexOf("Basis and limitations", d.indexOf("Operations note.")) > 0, "basis not last");
          must(!d.includes("Where to act") && !d.includes("Recommended action") && !d.includes("Corporate checkpoints" + "Policy commitment"), "retired labels present");
          must(!/\bAssessment\b(?!\s+against)/.test(d.split("Priority measures to strengthen")[1].split("Before the meeting and for operations")[0].replace("Assess one.", "")), "assessment sub-label present");
          must(d.includes("Illustrative wording") && d.includes("Proposed text one."), "wording missing");
          must(d.split("Illustrative wording").length === 2, "wording shown for blank");
          must(d.includes("Framing used for this review. As part of this AI review, the country was assessed as an at-risk setting. Prevention lens. This is a suggested designation to frame the AI analysis, not an official classification."), "framing paragraph wrong");
          must(!s.includes("not an official classification"), "framing in five-minute tab");
          // e1 is retained but not cited, so it is not listed (cited-only sources).
          must(d.includes("No external public sources are cited in this note."), "uncited source listed");
          must(d.includes("Retrieved 3 sources without publication dates."), "dating limitation dropped without an undated listed source");
          must((d.match(/Annexes not supplied\./gi) || []).length === 1, "limitations not de-duplicated");
          must(d.trim().endsWith("This note is not an official WBG classification and not a compliance, eligibility, adequacy or clearance decision."), "fixed closing line missing");
          must(allNodes(detailed).some((n) => n.className === "fr-pri-table"), "priority summary table missing");
          must(allNodes(summary).some((n) => n.className === "fr-sc-count"), "priority count tile missing");
          const hrefs = allNodes(detailed).filter((n) => n.tagName === "a").map((n) => n.href);
          must(["#sec-overall", "#sec-fit", "#sec-questions", "#sec-corporate", "#sec-priorities", "#sec-cmu", "#sec-basis"].every((h) => hrefs.includes(h)), "toc links wrong");
        })().catch((error) => { console.error(error); process.exit(1); });
        '''
    )
    completed = run_node(harness)
    assert completed.returncode == 0, completed.stderr

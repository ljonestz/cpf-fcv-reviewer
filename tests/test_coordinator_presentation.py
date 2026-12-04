"""The three reader views preserve concise findings, priority order and editing."""
import json
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from test_frontend_download import COMMON_HARNESS, run_node

LABELS = (
    "Drivers and priorities", "Priority reforms and government commitment",
    "Program implications", "Adapting to changing conditions",
)


def test_correction_submits_directly_without_email_state(completed_coordinator_review):
    result, _ = completed_coordinator_review[0].extensions["session_store"].get(
        completed_coordinator_review[2]
    ).payload["result"], None
    harness = COMMON_HARNESS + "\nconst complete = " + json.dumps(result) + ";\n" + r'''
    (async () => {
      global.EventSource = class { addEventListener() {} close() {} };
      const writes = [];
      global.fetch = async (url, options) => {
        if (options?.method) writes.push([url, options]);
        return {
          ok: true, status: 200,
          json: async () => url.endsWith("/result") ? complete : {
            messages: [], assessment_id: "child", event_url: "events", result_url: "result",
          },
        };
      };
      require(process.argv[1]);
      const hooks = window.__cpfFcvReviewerTestHooks;
      hooks.setAssessmentId("parent");
      await hooks.restoreSavedReview();
      await hooks.loadAssistantHistory();
      await hooks.updateAssessment("Qualify the finding");
      if (writes.length !== 1 || !writes[0][0].endsWith("/corrections")) {
        throw Error("Expected direct /corrections submission without /email preflight");
      }
    })().catch(error => { console.error(error); process.exit(1); });
    '''
    completed = run_node(harness)
    assert completed.returncode == 0, completed.stderr


def test_full_export_has_four_concise_findings(completed_coordinator_review):
    _, client, assessment_id = completed_coordinator_review
    response = client.get(f"/api/reviews/{assessment_id}/export.docx")
    paragraphs = [p.text for p in Document(BytesIO(response.data)).paragraphs]
    paragraphs = paragraphs[:paragraphs.index("Annex A. Basis and limitations")]
    from cpf_fcv_reviewer.review_profiles import CORE_QUESTION_EXPLANATIONS
    for index, explanation in enumerate(CORE_QUESTION_EXPLANATIONS.values(), start=1):
        heading = f"{index}. {explanation}"
        assert paragraphs.count(heading) == 1
    assert "RRA driver-to-response assessment" not in paragraphs
    assert not any(value.startswith("Where to act") for value in paragraphs)


def test_intake_and_two_tab_controls_are_optional_and_accessible():
    html = Path("src/cpf_fcv_reviewer/templates/index.html").read_text(encoding="utf-8")
    for element in [
        'id="review-questions"', 'id="framing-override"',
        'id="result-tab-summary"', 'id="result-tab-detailed"',
        'id="assistant-input"',
    ]:
        assert element in html
    for retired in (
        'id="previous-comments"', 'id="result-tab-email"',
        'id="email-panel"', 'id="peer-email-editor"', 'id="copy-peer-email"',
    ):
        assert retired not in html
    assert 'aria-controls="detailed-panel"' in html
    assert 'aria-labelledby="result-tab-detailed"' in html
    assert 'value="" disabled selected>Select review stage' in html
    for line in html.splitlines():
        if 'id="review-questions"' in line:
            assert "required" not in line


@pytest.mark.parametrize("view", [""])
def test_default_notes_omit_draft_review_comments_and_notes_with_overlay_keep_them(
    completed_coordinator_review, view,
):
    app, client, assessment_id = completed_coordinator_review
    default_response = client.get(f"/api/reviews/{assessment_id}/export.docx{view}")
    assert default_response.status_code == 200
    default_paragraphs = [p.text for p in Document(BytesIO(default_response.data)).paragraphs]
    assert "Draft review comments" not in default_paragraphs

    result = client.get(f"/api/reviews/{assessment_id}/result").json
    original = app.extensions["session_store"].get(assessment_id).payload["result"]
    wording = "Dear colleagues,\n\nCoordinator wording for this review."
    assert client.put(f"/api/reviews/{assessment_id}/email", json={
        "text": wording, "base_run_id": result["metadata"]["run_id"],
    }).status_code == 200
    response = client.get(f"/api/reviews/{assessment_id}/export.docx{view}")
    assert response.status_code == 200
    paragraphs = [p.text for p in Document(BytesIO(response.data)).paragraphs]
    comments = paragraphs.index("Draft review comments")
    annex = paragraphs.index("Annex A. Basis and limitations")
    assert comments < paragraphs.index("Coordinator wording for this review.") < annex
    assert not any(p.startswith(("Sources:", "Target:")) for p in paragraphs[:comments])
    assert any(p.startswith("Documents reviewed.") for p in paragraphs[annex:])
    assert "External sources." in paragraphs[annex:]
    assert app.extensions["session_store"].get(assessment_id).payload["result"] == original


def test_browser_matches_priority_narrative_and_consolidates_traceability(
    completed_coordinator_review,
):
    _, client, assessment_id = completed_coordinator_review
    payload = client.get(f"/api/reviews/{assessment_id}/result").json
    harness = COMMON_HARNESS + "\nconst complete = " + json.dumps(payload) + ";\n"
    harness += r'''
    (async () => {
      global.fetch = async url => ({ok: true, status: 200,
        json: async () => url.endsWith("/result") ? complete : {messages: []}});
      require(process.argv[1]);
      const hooks = window.__cpfFcvReviewerTestHooks;
      hooks.setAssessmentId("saved");
      await hooks.restoreSavedReview();
      const walk = v => [v, ...(v.children || []).flatMap(walk)];
      const items = walk(nodes["#summary-panel"])
        .filter(v => v.className === "fr-measure-list")
        .flatMap(v => v.children || []);
      if (items.length !== complete.priority_areas.length) throw Error("Lost priorities");
      if (!items[0].textContent.includes(complete.priority_areas[0].heading))
        throw Error("Missing measure heading");
      const detailed = nodes["#detailed-panel"].textContent;
      if (detailed.includes("Traceability")) throw Error("Inline evidence remains");
      if (!detailed.includes("Basis and limitations")) throw Error("Basis missing");
      if (nodes["#summary-panel"].textContent.includes("Basis and limitations"))
        throw Error("Basis leaked into five-minute readout");
    })().catch(error => {console.error(error); process.exit(1)});
    '''
    completed = run_node(harness)
    assert completed.returncode == 0, completed.stderr
    html = Path("src/cpf_fcv_reviewer/templates/index.html").read_text(encoding="utf8")
    assert 'id="evidence-annex"' not in html
    assert 'id="email-status"' not in html


@pytest.mark.parametrize("view", [""])
@pytest.mark.parametrize("state", ["fallback", "stale"])
def test_note_comments_keep_fallback_or_stale_notice(completed_coordinator_review, view, state):
    app, client, assessment_id = completed_coordinator_review
    store = app.extensions["session_store"]
    if state == "fallback":
        store.update(assessment_id, peer_email=None, email_error="email_draft_unavailable")
        expected = "assembled from the validated recommendations"
    else:
        store.update(assessment_id, email_overlay={
            "text": "Earlier coordinator wording.", "base_run_id": "earlier-run",
        })
        expected = "These wording edits were made for an earlier assessment"
    response = client.get(f"/api/reviews/{assessment_id}/export.docx{view}")
    assert response.status_code == 200
    paragraphs = [p.text for p in Document(BytesIO(response.data)).paragraphs]
    start = paragraphs.index("Draft review comments")
    end = paragraphs.index("Annex A. Basis and limitations")
    assert expected in "\n".join(paragraphs[start:end])

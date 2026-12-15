"""Exercise real mount-aware HTML/API responses and browser requests."""
from __future__ import annotations

import json
import re
from io import BytesIO
from pathlib import Path

import pytest
from test_frontend_download import COMMON_HARNESS, run_node

from cpf_fcv_reviewer.app import create_app


@pytest.mark.parametrize("prefix", ["", "/cpf-fcv-reviewer", "/content/cpf-preview"])
def test_html_and_submission_links_stay_inside_mount(prefix):
    app = create_app(
        {"TESTING": True, "START_BACKGROUND_RUNS": False},
        services={},
        use_environment=False,
    )
    client = app.test_client()
    environ = {"SCRIPT_NAME": prefix}
    html = client.get("/", environ_overrides=environ).get_data(as_text=True)
    assert f'href="{prefix}/static/favicon.svg"' in html
    assert f'href="{prefix}/static/styles.css"' in html
    assert f'src="{prefix}/static/app.js"' in html
    assert f'data-app-root="{prefix}"' in html

    response = client.post(
        "/api/reviews",
        environ_overrides=environ,
        data={
            "country": "Benin",
            "review_stage": "concept_review",
            "cpf": (BytesIO(b"Readable synthetic CPF text " * 20), "cpf.txt"),
        },
    )
    assert response.status_code == 201
    payload = response.get_json()
    base = f"{prefix}/api/reviews/{payload['assessment_id']}"
    assert payload["event_url"] == f"{base}/events"
    assert payload["result_url"] == f"{base}/result"

    session_store = app.extensions["session_store"]
    session_store.update(
        payload["assessment_id"],
        status="failed",
        failure_code="research_provider_failed",
    )
    retry = client.post(
        f"/api/reviews/{payload['assessment_id']}/retry-research",
        environ_overrides=environ,
    )
    assert retry.status_code == 202
    retry_payload = retry.get_json()
    assert retry_payload["event_url"] == f"{base}/events"
    assert retry_payload["result_url"] == f"{base}/result"

    session_store.update(
        payload["assessment_id"],
        status="complete",
        error=None,
        result={"metadata": {"run_id": "run-1"}},
    )
    correction = client.post(
        f"/api/reviews/{payload['assessment_id']}/corrections",
        environ_overrides=environ,
        json={"text": "Clarify the institutional context."},
    )
    assert correction.status_code == 201
    child_payload = correction.get_json()
    child_base = f"{prefix}/api/reviews/{child_payload['assessment_id']}"
    assert child_payload["event_url"] == f"{child_base}/events"
    assert child_payload["result_url"] == f"{child_base}/result"


def test_app_js_has_no_unprefixed_api_fetches():
    javascript = Path("src/cpf_fcv_reviewer/static/app.js").read_text(encoding="utf-8")
    assert re.search(r'fetch\(\s*["\']/api/', javascript) is None
    assert re.search(r'fetch\(\s*`/api/', javascript) is None
    assert "sessionStorage" in javascript
    assert '"cpf_fcv_assessment_id"' not in javascript
    assert '"cpf_fcv_country"' not in javascript


@pytest.mark.parametrize("prefix", ["", "/cpf-fcv-reviewer"])
def test_browser_restore_and_download_use_mount_and_isolated_storage(prefix):
    script = (
        COMMON_HARNESS
        + "\nconst mount = "
        + json.dumps(prefix)
        + ";\n"
        + r"""
    (async () => {
      document.body.dataset.appRoot = mount;
      const storageReads = [];
      global.sessionStorage.getItem = (key) => {storageReads.push(key); return "";};
      const requests = [];
      global.fetch = async (url) => {
        requests.push(url);
        return {ok: false, status: 503};
      };
      require(process.argv[1]);
      const hooks = window.__cpfFcvReviewerTestHooks;
      hooks.setAssessmentId("synthetic-review");
      await hooks.restoreSavedReview();
      await nodes["#export-docx"].trigger("click");
      for (const suffix of ["result", "export.docx"]) {
        if (!requests.includes(`${mount}/api/reviews/synthetic-review/${suffix}`)) {
          throw Error(`Request escaped mount: ${JSON.stringify(requests)}`);
        }
      }
      for (const key of ["cpf_fcv_assessment_id", "cpf_fcv_country"]) {
        if (!storageReads.includes(key + mount)) throw Error("Storage crosses app mounts");
      }
    })().catch(error => { console.error(error); process.exit(1); });
    """
    )
    completed = run_node(script)
    assert completed.returncode == 0, completed.stderr

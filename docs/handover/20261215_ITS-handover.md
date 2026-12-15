# CPF Screener ITS Handover

Changes since the October handover, the move from Render to Posit Connect, December alignment updates now merged to `main`, and what ITS needs to integrate. 15 December 2026.

## 1 Status

The CPF Screener (formerly the CPF FCV Reviewer) runs as an internal supervised pilot on the World Bank's Posit Connect service. It uses the mAI Factory DEV gateway for model calls. All six review stages have been run end to end on real public CPF packages, and the full provider-free suite (`2,014` tests on Linux CI, including Gunicorn concurrency) passes on `main`.

The last version handed to ITS before December was application commit `9a049c0`, described in `docs/handover/20261014_ITS-handover.md` (draft PR #55). This brief builds directly on `docs/handover/20261207_ITS-handover.md` and updates the target branch: **`feat/posit-pilot-readiness` is now merged into [`main`](https://github.com/ljonestz/cpf-fcv-reviewer) at commit `89e9264` ([PR #56](https://github.com/ljonestz/cpf-fcv-reviewer/pull/56), branch head `3a5446e`).** ITS should pull from **`main`** as its new baseline rather than treating this as a small patch over October.

The tool remains advisory. It does not make policy, compliance, eligibility, endorsement or clearance determinations. It is CPF/CEN only and stays separate from the FCV Project Screener.

## 2 Why the pilot moved from Render to Posit Connect

The October candidate ran on Render, a public cloud host, and called the Anthropic API directly. From December the pilot moved to internal Posit Connect. There were four reasons:

- **Cost:** Posit Connect and the mAI gateway are existing Bank services. The move removes the Render hosting subscription and the direct Claude API charges that every test run incurred.
- **Testing with internal documents:** Render and the public API limited testing to public or synthetic documents. Behind Bank sign-in, colleagues can test with real internal packages up to Confidential (never Strictly Confidential), which is how the tool will be used.
- **A shorter path to the ITS version:** the pilot now uses the same Bank identity, the same mAI model gateway and the same kind of internal hosting that ITS will use. The October handover's main open item ("approved model and research route") is now built and tested, so ITS inherits a working adapter rather than a gap.
- **Flexible testing:** the owner can deploy fixes and run tests on internal infrastructure without paying for each run, which made the December test cycles possible.

Render is now legacy and used only on request. The direct Anthropic provider remains in the code (`MODEL_PROVIDER=anthropic`) for local development and the public prototype.

## 3 Major changes since the October version

### 3.1 Product and output design

- **Name and look:** the product is now the **CPF Screener**, branded as a product of the FCV Group's Research, Evidence and Diagnostics (RED) team. The website and Word report follow the FCV Project Screener's visual style (navy banner, numbered cyan headings, one amber caution panel).
- **Executive summary and Detailed note alignment (14 December, `b6aae3f`, `45f699c`):** aligns the Executive summary and Detailed note layout (`static/app.js`, `static/styles.css`, `templates/index.html`, `export_docx.py`) with the FCV Project Screener, propagates DOCX headings cleanly (`extraction.py`, `export_docx.py`), and guards stage and `"Where"` labels in the browser readout.
- **One Word report:** the summary and detailed Word downloads are replaced by one **Download Word report** (the detailed note). The five-minute readout is now a website view only; `?view=summary` returns 400.
- **Draft review comments removed from the product:** the October "Draft review comments" tab, editor and Word section are gone from the interface. The code survives behind `ENABLE_PEER_EMAIL_DRAFT` (off by default) and should be treated as legacy.
- **Evidence annex replaced:** the grouped evidence-traceability annex is replaced by **Annex A. Basis and limitations**. It has six parts (purpose and boundary, framing used, documents reviewed, documents not available, time limits, external sources), shows only cited sources, and removes duplicate or restated boundary lines. Evidence IDs remain in the structured data and are validated as before.
- **Report structure:** overall assessment; two fit questions (fit with the RRA and current dynamics, fit with the FCV Strategy); the four review questions; corporate checkpoints; up to four priority measures; "For operations" notes; a stage-aware close; the earlier-comments follow-through, when supplied; Annex A.

### 3.2 Analytical framework and prompts

| Prompt | October | 7 December | `main` (`89e9264`) |
|---|---|---|---|
| `prompts/review.md` | 4.1.2 | 4.5.1 | **4.6.1** |
| `prompts/repair.md` | 3.1.0 | 3.4.0 | 3.4.0 |
| `prompts/follow_on.md` | 1.4.0 | 1.4.1 | 1.4.1 |
| `prompts/peer_email.md` | 1.1.2 | 1.1.2 (dormant) | 1.1.2 (dormant) |

- **Four questions kept and sharpened:** "Critical actions and commitment" is now "Priority reforms and government commitment". The review follows a causal chain: country challenges, then portfolio implications, then required adjustments. It adds fragility trajectory, cost of inaction, trajectory-shifting actions and distributional effects where they are material. An at-risk lens is applied for prevention settings.
- **Priorities:** three to four (was three to five). Under `prompts/review.md` `4.6.1`, each priority has a two-sentence (`30-55` word) `readout_summary` for the Executive summary, an optional illustrative wording in the CPF's own voice with placeholders, and an emphasis of "raise" or "consider". At most two can be "raise". The application, not the model, adds the stage label, for example "Raise at the ROC/OC".
- **New structured fields:** `readout_overview`, `before_review`, `review_close`, `section_segues`, `corporate_checkpoints` (IDA21 FCV Policy Commitment and FCV Envelope alignment, with no ratings), `cmu_downstream_notes` and per-priority `readout_summary`, `illustrative_wording` and `emphasis`. Older saved sessions still validate.
- **Report voice:** "the draft CPF" (or CEN), third person, conditional consequences, no reviewer "we" or "you", no endorsement words, no tool vocabulary, a banned-phrase list and varied openers (tightened further in `4.6.1` flow polish). Caveats appear once, in Annex A.
- **Follow-on assistant:** refers to "Priority N" and never shows raw evidence IDs.

### 3.3 Review stages

All six stages are kept: early drafting, concept review, decision review, ROC/OC, finalization and response to comments. The application adds stage-specific labels for the close and the priority emphasis. A CEN file name switches headings and prose from "CPF" to "CEN". Earlier review comments are recognised from the wider-context upload by file name or heading (including the WBG "CN Review_DN" shorthand). They are withheld from the main review and checked separately afterwards, as in October.

### 3.4 Website experience

- **Intake and plain-language upload descriptions (`bd850a2`):** three upload areas (one primary draft; up to 10 package documents; up to 10 wider-context documents, including the RRA and earlier comments; 80 MB in total), now using plain-language descriptions with document type examples grouped under an **Examples** toggle. Package documents too large to send in full are summarised first, with their cited pages kept word for word, and the note says so. Additional guidance and CMU questions sit in a collapsible drawer. The internal build says documents up to Confidential may be uploaded, and that only English drafts are supported in this version.
- **Holding page:** two reviews run at once; others wait, and the page shows the queue position.
- **Failures:** a **Retry review** button allows one retry without re-uploading, including after a failed quality check. Messages are written in plain language.
- **Results:** "Five-minute readout" and "Detailed analysis" tabs, Copy buttons on priority actions and wording, **Save session (.json)** and **Load session**, and the "What would you like to do next?" assistant.
- **Lost-review recovery:** the page keeps a copy of the finished review and assistant history. If the server no longer has the review, the page re-imports the copy and carries on with the download, assistant answer or refresh.
- **Hosting under a sub-path:** URLs are built relative to the app root so the app works behind the Posit proxy.

### 3.5 Platform and pipeline

- **Hosting:** `connect_app.py` is the WSGI entry point. `requirements-posit.txt` adds `posit-sdk` for the OAuth token. Python 3.12 is now supported. `scripts/20261201_stage_posit_bundle.py` builds an allowlisted bundle, verifies the registry hash, rejects secrets and documents, and checks `/health` before deployment.
- **Model gateway (`mai_posit.py`, new):** calls the mAI gateway's Bedrock Converse API with a Posit OAuth bearer token. It has separate review and helper models; the pilot uses Claude Opus 5.5 for review and Claude Sonnet as helper and fallback. If the review model returns 403 or 429, the call retries once on the helper model. If both are at capacity, the review fails closed with `model_capacity`. Fallback use is disclosed in Annex A. Long review and repair calls stream to avoid gateway timeouts. Transient errors get two retries, and a stream cut mid-frame gets one.
- **Research:** discovery uses the mAI web-search route, with Gemini search as a fallback. Pages are fetched directly from public HTTPS sites only, with no tokens sent. Up to 8 sources are retained (was 3). The changes also add country demonyms and French aliases with neighbour-country guards, wider date extraction with a recorded date basis (including `title_month`), one low-yield retry and persisted research diagnostics. `RESEARCH_PROVIDER=institutional` disables broad web search where egress is restricted.
- **Queue and storage:** two concurrent reviews, a queue position, a running heartbeat, and stale reclaim when the worker starts. The store is chosen by a protocol check rather than a class check, so ITS can inject its own. The Posit pilot runs with per-pod volatile storage because shared SQLite failed across multiple pods. Reviews can be lost when a pod idles out; the browser copy and session file mitigate this.
- **Endpoints:** new `POST /api/reviews/<id>/retry-review` (one retry; 409 `retry_limit`) and `POST /api/reviews/import-session` (fully re-validated). `/health` reports release, storage, queue, worker and providers. New client-visible codes are `model_capacity`, `review_schema_invalid` (retryable), `retry_limit` and `context_document_count_exceeded`.
- **Security:** `nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store` on the API. No raw exception text in logs. URL scheme guards, and XML-safe text in Word export.

### 3.6 New environment variables

| Name | Purpose |
|---|---|
| `MODEL_PROVIDER` | `anthropic` (default) or `mai_posit` |
| `RESEARCH_PROVIDER` | `anthropic`, `mai_google` or `institutional` |
| `MAI_BASE_URL` | mAI gateway base URL (internal value; HTTPS required) |
| `MAI_OAUTH_INTEGRATION_GUID` | OAuth audience for the Posit token (internal value) |
| `MAI_REVIEW_MODEL_ID`, `MAI_MODEL_ID` | Review model, and helper and fallback model |
| `MAI_GEMINI_MODEL_ID` | Search fallback model |
| `MAI_TEAM_NAME`, `MAI_SOURCE_TYPE` | Gateway headers (internal values) |
| `POSIT_ENABLE_PROBE` | Enables a bounded gateway probe (off) |
| `ENABLE_PEER_EMAIL_DRAFT` | Legacy draft comments (off) |
| `CPF_SQLITE_JOURNAL_MODE` | SQLite journal mode (WAL) |

The existing registry variables (`REGISTRY_BUNDLE_PATH`, `REGISTRY_BUNDLE_SHA256`) remain mandatory, and the app fails closed without them. Internal values are held in the private deployment record, not in the repository.

## 4 Verification

- **Tests:** `2,014` provider-free tests passed on Linux CI (`PR #56`, including Gunicorn concurrency) after aligning `tests/test_report_restructure.py` with `prompts/review.md` `4.6.1`.
- **Live runs:** 18 supervised paid runs on Posit across Benin, Ethiopia, Guinea, Niger, Somalia and Yemen covered all six stages, including a response-to-comments run with a real concept-review decision note. The latest two (Benin and Somalia) completed with Word export, assistant answers and refresh restoration.
- **Free checks:** a live check confirmed lost-review recovery and Word export on the pilot release.
- **Records:** details are in `docs/validation/2026-12-0*.md` and `docs/PROJECT_STATUS.md`.

Passing these checks shows the pipeline works. It does not establish factual or analytical acceptance across countries; expert review of outputs remains required.

## 5 What ITS needs to do

1. **Durable session store (required for multiple users):** implement the `SessionStore` protocol (`create`, `get`, `update`, `remove_keys`, `emit`, `read_events`, `reset_failed_research`, `delete`). For a multi-instance worker, also implement `storage_mode = "persistent"`, `claim_next`, `requeue_stale` and `queue_position`. Managed PostgreSQL with `FOR UPDATE SKIP LOCKED` is the intended design. Stale reclaim currently runs only at worker start, so add a periodic reclaim. Inject the store through `services["session_store"]`.
2. **Production model access:** a production mAI quota for the review model. The DEV quota forced fallback on recent runs. `MaiPositModelGateway` can be reused with an ITS token provider in place of the Posit OAuth helper, or replaced by any gateway exposing `generate`, `stream` and `fallback_count`.
3. **Egress:** outbound HTTPS to public news and institutional sites for research, or `RESEARCH_PROVIDER=institutional` if that is not allowed.
4. **Security sign-off:** InfoSec approval for Confidential documents, SSO-based ownership of reviews, CSRF protection and egress controls.
5. **Operations:** monitoring and alerts on `review_failed`, `model_capacity` and 5xx rates, with no document text in logs, plus a light feedback route.
6. **Hosting settings:** if ITS stays on Posit, a Posit admin needs to allow at least one always-running process. The current server limit prevents it.

## 6 Known limitations

- French-language input has not been tested on a real package; the intake says English only.
- Syndicated wire stories can appear under the republishing site's name.
- The corporate checkpoints section is often generic.
- Document digesting continues after a model-capacity error. Confirm this is acceptable under the fail-closed rule.
- `RELIEFWEB_APP_NAME` is unset; it needs an approved app name.
- Volatile pilot storage is a pilot exception, not evidence of operational readiness.

### Source records

- [December 7 ITS handover](20261207_ITS-handover.md)
- [October ITS handover](20261014_ITS-handover.md)
- [Production readiness plan](../superpowers/plans/2026-12-06-cpf-production-readiness.md)
- [Latest validation](../validation/2026-12-07-independent-review-and-hardening.md)
- [Project status](../PROJECT_STATUS.md)

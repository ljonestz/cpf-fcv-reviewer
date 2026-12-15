# CPF Screener production readiness and ITS handoff plan (2026-12-06)

- **Purpose:** Define the verified reference baseline hosted on Posit Connect for testing and demonstration, and list the concrete platform, security, and content items required for ITS to build and operate the production CPF Screener.
- **Reference baseline:** Commit `469d95c` on sanitized branch `feat/posit-pilot-readiness` (all six review stages verified live in browser; 16 cumulative paid pilot runs; 0 `HTTP 500` errors on the hardened Posit deployment).
- **Target audience for production:** Any WBG staff member via SSO (CPF teams and FCV reviewers), advisory use only, expected low volume (under ~50 reviews/month, 3 to 5 concurrent reviews at peak).

## 1. Verified reference baseline (complete on `469d95c`)

The Posit Connect instance serves as the live reference and testing site for ITS handoff. All core product, UX, source-quality, security-hygiene, and resilience items are implemented and verified:

| Area | Implemented and verified on `469d95c` |
|---|---|
| **All 6 review stages** | End-to-end live browser + Word export verified across `early_drafting`, `concept_review`, `decision_review`, `roc_oc`, `finalization`, and `response_to_comments`. |
| **Output & editorial quality** | Five-minute readout (`readout_overview`), 3-4 action-led priorities (at most 2 `Raise`), stage-aware closes (`before_review` and `review_close`), 6/6 unique answer openers, banned-phrase enforcement, Basis deduplication, and Word export matching the FCV Project Screener style (with Annex A orphan guard and XML control-char stripping). |
| **Source quality & research** | Landing/listing/search URL filter, generic CDN host filter, host-to-publisher cleanup, generalized URL date extraction (`YYYY/MM/DD`, `YYYYMMDD-`, `YYYY-MM-DD`), EN/FR title-date fallback (with future-year guard), Benin and francophone country aliases/demonyms, `_Observations` JSON salvage + retry, persisted `research_diagnostics` and `digest_exclusions`, and graceful `research_document_led` fallback. |
| **Failure & stream resilience** | One automatic server-side retry on premature `converse-stream` end (`stop_reason=None`), SSE `[DONE]`/blank-line guard, `"X-Accel-Buffering": "no"`, guarded SSE JSON parsing, and one-click `"Retry review"` button (`POST /api/reviews/<id>/retry-review`) without re-uploading files. |
| **Security & privacy hygiene** | Sanitized exception logging (no raw model/document text in logs), HTTP security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store` on `/api/*`), `http(s)`-only `source_url` validation in `contracts.py` and `app.js`, and synchronous `400` validation of `cpf.filename` and `review_stage`. |
| **Storage & ITS store protocol** | `app.py` wires `PersistentAssessmentWorker` for any `SessionStore` with `storage_mode == "persistent"` and `claim_next()`, `stale_after_seconds=1200`, SQLite `busy_timeout=30000` + configurable `CPF_SQLITE_JOURNAL_MODE`, and bounded `InProcessAssessmentQueue(max_workers=2)` for volatile Posit mode (`0` HTTP 500s). |
| **Intake clarity & layout** | `"Internal Pilot"` badge, `"up to Confidential"` intake wording, explicit English-only scope note (`#language-scope-note`), wrapped `.result-header` layout, and Follow-on Assistant streaming + session import/export. |

## 2. Phase 1: ITS production infrastructure (required before open WBG launch)

These items belong to the ITS-managed production build and hosting environment. None require changing the core review pipeline.

| Item | Requirement | Acceptance criterion | Owner |
|---|---|---|---|
| **1.1 Managed database (`SessionStore`)** | Replace per-pod volatile storage (or local SQLite) with a managed PostgreSQL (or Azure SQL) backend implementing the persistent `SessionStore` interface (`storage_mode = "persistent"`, `claim_next()`, `requeue_stale()`). Use `SELECT ... FOR UPDATE SKIP LOCKED`, a worker lease/heartbeat updated during `run_assessment`, an indexed `parent_assessment_id` column, and separate upload-blob reads so `/result` and `/export.docx` do not deserialize raw uploaded bytes. | Multi-pod deployment sustains 5 concurrent reviews with zero lock errors, survives redeploys, and retains reviews for 24h across page refreshes. | ITS |
| **1.2 Production mAI client & Opus quota** | Provision a dedicated production mAI client ID with sufficient Claude Opus quota so Opus runs as the primary review model rather than falling back to Sonnet on 403. | 8 consecutive production test runs complete with `fallback_disclosed: false` (Opus primary), while Sonnet fallback and `model_capacity` fail-closed remain wired for resilience. | ITS / mAI team |
| **1.3 Information security, SSO ownership & SSRF controls** | (a) Obtain written confirmation that the production hosting + mAI production endpoint is approved for WBG documents classified up to **Confidential**; (b) enforce Entra ID / SSO `owner_id` authorization on session routes (preventing cross-user access by `assessment_id`), CSRF/Origin validation on mutating routes, and admin role gating on `/api/admin/probe-mai` (disabled in production); (c) enforce egress-proxy / DNS-resolved IP SSRF controls blocking RFC1918/loopback/link-local (`169.254.169.254`) targets for public research fetches. | Written Confidential sign-off on file; cross-user session access returns 403/404; internal VNet/metadata IPs blocked at egress proxy. (If Confidential sign-off is pending at launch, temporarily restrict intake copy to `"Official Use Only"`.) | ITS / InfoSec |
| **1.4 In-app feedback & support channel** | Add a lightweight thumbs-up/thumbs-down + optional comment control on each completed review (logged without document text) and display a published support contact. | Feedback events persist to an internal log/table with review stage and country metadata only; support contact visible in footer or header. | ITS |
| **1.5 Monitoring & alerting** | Capture structured logs (`run_failed`, `mai_posit_incomplete`, `model_capacity`, `research_diagnostics.reason`) and expose basic health/error-rate alerts. | Dashboard or alert triggers on elevated `5xx`, `model_capacity`, or `review_failed` rates; zero document text or prompts written to logs. | ITS |

## 3. Phase 2: Owner and content sign-off (can run in parallel)

| Item | Requirement | Acceptance criterion | Owner |
|---|---|---|---|
| **2.1 Expert FCV content review** | Two FCV specialists blind-review at least 3 generated notes (covering early and late stages) against a short rubric: factual accuracy, citation quality, usability of recommendations, stage fit, and currency of context. | Written sign-off from both reviewers; any systematic prompt or rubric adjustments folded into the codebase before open launch. | Project owner + 2 FCV reviewers |
| **2.2 `RELIEFWEB_APP_NAME`** | Supply the approved ReliefWeb application name environment variable so ReliefWeb API lookups run directly alongside Google search. | Env var set on Posit and ITS; ReliefWeb queries return HTTP 200 without 403/401 rejections. | Project owner / ITS |
| **2.3 Provisional stage horizons** | Confirm or adjust the provisional stage-horizon wording for `early_drafting`, `finalization`, and `response_to_comments` (`review_profiles.py`). | Owner sign-off recorded in `docs/PROJECT_STATUS.md`. | Project owner |
| **2.4 Research targeting design check (optional)** | Decide whether live research (`MaiGoogleResearchGateway.search()`) should remain country-and-date-only (maximizing confidentiality and blind-spot detection) or optionally incorporate non-sensitive sector/region tags extracted from the draft CPF. | Written decision before ITS modifies `research_controller.py` / `mai_posit.py`. | Project owner |
| **2.5 French-language CPF support (v1.1)** | Supply a representative French-language CPF package, test extraction, country/source matching, and output quality, then remove the English-only intake notice. | End-to-end live run on a French CPF package passes automated checks and specialist review. | Project owner |

## 4. Phase 3: Pre-launch release gate (on ITS production staging)

Before opening the production URL to general WBG staff:

1. **Automated & live reliability gate:** 8 consecutive end-to-end runs on the ITS production environment covering at least 5 countries and all 6 review stages, with zero platform-caused failures (`0` HTTP 500s, `0` dropped jobs).
2. **Validation parity:** Every automated check (word count, 0 shared sentences, 6/6 unique openers, 0 bare `Partly.`, 0 banned phrases, exact stage labels, Basis boundary filter, Word export visual check) matches the written validation record.
3. **Browser evidence:** Real rendered browser screenshots (not DOM-only approximations) plus Word PDF/PNG visual inspection for the release-gate batch.
4. **Hard gates signed off:** Production mAI Opus quota active (1.2), Confidential classification sign-off on file (1.3), and 2-specialist FCV content review complete (2.1).

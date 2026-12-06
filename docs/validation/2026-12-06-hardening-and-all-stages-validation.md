# 2026-12-06 Pilot hardening and all-stage live browser validation

- **Build:** `24ad0e3` deployed on internal Posit Connect with per-pod volatile storage (`PERSISTENCE_PATH` unset), confirmed across 5 consecutive `/health` checks (`status: ok`, `provider: mai_posit`, `research_provider: mai_google`, `storage: volatile`, `queue: in_process`).
- **Scope:** verify the pilot-hardening batch (volatile Posit storage, stale-reclaim guard, configurable SQLite journal mode, stream-retry + one-click Retry review button, landing-page filter, host-to-publisher cleanup, title-date extraction, Benin/francophone country aliases and demonyms, persisted digest exclusion reasons, Word Annex A orphan guard, and English-only intake scope note) and complete live end-to-end browser coverage across all six review stages (`early_drafting`, `concept_review`, `decision_review`, `roc_oc`, `finalization`, `response_to_comments`).
- **Cumulative paid runs:** 14 total (10 prior + 4 concurrent live runs in this batch).
- **Screenshot note:** all interactive checks ran live in authenticated Microsoft Edge over CDP (`127.0.0.1:9222`). Because the headed Edge window was off-screen (`document.visibilityState === "hidden"`), browser PNGs were rendered by serializing each live DOM state (with live form values and stylesheets) through headless Microsoft Edge via Playwright. Word previews were rendered to PDF via Word COM and to PNG via PyMuPDF.

## 1. Pre-deploy verification

- Targeted regression suite across 20 test modules passed (`805 passed`, including `22 passed` in `tests/test_pilot_hardening_20261206.py`).
- `git diff --check` clean.

## 2. Free live browser check on `24ad0e3` (no model calls)

- **Intake:** `.top-bar-badge` (`"Internal Pilot"`), Confidential upload wording (`"up to Confidential"`), new `#language-scope-note` (`"English drafts only in this version; French-language packages are not yet supported."`), `#retry-review` control in DOM, and all six `#review-stage` options verified.
- **Session import, reload, Word, reset:** Imported the saved Somalia session, verified `#result-title` and `#save-session-reminder` layout, confirmed reload restoration, verified authenticated `GET /export.docx` returned HTTP 200 (`54,726` bytes, `PK` header), and confirmed `#reset-review` returned cleanly to intake.
- **HTTP 500 count:** 0 across all requests.

## 3. Concurrent live paid browser runs (`24ad0e3`, runs 11-14)

Two batches of two concurrent live browser tabs ran back to back with zero `HTTP 500` responses and zero dropped runs.

| Run | Batch | Case (stage) | Inputs | Outcome | Duration | Sources kept | Country mismatch | Undated | Route |
|---|---|---|---|---|---|---|---|---|---|
| 11 | 1 | Niger (`early_drafting`) | `Niger CPF FY26-31 (five-pager).docx`; `Niger RRA - June 2022.pdf` | complete, Word + session saved | 5m 50s | 0 | 3 | 0 | `research_document_led` (`malformed_response`) |
| 12 | 1 | Benin (`early_drafting`) | `Benin CPF FY26-32 (five-pager).docx`; `Benin CPF CN Review_DN_April4 2025_Final.docx` | complete, Word + session saved | 5m 48s | 7 | 4 | 3 | `research_primary` |
| 13 | 2 | Guinea (`finalization`) | `guineacpf.pdf`; `guinea rrA 2.pdf` | complete, Word + session saved | 5m 41s | 7 | 4 | 6 | `research_reduced` |
| 14 | 2 | Ethiopia (`response_to_comments`) | `Ethiopia CPF.pdf`; `Ethiopia RRA - May 2022.pdf` | complete, Word + session saved | 5m 33s | 7 | 3 | 6 | `research_reduced` |

### Automated output, prose, and Word checks

| Case | `readout_words` | Shared sentences | Priorities (Raise / Consider) | Unique openers | Bare `Partly.` / Banned | Stage labels | Basis leak / Closing | Word pages (Annex page / last-page lines) |
|---|---|---|---|---|---|---|---|---|
| `niger_early_drafting` | 107 (2 paras) | 0 | 4 (2 / 2) | 6/6 | 0 / 0 | Pass | No / Pass | 8 (p. 7 / 7 lines) |
| `benin_early_drafting` | 132 (2 paras) | 0 | 4 (2 / 2) | 6/6 | 0 / 0 | Pass | No / Pass | 6 (p. 6 / 39 lines) |
| `guinea_finalization` | 123 (2 paras) | 0 | 4 (2 / 2) | 6/6 | 0 / 0 | Pass | No / Pass | 6 (p. 6 / 48 lines) |
| `ethiopia_response_to_comments` | 124 (2 paras) | 0 | 4 (2 / 2) | 6/6 | 0 / 0 | Pass | No / Pass | 7 (p. 7 / 41 lines) |

All four runs recorded `digest_exclusions: []`, `untrusted_host_publisher: 0`, and `fallback_disclosed: true` (the DEV mAI client continues to hit Opus 403 quota limits and falls back to Sonnet).

### Key before/after improvements confirmed live

1. **Multi-pod SQLite `HTTP 500` eliminated on Posit:** Switching Posit Connect to volatile per-pod storage (`storage: volatile`, `queue: in_process`) removed the multi-process SQLite WAL `DatabaseError` lock contention seen on `d49c825`. Two back-to-back concurrent two-tab batches plus the free browser check completed with zero 500s.
2. **Benin research yield and date recovery:** Compared with `d49c825`, Benin's `country_mismatch` rejections dropped from 49 to 4, `missing_publication_date` dropped from 8 to 3, and the research route upgraded from `research_reduced` to `research_primary`. All three cited external sources in Benin's Annex A carried publication dates (`2026-11-01`, `2026-09-01`, `2026-04-13`) with zero landing pages (on `d49c825`, all five cited Benin sources were undated and included a country overview landing page).
3. **Word Annex A orphan guard:** Benin's Word export dropped from 7 pages (with a 1-line orphan closing boundary on Page 7 on `d49c825`) to 6 clean pages (Annex A on Page 6 of 6, 39 non-empty lines). Guinea (6 pages) and Ethiopia (7 pages) also fit Annex A on a single final page; Niger (8 pages) carried a 7-line closing block onto Page 8 rather than a 1-line orphan.
4. **All six review stages verified live:** `early_drafting` (Niger, Benin), `concept_review` (Ethiopia), `decision_review` (Ethiopia, Burkina Faso, Niger, Somalia), `roc_oc` (Guinea, Benin, Yemen), `finalization` (Guinea), and `response_to_comments` (Ethiopia). Both newly tested late stages rendered exact stage-specific headings (`"Raise before finalization"` / `"For finalization:"` / `"Later:"` and `"Raise in the response to comments"` / `"For the response to comments:"` / `"Later:"`).
5. **Graceful research fallback on Niger:** When live search returned `malformed_response` on Niger, the pipeline degraded cleanly to `research_document_led`, disclosed `"No external public sources are cited in this note."`, and printed four numbered verification prompts under `"Time limits."` without stalling the review.

### Minor observations

- **CDN host attribution:** Benin cited one article served from `1-88259.azureedge.net` (dated `2026-04-13`, clearly flagged `"Outside the standard trusted list; verify before use."`). ITS or a follow-up cleanup can optionally map or filter raw CDN hosts (`*.azureedge.net`, `*.cloudfront.net`) if desired.
- **Unmapped foreign-press host:** Ethiopia cited one article from `internazionale.it` (also flagged outside the standard trusted list).
- **Word visual checks:** Inspected Page 1 and the Annex A page for all four Word `.docx` exports (`benin_early_drafting`, `guinea_finalization`, `ethiopia_response_to_comments`, `niger_early_drafting`); navy banner, running stage header, amber caution panel, cyan numbered headings, footer, and Annex A layout all rendered cleanly.

## 4. Wave 2 red-team hardening and live verification (`469d95c`, runs 15-16)

Following an independent red-team and ITS-readiness audit of `src/cpf_fcv_reviewer/`, a second hardening batch (`469d95c`) was implemented, tested (`34 passed` in `tests/test_pilot_hardening_20261206.py`), and deployed to Posit Connect (per-pod volatile storage):

- **Security & privacy:** Removed `str(exc)[:400]` from `research_controller.py` and `logger.exception` from `routes.py` (`follow_on_assistant_failed`, `docx_export_failed`) so raw model/document text cannot leak into logs; added `@app.after_request` security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store` on `/api/*`); guarded `a.href` in `static/app.js` and `EvidenceItem.source_url` in `contracts.py` against non-`http(s)` schemes; added `"X-Accel-Buffering": "no"` on SSE responses.
- **Export & input resilience:** Stripped illegal XML control characters (`[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]`) in `extraction.py` and `export_docx.py` (preventing `lxml` HTTP 500 crashes on PDFs containing form-feeds or NULL bytes) and normalized `\r\n` before paragraph splitting; validated empty `cpf.filename` and unknown `review_stage` synchronously (`400`) in `create_review`.
- **ITS store protocol & volatile concurrency:** Replaced the hardcoded `isinstance(session_store, SQLiteSessionStore)` check in `app.py` with a protocol check (`storage_mode == "persistent"` and callable `claim_next`) so an ITS PostgreSQL store automatically uses `PersistentAssessmentWorker`; bounded `InProcessAssessmentQueue` with `ThreadPoolExecutor(max_workers=2)`.
- **Research & SSE resilience:** Generalized `_publication_date_from_url()` beyond Reuters to cover `YYYY/MM/DD`, `YYYYMMDD-`, and `YYYY-MM-DD` article URLs (removing an unguarded `date(...)` call); blocked generic shared CDN/blob hosts (`*.azureedge.net`, `*.cloudfront.net`, etc.); guarded `_publication_date_from_title()` against future years; skipped blank `data:` and `data: [DONE]` SSE frames in `_iter_converse_stream_events`; added JSON-object salvage + 1 retry on `_Observations` normalization; wrapped SSE `JSON.parse` in `try/catch`, and handled `retry-review` HTTP 409 by restoring state.

### Live verification on `469d95c`

- **Live headers & validation:** Confirmed `/health` (`release: 469d95c`, `storage: volatile`, `status: ok`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on `200 OK` `/api/reviews/<id>/result`, and synchronous `HTTP 400` on invalid `review_stage` and missing primary file.
- **Run 15 - Niger (`early_drafting`):** Completed cleanly (`54,767` B Word export) and upgraded from `0` accepted sources / `malformed_response` / `research_document_led` on `24ad0e3` to **7 accepted sources** (`reason: sufficient`, 3 dated including `2026-06-18` recovered from the `internazionale.it` URL, 0 CDN hosts).
- **Run 16 - Guinea (`finalization`) + Follow-on Assistant:** Completed in `309.7s` (`54,153` B Word export, `result_cc: no-store`) and upgraded from `research_reduced` (`missing_publication_date: 6`) on `24ad0e3` to **`research_primary`** (`missing_publication_date: 3`, 5 dated excerpts including `2026-06-05` recovered from the `rfi.fr` URL, 0 CDN hosts). Follow-on Assistant streaming completed cleanly (`2` messages rendered).

## 5. Artifacts (gitignored)

- `output/20261206_hardening-tests/`: `20261206_01_intake.png`, `20261206_verification-summary.json`, per-case folders (`niger_early_drafting/`, `benin_early_drafting/`, `guinea_finalization/`, `ethiopia_response_to_comments/`), and `wave2_469d95c/` containing Wave 2 Niger and Guinea sessions, Word `.docx` files, and summaries.
- Live assessment IDs and internal Posit bundle details are logged privately outside the repository.

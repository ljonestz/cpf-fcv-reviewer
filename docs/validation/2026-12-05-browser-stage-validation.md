# 2026-12-05 Live browser validation: `concept_review`, `early_drafting`, and header layout fix

- **Builds:** started on `b1184d5`, then fixed and deployed `d49c825` on internal Posit Connect, confirmed by `/health` (`status: ok`, `storage: persistent`, `queue: persistent_worker`, `worker: alive`).
- **Scope:** live Edge browser UI checks (intake, modal, session import, reload restoration, Tab 1/Tab 2, Follow-on Assistant streaming + refresh restoration, Word download) plus the two previously untested review stages (`concept_review` and `early_drafting`), bringing cumulative paid pilot runs to 10 of ~15 authorized.
- **Screenshot note:** all interactive checks ran live in the authenticated Microsoft Edge browser over CDP (`127.0.0.1:9222`). Because the headed Edge window was occluded/off-screen (`document.visibilityState === "hidden"`), `Page.captureScreenshot` timed out; full-page browser PNGs were rendered by serializing each live DOM state (with live form values and stylesheets) through headless Microsoft Edge via Playwright. Word previews were rendered to PDF via Word COM and to PNG via PyMuPDF.

## 1. Layout defect found on `b1184d5` and fixed in `d49c825`

- **Defect:** Visual inspection of the imported Somalia browser PNGs on `b1184d5` showed `#save-session-reminder` acting as a third flex item inside `.result-header` without wrapping, squeezing the `#result-title` container (`"Somalia CPF review"`) into a 1-character-wide vertical column at 1280px width.
- **Fix (`d49c825`):** Added `flex-wrap: wrap` and `flex: 1 1 320px` on `.result-header > div:first-child`, plus `.save-session-reminder { flex: 0 0 100%; }` in `src/cpf_fcv_reviewer/static/styles.css`, with regression test `test_result_header_wraps_save_session_reminder_onto_full_row` in `tests/test_frontend_accessibility.py`.
- **Pre-deploy verification:** `tests/test_frontend_accessibility.py` and `tests/test_smoke_mode.py` passed (`53 passed`), and `git diff --check` was clean.

## 2. Free live browser check on `d49c825` (no model calls)

- **Intake:** `.top-bar-badge` (`"Internal Pilot"`), Confidential upload wording, all six `#review-stage` options, and the six-step `"How the CPF Screener Works"` modal verified.
- **Somalia session import:** `#result-title` rendered horizontally across the header with `#save-session-reminder` on a full-width row underneath. Tab 1 and Tab 2 rendered cleanly; the `b1184d5` Basis boundary filter dropped the model's `"makes no ... determination"` restatement while keeping the closing boundary.
- **Persistence, Word, reset:** Page reload restored `"Somalia CPF review"` from SQLite via `sessionStorage`; authenticated `GET /export.docx` returned HTTP 200 (`54,719` bytes, `PK` header); `#reset-review` cleared `sessionStorage` and returned to intake.

## 3. Live paid browser runs (`d49c825`, runs 8-10 of ~15)

| Run | Case (stage) | Inputs | Outcome | Duration | Sources kept | Country mismatch | Undated | Route |
|---|---|---|---|---|---|---|---|---|
| 8 | Ethiopia (`concept_review`) | `Ethiopia CPF.pdf`; `Ethiopia RRA - May 2022.pdf` | complete, Word + assistant saved | ~7 min | 6 | 7 | 5 | `research_reduced` |
| 9 | Niger (`early_drafting`) | `Niger CPF FY26-31 (five-pager).docx`; `Niger RRA - June 2022.pdf` | failed in `review` (`mai_posit_incomplete` / `review_failed`) | ~315s | — | — | — | `research_sufficient` (SSE) |
| 10 | Benin (`early_drafting`) | `Benin CPF FY26-32 (five-pager).docx`; `Benin CPF CN Review_DN_April4 2025_Final.docx` | complete, Word saved | 270s | 7 | 49 | 8 | `research_reduced` |

### Ethiopia (`concept_review`) output, assistant, and Word checks

- **Readout & priorities:** `readout_overview` is 126 words in 2 paragraphs with 0 shared sentences with `overall_read`; 4 action-led priorities (2 `"Raise at the Concept Review"`, 2 `"Consider"`); close headings `"Before the Concept Review"`, `"For the Concept Review:"`, `"After approval:"`.
- **Openers & prose:** 6/6 unique answer openers across the two Fit readouts and four core findings (`clear`, `strongest`, `jobs`, `reform`, `selectivity`, `adaptation`), 0 bare `"Partly."`, 0 banned phrases.
- **Research & Basis:** `attempts=1`, `source_candidates=18`, `source_linked_excerpts=8`, `untrusted_host_publisher=0`. Three cited external sources (ReliefWeb, ACLED, AfDB; 1 page undated). No Basis boundary leak; closing boundary and Sonnet fallback disclosure present (Opus returned 403 quota exceeded).
- **Assistant & refresh restoration:** Submitted `"Which single FCV priority should the Concept Review chair raise first, and why?"` in the live browser; streaming completed cleanly (`OK:2`), and reloading the page restored both the full review and the two-message assistant conversation from SQLite.
- **Word export (`54,402` bytes, 6 pages):** Visually inspected Page 1 and Page 6 (`Annex A. Basis and limitations`); first-page navy banner with white mark, `"Concept Review"` subtitle, single amber caution panel, cyan section numbers, running header, footer `"AI-assisted output - verify before operational use"`, and Annex A on its own page all rendered cleanly.

### Niger (`early_drafting`) failure diagnostics (Run 9)

- Completed `extract`, `resolve_sources`, `research` (`attempt=1`, `research_sufficient`), `build_evidence`, and `map`.
- During `review`, after Opus returned 403 quota exceeded, the Sonnet fallback `converse-stream` call returned HTTP 200 and then terminated mid-stream (`mai_posit_incomplete`, `stop_reason=None`), raising `MaiPositUnavailable` (`run_failed`: `review_failed`). Browser showed `"Review stopped: The review could not be completed."` Not retried on Niger.

### Benin (`early_drafting`) output and Word checks (Run 10)

- **Readout & priorities:** `readout_overview` is 128 words in 2 paragraphs with 0 shared sentences with `overall_read`; 4 action-led priorities (2 `"Raise at the next review"`, 2 `"Consider"`); close headings `"Before the next review"`, `"For the next review:"`, `"After approval:"`.
- **Openers & prose:** 6/6 unique answer openers (`strongest`, `jobs`, `clear`, `reform`, `selectivity`, `adaptation`), 0 bare `"Partly."`, 0 banned phrases.
- **Research & Basis:** `attempts=1`, `source_candidates=18`, `source_linked_excerpts=8`, `untrusted_host_publisher=0`. Five cited external sources (ISS Africa, World Bank, OCHA, ACLED, ReliefWeb; all 5 flagged page undated). No Basis boundary leak; closing boundary and Sonnet fallback disclosure present.
- **Word export (`54,478` bytes, 7 pages):** Visually inspected Page 1 and Page 6 (`Annex A. Basis and limitations`); navy banner (`"Early drafting"`), running header, footer, single amber caution panel, and Annex A starting on Page 6 (closing boundary line wrapped onto Page 7) rendered cleanly.

## 4. Operational findings

1. **Multi-pod SQLite WAL `DatabaseError`:** Even with `max_processes: 1`, three active API worker processes ran concurrently against the shared SQLite WAL store (`PERSISTENCE_PATH`). Two of the three processes continuously logged `assessment_worker_claim_failed error_type=DatabaseError` and returned HTTP 500 whenever browser affinity cookies or unpinned requests routed to them (blocking the initial concurrent submission of Niger until browser routing cookies were cleared to pin the healthy process). This reinforces Open Item #8: SQLite WAL over shared network storage is unsafe under multi-process/multi-pod Connect execution and needs a single-writer or external database decision before broader pilot traffic.
2. **Mid-stream model termination:** Heavy `converse-stream` review calls can still terminate prematurely (`mai_posit_incomplete`, `stop_reason=None`) as seen in Niger run 9.

## 5. Artifacts (gitignored)

- `output/20261205_browser-tests/`: `20261205_01_intake.png`, `20261205_02_somalia-import-readout.png`, `20261205_03_somalia-import-detailed.png`, `20261205_somalia-import-live.docx`, `20261205_verification-summary.json`, plus per-case folders `ethiopia_concept_review/`, `niger_early_drafting/`, and `benin_early_drafting/` containing browser PNGs, saved sessions, Word `.docx`/`.pdf` files, and Word Page 1 / Annex A PNGs.
- Live assessment IDs logged privately outside the repository.

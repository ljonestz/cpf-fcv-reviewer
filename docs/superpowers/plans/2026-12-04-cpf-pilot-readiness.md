# CPF Screener supervised-pilot readiness: implementation plan (2026-12-04)

Base branch: `feat/report-restructure` (worktree `.worktrees/20261201-posit-enterprise-migration`).
Owner decisions: `output/20261204_cpf-readiness-check/20261204_pilot-decisions.md` (git-ignored; summarised here).
Editorial spec: `output/20261203_guinea-target-text/20261203_output-editorial-rules.md`, as amended below.

There are three tracks with separate file ownership. Each runs on its own branch from `feat/report-restructure` in its own worktree, and the coordinator merges them.

## Track R: research yield and diagnostics

Owns: `public_research.py`, `research_controller.py`, `country_detection.py`, `curated_research.py`, `fcv_readout.py`, the research functions in `mai_posit.py` (search, fetch, HTML text extraction), `scripts/*run_quality*` / corpus runner logging, and the related tests.

1. **Demonyms.** Add a curated table of adjective and plural forms (Ethiopian, Ethiopians, Nigerien, Somali, Yemeni, Guinean and so on) and use it in `_country_markers` and the country-support checks.
   - Keep the neighbour guards. These must still reject:
     - "Nigerian" for Niger;
     - "Bissau-Guinean", "Equatorial Guinean" and "Papua New Guinean" for Guinea;
     - "South Sudanese" for Sudan.
   - Leave out ambiguous forms such as "Congolese" for either Congo, or accept them only together with a disambiguating name.
2. **Caps.** `MAX_RETAINED_SOURCES` goes from 3 to 8 and `MAX_RETAINED_FINDINGS` from 6 to 12. The current-context bundle character cap goes from 6,000 to about 12,000.
3. **Dates.** Read the publication date from `<meta property="article:published_time">`, `<meta name="date|pubdate|publishdate|dc.date">`, JSON-LD `datePublished` and `<time datetime>`, before the text is reduced to p/h1/h2/li.
4. **Queries.** All three search templates name the preferred sources alongside the existing outlets: ACLED (public analysis pages only, never licensed data), OCHA, ReliefWeb, UNHCR, IOM, World Bank and UN.
5. **Low-yield retry.** When fewer than 2 claims are accepted, run one broader search (country plus "conflict" or "security", no outlets named) within the existing budget. Then continue to the existing fallback.
6. **Diagnostics.**
   - Persist the existing `_document_led_reason` and the counts from `_emit_diagnostics` (and the route and attempt counts) in the session result metadata and in the SSE event payload.
   - Make the corpus runner log them.
   - Never store URLs, quotes or model text in diagnostics.
7. **Model-knowledge fallback.** `readout_caveat_limitation` no longer prints the synthesis narrative. It emits: "Current conditions could not be established from external sources for this run. Conditions to verify before the meeting: (1) ... (2) ..." from `key_themes`, with two to four items. The review payload provenance stays "context-only; verify before use".

## Track P: platform

Owns: `background.py`, the queue/status parts of `routes.py`, the review-model fallback in `mai_posit.py` (`_generate` and its fallback, about lines 141-143 and 538-560), `templates/index.html` (the intake and holding-page text only, not the caution box), the holding-page and queue parts of `static/app.js`, and the related tests.

1. **Concurrency.** Run two reviews at once (a two-thread worker). Further submissions queue.
2. **Queue position.** Expose the queue position in the status and SSE payload. The holding page shows "Your review is queued behind N other review(s)" until it starts.
3. **Capacity failure.** If the fallback model also returns 403/429, fail closed with a safe error category (e.g. `model_capacity`) and the user text "The model service is at capacity. Please try again later." Never crash without a message.
4. **Upload wording.** Intake text: "You may upload documents up to Confidential. Do not upload Strictly Confidential material."
5. **Save reminder.** On the results page, near Save session: "Reviews are kept for 24 hours and may be cleared when the service is updated. Save the session file to keep a copy."

## Track O: output

Owns:
- `prompts/review.md` (and `prompts/repair.md` if needed);
- `contracts.py`;
- `validators.py`;
- `review_profiles.py`;
- `review_engine.py`;
- `export_docx.py`;
- `smoke.py`;
- the caution box in `templates/index.html`;
- the readout and detailed-note renderers in `static/app.js`;
- the related tests.

1. **Readout summary.**
   - Add a new field `readout_overview`: two paragraphs, 110 to 140 words, for the blue Snapshot box in the five-minute readout.
   - Paragraph 1: the FCV setting with one key fact, and what the draft CPF gets right.
   - Paragraph 2: opens by linking back to paragraph 1, then the main gap, what could go wrong, and what to change at this stage.
   - It is written for the meeting chair (must-knows and must-dos), closely linked to `overall_read` but never repeating it. Validator: no sentence identical to a sentence in `overall_read` (normalised).
   - Older sessions fall back to `overall_read`.
2. **Priority labels.**
   - `PriorityArea.emphasis`: `"raise"` or `"consider"`.
   - The application allows at most two "raise". Extra ones are downgraded to "consider" in rank order; this is a normalisation, not a failure.
   - Display "Raise at the [stage]" or "Consider" in plain grey after the title, in both tabs and in Word.
3. **Cap of four.** Standard and in-depth `priority_area_range` becomes (3, 4). The prompt changes to "3-4".
4. **Stage-aware close.** Labels by stage:

   | Stage | Label |
   |---|---|
   | concept_review | "Before the Concept Review" |
   | decision_review | "Before the Decision Review" |
   | roc_oc | "Before the ROC/OC" |
   | early_drafting | "Before the next review" |
   | finalization | "Before finalization" |
   | response_to_comments | "Before the response to comments" |

   - **Readout close:** a new field `before_review` = `{for_review, after_approval}`, one or two sentences each. It is shown as "**For the [stage]:** ..." and "**After approval:** ..." ("**Later:**" at finalization and response_to_comments). It replaces the bullet list and the pointer to the detailed analysis.
   - **Detailed note:** a new field `review_close`, three paragraphs, shown under the stage heading in place of the `cmu_check` notes:
     1. the shared aim, and that not everything must be settled at this stage;
     2. two or three questions the meeting should be able to answer, the edits the draft CPF can make with priority numbers, and any document checks;
     3. what can follow, and who picks it up.
   - "For operations" (the `downstream_operations` notes) stays as its own subheading.
   - **Stage horizon (provisional):**
     - Concept Review shapes the strategic choices.
     - Decision Review settles the links, results and scenarios.
     - ROC/OC covers decision-critical inconsistencies and final text only.
   - **"Can follow" rule:** an item waits only if the PLR, annual business planning or a named operation will carry it.
5. **Boundaries and Basis.**
   - Add the caution box's second line, browser and Word: "This note is an AI-assisted first pass for the CPF team and FCV reviewers, not a review or clearance."
   - Basis and limitations states each limitation once, in this order:
     1. purpose and boundary;
     2. documents reviewed;
     3. documents not available, plus the absence rule ("Where the note says something is missing, it means it was not found in the documents supplied.");
     4. time limits;
     5. external sources, one line each, with "(page undated)" where needed;
     6. the model note.
   - Fallback line: "Part of this review used a fallback model; quality may differ."
   - Closing boundary: "This note is not an official WBG classification and not a compliance, eligibility, adequacy or clearance decision."
   - Fit heading: use the country name ("Fit with Guinea's fragility context and the FCV Strategy").
6. **Yemen bug.** The Basis section says "No external public web sources were retained" while the body cites current-context evidence. Make the external-sources list derive from the same current-context evidence the review cites.
7. **Non-English quotes.** Keep exact quotes and add "[English translation]" in prose. Investigate why non-ASCII characters are garbled in the session or website path (Word is correct).
8. **Prose rules in the prompt:**
   - **Banned phrases:** "parts ways", "carry weight" and variants, "drivers-to-outcomes", "rather than a slogan", "working filter", "equally specific", "the supplied text" (use the absence rule instead), "coherent logic", "defensible basis".
   - **No meta lead-ins** describing the measures or the documents.
   - **Risk wording:** state consequences conditionally ("could", "may") unless a source states them.
   - **No endorsement phrasing.**
   - **Varied openings:** vary paragraph openings across consecutive paragraphs, not just sentences.
   - **Strategic level:** priority measures stay at CPF level; project-level detail goes to "For operations" notes.

## Verification ladder (CLAUDE.md)

1. Targeted tests per track.
2. The full provider-free suite after the merge, `ruff`, and `git diff --check`.
3. `tests/test_smoke_mode.py` and a local smoke browser flow.
4. The owner deploys to Posit.
5. Three paid runs, as authorised: Guinea (ROC/OC), Ethiopia (Decision Review) and Burkina Faso, with two submitted at the same time.

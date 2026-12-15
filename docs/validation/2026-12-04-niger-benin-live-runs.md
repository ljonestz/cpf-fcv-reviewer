# 2026-12-04 Niger and Benin full-package live Posit runs

- **Build:** release `ac8c72d` on internal Posit Connect, confirmed by `/health`: `storage: persistent`, `queue: persistent_worker`, `worker: alive`.
- **Type:** two quality runs. They used model APIs (mAI DEV) and were authorised by the owner. Both were submitted at the same time.
- **Runner:** the gitignored pilot runner. Assessment IDs were logged outside the repository.

## Results

| Case | Stage | Package | Outcome | Sources kept | Country mismatch | Undated | Route | Repairs |
|---|---|---|---|---|---|---|---|---|
| Niger | Decision Review | CPF, PLR, FY18-22 CPF, PRA Eligibility Note, RRA (context) | complete, Word saved | 6 | 2 | 7 | research_reduced | 1 |
| Benin | ROC/OC | five-pager, supporting documents, PRA Eligibility Note, Concept Note decision note (context) | complete, Word saved | 7 | 8 | 7 | research_reduced | 0 |

Both runs used the Opus review model, with part of the pipeline on the fallback model, which Basis discloses. Benin finished in about 6 minutes and Niger in about 9.

## Output checks (session data, website renders and Word files)

- **Openers:** the six answers (two fit readouts and four core findings) open with different words in both runs, and no answer opens with a bare verdict.
- **Priority titles:** all eight are action-led, each run has four priorities (two "Raise", two "Consider"), and the readout summary is 119 to 120 words.
- **Stage close and Basis:** the stage close shows "For the Decision Review" or "For the ROC/OC" with "After approval". The Basis section has the six parts, one undated flag per source, and the closing boundary.
- **Telemetry kept out:** the research-coverage telemetry limitation was filtered out of Basis in both renders.

## Defect found and fixed

In both runs the model's own "advisory review, makes no determination" limitation appeared as a flag under "Documents reviewed". It repeated the purpose line and the closing boundary. The Basis restatement filter now drops it, the same in Word and on the website (`export_docx.py`, `app.js`). A regression test was added, and the full provider-free suite passed (1,945 passed, 1 skipped).

## Open observations

- Every retained page in both runs lacked a machine-readable publication date, although some titles name a month (for example "April 2026"). Date extraction from these publishers needs a later look.
- Benin has no RRA in the corpus, so RRA alignment was not assessed. The run disclosed this.

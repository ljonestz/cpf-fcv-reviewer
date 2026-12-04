# 2026-12-03 Report restructure: internal live corpus runs

Branch `feat/report-restructure`. Internal Posit Connect build, mAI Factory DEV models
(review: Opus 5.5; helpers: Sonnet 5.5). Provider-backed quality runs, not smoke.
Inputs: the internal seven-country test corpus (kept outside the repository). Outputs,
assessment identifiers and session files stay outside the repository.

## Release 5bbcd11 (prompt 4.4.0)
- Review calls failed with HTTP 500 about 240 seconds into each non-streaming Converse
  call. Earlier successful runs (about 26k output tokens) finished near 250 seconds, so
  the longer 4.4.0 output crossed an upstream gateway time limit.

## Release 40fdab7 (review and repair use converse-stream)
| Case | Outcome | Notes |
|---|---|---|
| Guinea (ROC/OC) | complete | review 245k in / 35k out via converse-stream |
| Yemen (ROC/OC) | complete | limited diagnostic-framing mode |
| Niger (decision review) | complete | |
| Ethiopia (decision review) | complete | document-led research |
| Somalia (decision review) | complete | |
| Benin (ROC/OC) | failed | `package_document_too_large` (411-paragraph DOCX hit the 250-page budget) |
| Burkina Faso (decision review) | lost | client read timeout dropped the pod pin; result unrecoverable |

Editorial review of the five Word reports against the agreed reference note: voice,
section order, direct question answers, caveat placement and numbered prose measures
held across countries. Defects found and fixed in the next release:
- framing caveat repeated when the model's rationale already said it;
- framing lens named in a finding ("Applied as a proposed at-risk lens");
- research-breadth telemetry in "Points to bear in mind".

## Release f875d57 (prompt 4.4.1, framing and telemetry fixes, DOCX segment budget)
- Benin passed extraction and the review call (413k in / 23k out); the repair call then
  returned `403 Quota Exceeded`. Burkina Faso and Guinea failed at the first review call
  with the same 403. The Opus 5.5 DEV quota was exhausted; Sonnet calls still succeeded.
- Prompt 4.4.1 output is not yet verified live.

## Local checks
Full provider-free suite on 40fdab7: 1,881 passed, 1 skipped (gunicorn unavailable on
Windows). Targeted suites for later commits passed. Ruff could not run on the Windows
machine (blocked by application control policy).

## Release a1ba311 (fallback to the helper model on review-model 403/429)
Opus 5.5 still returned `403 Quota Exceeded`; each run fell back to Sonnet 5.5.
| Case | Outcome | Notes |
|---|---|---|
| Guinea (ROC/OC) | complete | fallback logged; notice once in Basis; framing caveat once; telemetry line dropped |
| Benin (ROC/OC, full package) | complete | 411-paragraph supporting DOCX, PRA note and concept-note review read in full; fallback notice in Basis |

Open item: in limited diagnostic-framing mode the first Fit answer opens with the mode label
("Limited FCV diagnostic-framing assessment:"); move that label to Basis in a later prompt.
Both runs used the fallback model, so prompt 4.4.1 quality on Opus is still unverified.

## Release f838485 (RRA selection, mode label, SQLite storage)
No model-backed review run. Local Yemen check: the June 2025 RRA Update has an
established cover date and the March 2022 RRA does not; the old rule returned no
diagnostic for the pair, the new rule selects the update. Posit `/health` returned
`storage: persistent`, `worker: alive`. A saved session imported through
`/api/reviews/import-session` was returned after a 17-minute idle period that ended
one pod, and by 8 of 8 later requests without a pod cookie.

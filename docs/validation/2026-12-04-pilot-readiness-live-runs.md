# 2026-12-04 Supervised-pilot readiness: live Posit runs

- **Build:** `07fd2a3` on branch `feat/report-restructure`, deployed to internal Posit Connect as bundle 208548. The deploy task exited with code 0.
- **Live `/health`:** release `07fd2a3`, `storage: persistent`, `queue: persistent_worker`, `worker: alive`.
- **Content access:** `logged_in`.
- **Type:** quality runs. They used model APIs (mAI DEV) and were authorised by the owner, three in total.
- **Runner:** the gitignored pilot runner, which logs only safe progress fields and the research diagnostics (reason and counts). Assessment IDs were logged outside the repository.

## Results

| Case | Stage | Submitted | Outcome | Sources kept | Country mismatch | Undated | Route |
|---|---|---|---|---|---|---|---|
| Guinea | ROC/OC | 19:22:25 | complete, Word saved | 6 | 11 | 4 | research_reduced |
| Ethiopia | Decision Review | 19:22:52 (concurrent) | complete, Word saved | 6 | 5 | 3 | research_primary |
| Burkina Faso | Decision Review | after the first two | complete, Word saved | 5 | 3 | 7 | research_reduced |

- **Concurrency:** Guinea and Ethiopia ran at the same time without queueing, and both finished in about 7 minutes.
- **Research yield:** on 3 December Ethiopia kept 0 sources and Guinea kept 3. In these runs neither needed the low-yield retry.
- **Burkina Faso:** this is its first successful run.

## Output checks (from the session data, renders and Word files)

- The readout summary is 107 to 131 words, with no sentence copied from `overall_read`.
- Each run has four priorities, two labelled "Raise at the [stage]" and two "Consider".
- The stage close appears: "Before the ROC/OC" or "Before the Decision Review", with the "For the ...:" and "After approval:" lines.
- The detailed note and Word carry:
  - the caution box's first-pass line;
  - the country-named Fit heading;
  - the "Before the [stage] and for operations" section;
  - the six-part Basis section, with the absence rule and the closing boundary;
  - a cited-sources list with "(page undated)".
- All three disclose that part of the review used the fallback model, because of the DEV quota.

## Residual issues (not blocking a supervised pilot)

1. Guinea's priority titles state the gap rather than the action. The Ethiopia and Burkina Faso titles are action-led.
2. Ethiopia uses "driver-to-outcome passage" (jargon) and "well developed" (mild endorsement).
3. Basis "Documents reviewed" can still repeat a point (Ethiopia: staffing, and missing items), because limitations are sorted into the parts by keyword.
4. One source shows a CDN host (`azureedge.net`) as its publisher. It is flagged as outside the trusted list.
5. French input was not exercised, because the Burkina Faso CPF used is in English.
6. `RELIEFWEB_APP_NAME` is not set on Posit, so the ReliefWeb backup route is off.

Artefacts are in `output/20261204_pilot-runs/` (gitignored): the session JSON, the Word files, the HTML renders and the PNG screenshots.

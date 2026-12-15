# 2026-12-05 Yemen and Somalia live Posit runs (Word redesign build)

- **Build:** release `192bc8c` on internal Posit Connect, confirmed by `/health`. This build carries the Word export aligned with the FCV Project Screener.
- **Type:** two quality runs, submitted at the same time. They used model APIs (mAI DEV) and fall within the owner's iterative-run budget (runs 6 and 7 of about 15).
- **Runner:** the gitignored pilot runner. Assessment IDs were logged outside the repository.

## Free live check before the runs

The Niger and Benin saved sessions were imported into the live service through the session-import route, and their Word notes were downloaded (HTTP 200). The live files contain:
- the first-page banner with the screener mark;
- the running header and the footer;
- one caution panel;
- numbered headings;
- "Annex A. Basis and limitations".

The check made no model calls.

## Results

| Case | Stage | Inputs | Outcome | Sources kept | Country mismatch | Undated | Route | Repairs |
|---|---|---|---|---|---|---|---|---|
| Yemen | ROC/OC | CPF ROC package; June 2025 RRA update and March 2022 RRA (context) | complete, Word saved | 6 | 71 | 4 | research_primary | 0 |
| Somalia | Decision Review | CPF with annexes; RRA (context) | complete, Word saved | 6 | 17 | 4 | research_primary | 0 |

## Output checks

- **Openers:** in both runs the six answers open with different words.
- **Priorities:** all priority titles are action-led, with two "Raise" and two "Consider" in each run. The readout summaries are 121 and 133 words.
- **Word:** each note has one caution panel and Annex A, and the model note appears only as the fallback disclosure.
- **Yemen Basis bug:** the earlier bug did not recur. The external sources list matches the cited current-context evidence (ReliefWeb, ACLED).

## Defect found and fixed

In the Somalia Basis, the model's limitation "makes no policy, compliance, eligibility or classification determination" escaped the boundary-restatement filter, because the filter matched only "makes no determination". The filter now matches any "makes no ... determination" clause, in Word and on the website. A regression case was added.

## Observations

- **Yemen, 2022 RRA:** the June 2025 update had the full diagnostic mapping. The March 2022 RRA was treated as a context document; its summary failed, and the review excluded it with a disclosure. The session does not keep the safe reason code. The 2025 update supersedes it, so the effect is limited. Persisting the reason code would help diagnose this.
- **Publisher shown as a host:** Somalia lists one publisher as a host name ("www.cnbcafrica.com"). This is the known host-as-publisher display issue.
- **Country-mismatch rejections:** Yemen rejected 71 candidates for country mismatch and still kept 6 sources.

# 2026-12-07 Independent readiness review, hardening fixes and live runs

## Scope

An independent check of the 2026-12-06 red-team and readiness handover, followed by
overnight fixes for the issues most likely to stop colleagues using the Posit pilot.
Historical records are unchanged; this record covers only the work below.

## Handover discrepancies found

- The live Posit release at the start was `67c8edf`, not the commit the handover named.
- Sixteen paid runs had been used against the owner's budget of about 15. This session
  added two (total 18), within the owner's standing approval for test runs.
- The `response_to_comments` stage had been exercised without any earlier comments, so
  follow-through checking had not actually been validated.
- Volatile per-pod storage loses reviews when the pod idles out or when a request is
  routed to a different pod. Users would see "review not found" on download or assistant
  use. This was the largest practical stumbling block for a wider pilot.

## Fixes (`2a176ad`, `37712c4`, `e2e7950`, `5434a7c`; live release `5434a7c`)

| Area | Change |
|---|---|
| Lost sessions | The page keeps a copy of the finished review and assistant history in the tab. If the server answers 410 (review gone), the page re-imports the copy and retries the download, assistant message or restore. |
| Retry | `review_schema_invalid` is now retryable; retries are capped at one per review (409 `retry_limit` with a plain-language message). |
| Model stream | A stream cut mid-frame or mid-JSON line is treated as an incomplete stream and retried, rather than failing the review. |
| Worker | Progress events refresh the running heartbeat so long reviews are not reclaimed as stale; unhandled in-process failures are logged by type. |
| Dates | Dates taken from titles carry the `title_month` basis instead of being presented as excerpt dates. |
| Word export | Lead-sentence bolding no longer splits on abbreviations (p., e.g., U.S.) or list numerals and skips list-like chunks; surrogate and non-character code points are stripped before writing XML. |
| Countries | French names of Guinea-Bissau, Equatorial Guinea and Papua New Guinea no longer pass as Guinea. |
| Prior comments | File names using WBG "CN Review_DN" shorthand are recognised as earlier comments. Placeholder "Comment addressed" lines are hidden, and the Basis claim that earlier comments were not supplied is dropped when the follow-through report exists, and Documents reviewed says the earlier comments were checked separately (Word and web). |
| Assistant | Model line breaks inside assistant paragraphs now reflow instead of wrapping at half width. |
| UI wording | The retention notice now says reviews are held temporarily and that the session file is the way to keep one; failure messages explain that a single retry needs no re-upload. |
| Framing | `X-Frame-Options` is `SAMEORIGIN` so the Posit dashboard can frame the app. |
| Posit setting | Idle timeout raised from 900 to 3600 seconds (reversible). `min_processes` 1 was refused by the server limit and needs a Posit admin. |

## Verification

- Provider-free tests: full suite on `e2e7950`'s code before the last two small
  changes, 2,008 passed and 1 skipped (Gunicorn unavailable on Windows). After them,
  the hardening, frontend, prior-comment, failure-handling, accessibility, smoke and
  Word export suites (204 tests) pass; changed files are ruff-clean.
- Free live check on `5434a7c`: a saved Benin session was imported, an unknown
  review ID returned 410, the page restored the review from its tab copy under a new ID,
  and the Word export returned 200 with no placeholder comment lines and the
  follow-through note in Documents reviewed. Reset cleared the tab copy.
- Paid run 17, Benin `response_to_comments` with the real concept-review decision note:
  completed, primary research with 8 sources, a follow-through report with 11 checks,
  and Word export. It correctly flagged an FY range mismatch between documents.
- Paid run 18, Somalia `decision_review`: completed, primary research with 8 sources,
  Word export, assistant answer, and refresh restoration of review and assistant. Both runs were on `37712c4`; full-page
  PNGs of intake, progress, readout, detailed analysis, assistant and refresh were
  rendered and inspected (kept outside the repository).
- Both paid runs used the fallback model for part of the work, which the Basis annex
  discloses.

## Still open (owner or ITS)

- Managed database for review state (removes the reliance on the tab copy).
- Posit admin to allow `min_processes` of at least 1, or to pin a single pod.
- Production mAI quota for the primary model; the DEV banner remains.
- InfoSec sign-off for Confidential documents, SSO-based ownership, CSRF and egress
  controls; feedback and monitoring.
- Syndicated wire stories can appear under the host publisher's name.
- The corporate checkpoints section is mostly generic text.
- French input remains untested on a real package; `RELIEFWEB_APP_NAME` is unset.
- Digest exclusion continues after capacity errors; confirm this matches the
  fail-closed rule.

# Report restructure: implementation plan (2026-12-03)

Branch: `feat/report-restructure` (from `feat/posit-connect-enterprise-migration` at `97271a6`).
Target text: the owner-approved Guinea reference note (v3) and editorial rules, kept outside
the repository in the worktree's gitignored `output/20261203_guinea-target-text/`.

## Done (commit 7dd0775)
- `PriorityArea.readout_summary` and `PriorityArea.illustrative_wording` (optional, default "";
  wording blanked when sensitivity is withhold).
- `SectionSegues`: only `priority_measures` and `cmu_downstream` required; the other three
  optional and no longer authored or rendered.
- Prompt review 4.4.0 / repair 3.3.0: reader and voice ("the draft CPF", no reviewer "we",
  direct suggestions), no transition paragraphs or document signposting, caveats stated once,
  light qualifier on sentences relying on undated reporting, new content order and lengths.
- Validators and engine scrub/repair cover the two new fields.

## Shared rendering rules (Word export and website Detailed tab)
Document type label: "CPF" unless the primary document filename indicates a CEN ("CEN"
as a word, case-insensitive), then "CEN". Never "CPF / CEN" in headings.

Detailed note section order (core_findings layout; the legacy layout without core_findings
keeps its current behaviour):
1. **Overall assessment**: `overall_read` only. No framing line, no segue.
2. **Fit with the country's fragility context and the FCV Strategy**: H2
   "How well does the draft {TYPE} respond to the RRA and current FCV dynamics?" +
   `alignment_readout`; H2 "How does the draft {TYPE} contribute to current FCV Strategy
   priorities?" + `strategy_readout`. No short panel labels.
3. **Assessment against the four review questions**: unchanged numbered question headings,
   `finding.assessment`. No segue.
4. **Corporate checkpoints** (if present): no sub-headings when
   `fcv_envelope_alignment.evidence_ids` is empty: IDA21 note paragraph(s), then the Envelope
   note as a closing paragraph. When Envelope evidence exists, keep H2 "IDA21 FCV Policy
   Commitment" and H2 "FCV Envelope alignment". No eyebrows, definitions or rating rows.
5. **Priority measures to strengthen the draft {TYPE}**: `section_segues.priority_measures`
   lead-in if non-blank. Per area, numbered heading "{n}. {heading}"; one paragraph
   `assessment` + " " + `why_it_matters`; one paragraph `recommended_action` with no label;
   if `illustrative_wording` is non-blank, a block labelled "Illustrative wording" with the
   text in italics. No "Where to act", destination pill, "Target" or "Recommended action"
   labels in the core layout. Keep "Comment addressed" when present.
6. **Before the meeting and for operations** (if `cmu_downstream_notes`):
   `section_segues.cmu_downstream` lead-in if non-blank; H2 "Before the meeting"
   (category `cmu_check`) and H2 "For operations" (category `downstream_operations`), each
   note as a prose paragraph (title omitted). No "Scope" labels or badges. Omit an empty group.
7. Earlier-comments and draft-review-comment sections: unchanged.
8. **Basis and limitations** (replaces "Evidence base and verification flags" and, on the
   website, the separate "Basis and important limitations" disclosure):
   - Framing paragraph first, led by "Framing used for this review.": "As part of this AI
     review, the country was assessed as {an at-risk | a conflict-affected | an in-crisis |
     an in-transition} setting. {rationale} This is a suggested designation to frame the AI
     analysis, not an official classification." Coordinator override: "The coordinator asked
     for this review to use the {label} framing. ... not an official classification."
     Category `undetermined` or no framing: omit the paragraph.
   - Documents reviewed (primary, accompanying package, contextual, coverage note).
   - External public sources (numbered).
   - Points to bear in mind (bulleted, de-duplicated):
     * one source-dating flag with correct pluralisation, e.g. "The 3 external sources could
       not be dated automatically from the pages themselves; confirm the originals before
       relying on them in meetings." (singular: "The external source could not be dated...");
       drop a `limitations` entry that starts "Retrieved " and contains "without publication
       dates" when this flag is shown;
     * caution-host flag with correct pluralisation;
     * model `limitations`, de-duplicated after whitespace/case normalisation;
     * drop parser telemetry lines matching "pages attempted; ... thematic diagnostic synthesis
       complete." (keep the limited-framing downgrade warning);
     * low-confidence framing flag;
     * final fixed line "This review makes no determination of policy applicability,
       compliance or eligibility." unless an equivalent line is already present.

## Word export only
- One document: the detailed note. Remove `?view=summary` from the export route (now 400 like
  any unknown view) and the summary branch of `build_docx`.
- First-sentence bolding: in body paragraphs of sections 1-6 that contain two or more
  sentences, bold the first sentence. Not for one-sentence paragraphs, list items, the
  illustrative wording block, headings or the Basis and limitations section. Respect existing
  `**...**` handling.
- Remove the `SEGUE_*` fallback constants.
- Keep the advisory notes, banner and editable layout. Restyle the shading hook formerly keyed
  on "Recommended action:" so the illustrative wording block gets the teal accent instead.

## Website only
- Five-minute tab: "Overall assessment" (`overall_read`); "Priority measures" as a numbered
  list, each item a bold `heading` followed by `readout_summary` (fallback: the first two
  sentences of `recommended_action`); "Before the meeting" as a short bulleted list of the
  `cmu_check` note titles (omitted when none), then the line "The detailed analysis sets out
  the full reasoning, the evidence and illustrative wording for each measure." No scorecard
  tiles, panels, corporate checkpoints, question grid, framing or evidence annex.
- Detailed tab: section order and content as above (numbered section headers and TOC
  updated); Basis and limitations rendered inside the Detailed tab at the end, not below both
  tabs. No first-sentence bolding on the website.
- Results header: remove the framing span from `#result-context`.
- Downloads: remove `#export-readout-docx`; the remaining Word button downloads the detailed
  note.
- Remove `FALLBACK_SEGUES` for the three retired segues; render the two lead-ins only when
  non-blank.

## Validation
Targeted tests, full suite, ruff, `git diff --check`, smoke suite, local smoke render; deploy
to Posit; health check; live runs across the test corpus (multiple runs authorised on Posit).

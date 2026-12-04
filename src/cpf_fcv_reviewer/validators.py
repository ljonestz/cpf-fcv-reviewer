from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from .contracts import (
    AssessmentStatus,
    CoreQuestion,
    DiagnosticMode,
    DiagnosticProvenance,
    DocumentRole,
    EvidenceItem,
    FCVStrategicShift,
    RecommendationScale,
    ReviewResult,
    RunMetadata,
)
from .country_detection import COUNTRY_ALIASES
from .review_profiles import STAGE_PROFILES

DETERMINATION_PATTERNS = (
    r"\b(?:cpf|cen|program|draft|it)\s+(?:(?:fully|partly|partially)\s+)?"
    r"(?:meets?|does\s+not\s+meet|fails?\s+to\s+meet)\s+(?:the\s+)?pc14\b",
    r"\bpc14\s*:\s*(?:meets|partly\s+meets|does\s+not\s+meet|compliant)\b",
    r"\bpc14(?:\s+commitment)?\s+(?:is|was|has\s+been)\s+"
    r"(?:(?:not|partly|partially)\s+)?(?:met|satisfied)\b",
    r"\b(?:cpf|cen|program|draft|it)\s+(?:(?:fully|partly|partially)\s+)?"
    r"(?:meets?|does\s+not\s+meet|fails?\s+to\s+meet)\s+"
    r"(?:the\s+)?ida21\s+fcv\s+policy\s+commitment\b",
    r"\bida21\s+fcv\s+policy\s+commitment\s+(?:is|was|has\s+been)\s+"
    r"(?:(?:not|partly|partially)\s+)?(?:met|satisfied)\b",
    r"\beligible for\b",
    r"\beligibility for\b",
    r"\bis triggered\b",
    r"\bcomplies? with\b",
    r"\bcriteria are met\b",
    r"\bhas cleared\b",
    r"\bconstitutes clearance\b",
    r"\bis(?:\s+not|n't)?(?:\s+listed)?\s+on\s+(?:the\s+)?"
    r"(?:world\s+bank(?:\s+group)?\s+)?(?:(?:fcv|fcs)\s+list|list\s+of\s+"
    r"(?:fcv|fcs)(?:-affected)?\s+countries)\b",
)
LIMITED_MODE_ALIGNMENT_PATTERN = re.compile(
    r"\b(?:rra(?:[-\s]+[a-z0-9]+){0,3}[-\s]+alignment|"
    r"alignment\s+with\s+(?:the\s+)?rra)\b",
    re.IGNORECASE,
)
LIMITED_MODE_ABSTENTION_PATTERN = re.compile(
    rf"(?:{LIMITED_MODE_ALIGNMENT_PATTERN.pattern}\s+"
    r"(?:(?:(?:was|is)\s+not|cannot|could\s+not)\s+(?:be\s+)?"
    r"(?:assessed|evaluated|rated)\b|(?:has|have)\s+not\s+been\s+"
    r"(?:assessed|evaluated|rated)\b|(?:is|was)\s+not\s+assessable\b|"
    r"(?:is|was)\s+outside\s+(?:the\s+)?scope\b)|"
    r"(?:(?:does|did)\s+not|cannot|could\s+not)\s+"
    rf"(?:assess|evaluate|rate)\s+{LIMITED_MODE_ALIGNMENT_PATTERN.pattern}|"
    rf"(?:has|have)\s+not\s+(?:assessed|evaluated|rated)\s+"
    rf"{LIMITED_MODE_ALIGNMENT_PATTERN.pattern}|"
    rf"no\s+{LIMITED_MODE_ALIGNMENT_PATTERN.pattern}\s+"
    r"(?:assessment|evaluation|rating)\s+(?:is|was)\s+possible\b|"
    rf"no\s+(?:assessment|evaluation|rating)\s+of\s+{LIMITED_MODE_ALIGNMENT_PATTERN.pattern}"
    r"\s+(?:is|was)\s+possible\b)",
    re.IGNORECASE,
)
LIMITED_MODE_ANAPHORIC_CLAIM_PATTERN = re.compile(
    r"\b(?:it|this\s+alignment|that\s+alignment)\s+"
    r"(?:is|was|appears|seems|remains)\s+"
    r"(?:(?:very|largely|clearly|mostly)\s+)?"
    r"(?:strong|weak|partial|full|clear|high|low|good|poor)\b(?=\s*(?:[,;:]|$))",
    re.IGNORECASE,
)
FINALIZATION_OVERREACH_TERMS = (
    "replace all",
    "rebuild the entire",
    "redesign the whole",
)
FINALIZATION_COMMITMENT_SUBJECT_PATTERN = (
    r"(?:world bank group|wbg|world bank|bank|government|cpf|"
    r"implementing partners?)"
)
FINALIZATION_FINANCIAL_TARGET_PATTERN = (
    r"(?:the\s+)?(?:project\s+)?"
    r"(?:financing|funding|disbursements?|support)"
)
FINALIZATION_ARCHITECTURE_NOUN_PATTERN = (
    r"(?:"
    r"(?:delivery|institutional|coordination)\s+"
    r"(?:unit|mechanism|architecture|platform|system|arrangement|body)|"
    r"architecture)"
)
FINALIZATION_NEW_ARCHITECTURE_CONTENT_PATTERN = re.compile(
    rf"(?:(?:a|an|the)\s+)?(?:[a-z-]+\s+)?new\s+"
    rf"{FINALIZATION_ARCHITECTURE_NOUN_PATTERN}\b",
    re.IGNORECASE,
)
FINALIZATION_FINANCIAL_CONTENT_PATTERN = re.compile(
    rf"(?:{FINALIZATION_FINANCIAL_TARGET_PATTERN}\s+"
    rf"(?:to\s+be\s+)?(?:conditional|contingent)\s+(?:on|upon)\b|"
    rf"(?:condition|conditioning)\s+{FINALIZATION_FINANCIAL_TARGET_PATTERN}\s+"
    rf"(?:on|upon)\b|"
    rf"(?:tie|ties|link|links)\s+{FINALIZATION_FINANCIAL_TARGET_PATTERN}\s+to\b|"
    rf"{FINALIZATION_FINANCIAL_TARGET_PATTERN}\s+dependent\s+(?:on|upon)\b)",
    re.IGNORECASE,
)
FINALIZATION_NAMED_COMMITMENT_CONTENT_PATTERN = re.compile(
    rf"(?:(?:the\s+)?{FINALIZATION_COMMITMENT_SUBJECT_PATTERN}\s+commits?\s+to|"
    rf"commit\s+(?:the\s+)?{FINALIZATION_COMMITMENT_SUBJECT_PATTERN}\s+to)\s+"
    rf"(?:(?:a|an|the)\s+)?(?:[a-z-]+\s+)?new\s+"
    rf"(?:facility|architecture)\b",
    re.IGNORECASE,
)
FINALIZATION_COMMITMENT_CONTENT_PATTERN = re.compile(
    r"(?:new\s+(?:binding\s+)?commitments?\b|"
    r"new\s+reporting\s+(?:obligations?|requirements?)\b|"
    r"publish\s+(?:quarterly\s+)?reports?\b)",
    re.IGNORECASE,
)
FINALIZATION_PRESCRIPTIVE_OPENING_PATTERN = re.compile(
    rf"^\s*(?:"
    rf"(?:(?:the\s+)?(?:draft|cpf)\s+should\s+|"
    rf"(?:the\s+)?{FINALIZATION_COMMITMENT_SUBJECT_PATTERN}\s+"
    rf"(?:should|must)\s+)?(?:"
    rf"(?:make|require|condition|tie|link|introduce|design|create|establish|build|develop|"
    rf"set\s+up|launch|put\s+in\s+place|commit|bind|add)\b|"
    rf"revise\s+the\s+cpf\s+to\b|"
    rf"add\s+(?:wording\s+that|a\s+sentence)\b|"
    rf"(?:require|mandate)\s+(?:the\s+)?{FINALIZATION_COMMITMENT_SUBJECT_PATTERN}\s+to\b)|"
    rf"(?:the\s+)?{FINALIZATION_COMMITMENT_SUBJECT_PATTERN}\s+commits?\s+to\b"
    rf")",
    re.IGNORECASE,
)
FINALIZATION_CONTENT_PATTERNS = (
    FINALIZATION_NEW_ARCHITECTURE_CONTENT_PATTERN,
    FINALIZATION_FINANCIAL_CONTENT_PATTERN,
    FINALIZATION_NAMED_COMMITMENT_CONTENT_PATTERN,
    FINALIZATION_COMMITMENT_CONTENT_PATTERN,
)

SUMMARY_TITLE_LOCATOR_PATTERN = re.compile(
    r"\b(?:pages?|p\.?|pp\.?|sections?|paras?|paragraphs?)\s*"
    r"(?:no\.?\s*)?\d+(?:\.\d+)*(?:\s*[-–]\s*\d+(?:\.\d+)*)?\b",
    re.IGNORECASE,
)
SUMMARY_TITLE_DRAFTING_INSTRUCTION_PATTERN = re.compile(
    r"\b\d+\s+(?:short\s+)?sentences?\b|\b(?:in|under)\s+the\s+[\w -]{1,60}\s+section\b",
    re.IGNORECASE,
)
STRATEGY_REGISTRY_EVIDENCE_IDS = {
    shift: f"registry-PUB-FCV-STRAT-{index:03d}"
    for index, shift in enumerate(FCVStrategicShift, start=1)
}
CURRENT_FCV_TOPIC_PATTERNS = {
    "political": re.compile(
        r"\b(?:political (?:transition|instability|crisis|tensions?|violence)|"
        r"governance (?:crisis|failure|breakdown|risk)|elections?|coup|repression|"
        r"military (?:rule|takeover)|legitimacy)\b",
        re.IGNORECASE,
    ),
    "violence": re.compile(
        r"\b(?:conflicts?|violence|violent|attacks?|fighting|unrest|militants?|"
        r"clashes?|armed (?:groups?|conflict|actors?|attacks?|clashes?)|"
        r"security (?:incidents?|crisis|deterioration|forces?|threats?))\b",
        re.IGNORECASE,
    ),
    "land": re.compile(
        r"\b(?:land (?:conflict|dispute|tenure|rights?|access|ownership|evictions?)|"
        r"tenure|resource (?:conflict|competition|dispute))\b",
        re.IGNORECASE,
    ),
    "displacement": re.compile(
        r"\b(?:displacement|displaced|refugees?|"
        r"humanitarian (?:crisis|needs?|emergency|access))\b",
        re.IGNORECASE,
    ),
    "cohesion": re.compile(
        r"\b(?:social cohesion|communal|intercommunal|ethnic|grievances?)\b",
        re.IGNORECASE,
    ),
}
CURRENT_FCV_DIRECTION_PATTERNS = {
    "worsening": re.compile(
        r"\b(?:increas(?:e|ed|es|ing)|worsen(?:ed|ing|s)?|intensif(?:y|ied|ies|ying)|"
        r"escalat(?:e|ed|es|ing)|rose|rising|deteriorat(?:e|ed|es|ing)|"
        r"erupt(?:s|ed|ing)?|broke out)\b",
        re.IGNORECASE,
    ),
    "improving": re.compile(
        r"\b(?:decreas(?:e|ed|es|ing)|declin(?:e|ed|es|ing)|fell|falling|"
        r"dropp(?:ed|ing)|improv(?:e|ed|es|ing)|eas(?:e|ed|es|ing)|"
        r"reduc(?:e|ed|es|ing)|stabili[sz](?:e|ed|es|ing)|"
        r"progress(?:ed|es|ing)?)\b",
        re.IGNORECASE,
    ),
    "stable": re.compile(
        r"\b(?:remain(?:ed|s)? stable|stable|unchanged|steady)\b",
        re.IGNORECASE,
    ),
    "ongoing": re.compile(
        r"\b(?:affect(?:s|ed|ing)?|persist(?:s|ed|ing)?|continued|ongoing|"
        r"(?:is|are|was|were) widespread)\b",
        re.IGNORECASE,
    ),

}
NEGATED_DIRECTION_PATTERN = re.compile(
    r"\b(?:(?:did|does|do|is|are|was|were|has|have|had)\s+not|"
    r"(?:did|does|do|is|are|was|were|has|have|had)n['’]t)\s+"
    r"(?:\w+\s+){0,2}(?:affect\w*|increas\w*|decreas\w*|improv\w*|worsen\w*|"
    r"intensif\w*|escalat\w*|deteriorat\w*|stabili[sz]\w*|declin\w*|"
    r"fall\w*|fell|rising?|rose|stable)\b",
    re.IGNORECASE,
)

CURRENT_FCV_SCOPE_PATTERN = re.compile(
    r"\b(?:nationwide|countrywide|across (?:all|every|the country))\b",
    re.IGNORECASE,
)

MODAL_CLAUSE_PATTERN = re.compile(
    r"\b(?:could|may|might|can)\b.*?(?:\band\b\s*|"
    r"(?=\b(?:because|but|while|whereas|although)\b|[.!?;,]|$))",
    re.IGNORECASE,
)

@dataclass(frozen=True)
class ValidationIssue:
    code: ValidationIssueCode
    message: str
    severity: Literal["fatal", "advisory"] = "fatal"


ValidationIssueCode = Literal[
    "incomplete_reproducibility_metadata",
    "diagnostic_date_conflict",
    "limited_mode_overclaim",
    "unknown_priority_area",
    "unknown_evidence",
    "invalid_revision_summary_title",
    "unknown_assessment_evidence",
    "missing_rra_driver_assessment",
    "incomplete_strategy_assessment",
    "incomplete_core_findings",
    "stage_overreach",
    "stage_length_overreach",
    "withheld_drafting",
    "missing_comment_reference",
    "missing_current_context_support",
    "missing_registry_support",
    "raw_evidence_id_in_narrative",
    "unknown_institutional_referral",
    "incomplete_coverage_absence_claim",
    "prohibited_policy_language",
    "readout_overview_repeats_overall_read",
]


_SENTENCE_SPLIT = re.compile(r"(?:\r?\n)+|(?<=[.!?])\s+")


def _normalized_sentences(text: str) -> set[str]:
    sentences = set()
    for raw in _SENTENCE_SPLIT.split(text or ""):
        normalized = " ".join(re.sub(r"[^\w\s]", " ", raw.casefold()).split())
        if normalized:
            sentences.add(normalized)
    return sentences


def readout_overview_repeats(result: ReviewResult) -> bool:
    """True when a readout_overview sentence copies an overall_read sentence."""
    overview = getattr(result, "readout_overview", "") or ""
    if not overview.strip():
        return False
    return bool(_normalized_sentences(overview) & _normalized_sentences(result.overall_read))


def validate_reproducibility_metadata(
    metadata: RunMetadata,
) -> tuple[ValidationIssue, ...]:
    def is_sha256(value: str) -> bool:
        return len(value) == 64 and all(character in "0123456789abcdef" for character in value)

    invalid: list[str] = []
    source_scan_at = metadata.source_scan_at
    if (
        source_scan_at is None
        or source_scan_at.tzinfo is None
        or source_scan_at.utcoffset() is None
    ):
        invalid.append("source_scan_at")
    if not metadata.document_fingerprints or any(
        not is_sha256(value) for value in metadata.document_fingerprints.values()
    ):
        invalid.append("document_fingerprints")
    if not is_sha256(metadata.registry_bundle_hash):
        invalid.append("registry_bundle_hash")
    if not is_sha256(metadata.guidance_hash):
        invalid.append("guidance_hash")
    if not metadata.prompt_hashes or any(
        not is_sha256(value) for value in metadata.prompt_hashes.values()
    ):
        invalid.append("prompt_hashes")
    if not invalid:
        return ()
    return (
        ValidationIssue(
            "incomplete_reproducibility_metadata",
            f"Missing or invalid reproducibility fields: {', '.join(invalid)}",
        ),
    )


def result_text(result: ReviewResult) -> str:
    """Return every user-facing review field that can carry a policy claim."""
    parts = [result.overall_read, result.alignment_readout, result.strategy_readout]
    parts.extend(summary.title for summary in result.revision_summary)
    for assessment in result.rra_driver_assessments:
        parts.extend(
            (
                assessment.driver,
                assessment.cpf_response,
                assessment.delivery_mechanism,
                assessment.result_or_indicator,
                assessment.remaining_gap,
            )
        )
    parts.extend(assessment.assessment for assessment in result.fcv_strategy_assessments)
    parts.extend(finding.assessment for finding in result.core_findings)
    parts.extend(finding.summary for finding in result.core_findings)
    if result.proposed_context_framing is not None:
        parts.append(result.proposed_context_framing.rationale)
    if result.corporate_checkpoints is not None:
        parts.extend(
            (
                result.corporate_checkpoints.ida21_fcv_policy_commitment.note,
                result.corporate_checkpoints.fcv_envelope_alignment.note,
            )
        )
    for note in result.cmu_downstream_notes:
        parts.extend((note.title, note.note))
    if result.section_segues is not None:
        parts.extend(
            (
                result.section_segues.rra_and_strategy,
                result.section_segues.corporate_checkpoints,
                result.section_segues.core_questions,
                result.section_segues.priority_measures,
                result.section_segues.cmu_downstream,
            )
        )
    for priority_area in result.priority_areas:
        parts.extend(
            (
                priority_area.heading,
                priority_area.assessment,
                priority_area.why_it_matters,
                priority_area.recommended_action,
                priority_area.readout_summary,
                priority_area.illustrative_wording,
            )
        )
        if priority_area.comment_reference is not None:
            parts.append(priority_area.comment_reference)
    parts.append(result.readout_overview)
    if result.before_review is not None:
        parts.extend((result.before_review.for_review, result.before_review.after_approval))
    parts.append(result.review_close)
    parts.extend(result.limitations)
    parts.append(result.document_coverage.coverage_note)
    return "\n".join(parts)


def assert_no_unsupported_policy_claims(text: str, prohibited_terms: set[str]) -> None:
    lowered = text.casefold()
    if any(re.search(pattern, lowered) for pattern in DETERMINATION_PATTERNS):
        raise ValueError("Unsupported policy or determination language.")
    if any(term.casefold() in lowered for term in prohibited_terms):
        raise ValueError("Unsupported policy or determination language.")


def matched_prohibited_policy_phrases(
    text: str,
    prohibited_terms: set[str],
) -> tuple[str, ...]:
    """Return only forbidden phrases present in model-authored review text."""
    lowered = text.casefold()
    matches = [
        match.group(0)
        for pattern in DETERMINATION_PATTERNS
        for match in re.finditer(pattern, lowered)
    ]
    matches.extend(
        term.casefold()
        for term in sorted(prohibited_terms, key=str.casefold)
        if term.casefold() in lowered
    )
    return tuple(dict.fromkeys(matches))


# Only explicit publication-date constructions are checked. Event dates elsewhere
# in a diagnostic's narrative are not publication dates.
_DIAGNOSTIC_NAME = r"(?:rra|risk\s+(?:and|&)\s+resilience\s+assessment|diagnostic)"
_DATE_MONTHS = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)
_DATE_MONTH_PATTERN = "(?:" + "|".join(_DATE_MONTHS) + ")"
_PUBLICATION_DATE = (
    rf"(?:(?:\d{{1,2}}\s+)?{_DATE_MONTH_PATTERN}\s+(?:\d{{1,2}},?\s+)?"
    r"(?:19|20)\d{2}|(?:19|20)\d{2}(?:-\d{2}(?:-\d{2})?)?)"
)
_DIAGNOSTIC_DATE_PATTERNS = (
    re.compile(rf"\b(?P<date>{_PUBLICATION_DATE})\s+{_DIAGNOSTIC_NAME}\b", re.I),
    re.compile(
        rf"\b{_DIAGNOSTIC_NAME}\b(?:['\u2019]s)?"
        r"(?:\s*[(,:-]\s*|\s+(?:(?:was|is)\s+)?"
        r"(?:dated|published|issued|released|completed|finalized|from|of)"
        r"(?:\s+in)?\s+|\s+)"
        rf"(?P<date>{_PUBLICATION_DATE})\b", re.I,
    ),
)


def _authored_diagnostic_date(match: re.Match) -> tuple[int, int | None, bool]:
    authored = match.group("date").casefold()
    year = int(re.search(r"(?:19|20)\d{2}", authored).group())
    month = next((i for i, name in enumerate(_DATE_MONTHS, 1) if name in authored), None)
    iso_month = re.search(r"\d{4}-(\d{2})", authored)
    if iso_month:
        month = int(iso_month.group(1))
    # Our extractor establishes a month, not an exact calendar day.
    has_day = bool(
        re.search(
            r"\b\d{1,2}\s+[a-z]|[a-z]\s+\d{1,2},?\s+\d{4}|\d{4}-\d{2}-\d{2}",
            authored,
        )
    )
    return year, month, has_day


def attested_diagnostic_dates(texts: Iterable[str]) -> frozenset[tuple[int, int | None]]:
    """Diagnostic dates stated verbatim in supplied documents, such as an earlier RRA.

    A CPF or PLR may cite a previous RRA ("the 2017 RRA") alongside the uploaded one.
    Those dates are attested by the source text and are not conflicts.
    """
    dates: set[tuple[int, int | None]] = set()
    for text in texts:
        normalized = " ".join(text.split())
        for pattern in _DIAGNOSTIC_DATE_PATTERNS:
            for match in pattern.finditer(normalized):
                year, month, _has_day = _authored_diagnostic_date(match)
                dates.add((year, month))
    return frozenset(dates)


def has_diagnostic_date_conflict(
    text: str,
    provenance: DiagnosticProvenance | None,
    attested: frozenset[tuple[int, int | None]] = frozenset(),
) -> bool:
    if provenance is None:  # Existing stored reviews predate provenance capture.
        return False
    expected = provenance.publication_date
    lines = text.splitlines()
    for pattern in _DIAGNOSTIC_DATE_PATTERNS:
        matches = (match for line in lines for match in pattern.finditer(line))
        for match in matches:
            year, month, has_day = _authored_diagnostic_date(match)
            if has_day:
                return True
            if expected is not None and year == expected.year and (
                month is None or month == expected.month
            ):
                continue
            if any(
                attested_year == year
                and (attested_month is None or month is None or attested_month == month)
                for attested_year, attested_month in attested
            ):
                continue
            return True
    return False


def _verbatim_document_texts(evidence: Mapping[str, EvidenceItem] | None) -> Iterable[str]:
    for item in (evidence or {}).values():
        if item.evidence_type == "document_fact" and not (
            item.locator is not None and item.locator.is_paraphrase
        ):
            yield item.text


def _append_diagnostic_date_issue(
    issues: list[ValidationIssue],
    result: ReviewResult,
    attested: frozenset[tuple[int, int | None]] = frozenset(),
) -> None:
    if has_diagnostic_date_conflict(
        result_text(result), result.metadata.diagnostic_provenance, attested
    ):
        issues.append(ValidationIssue(
            "diagnostic_date_conflict",
            "Use only the application-owned diagnostic publication month; "
            "omit the diagnostic date when it is unestablished. "
            "Do not invent day precision or change dates of reported events.",
        ))


def has_limited_mode_overclaim(text: str) -> bool:
    """Ignore explicit abstentions, while retaining separate alignment claims."""
    for abstention in LIMITED_MODE_ABSTENTION_PATTERN.finditer(text):
        # Do not let an abstention hide a rating in the immediately next sentence.
        # Newlines separate fields in the validator's combined narrative.
        remainder = text[abstention.end():].split("\n", maxsplit=1)[0]
        sentences = re.split(r"[.!?]", remainder, maxsplit=2)[:2]
        if any(LIMITED_MODE_ANAPHORIC_CLAIM_PATTERN.search(part) for part in sentences):
            return True
    return bool(LIMITED_MODE_ALIGNMENT_PATTERN.search(
        LIMITED_MODE_ABSTENTION_PATTERN.sub("", text)
    ))


def validate_review(
    result: ReviewResult,
    *,
    evidence_ids: set[str],
    prohibited_terms: set[str],
    evidence: Mapping[str, EvidenceItem] | None = None,
    incomplete_document_roles: set[DocumentRole] | frozenset[DocumentRole] = frozenset(),
    registry_entry_ids: set[str] | None = None,
) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    text = result_text(result)
    if result.metadata.schema_version.startswith("2.") and tuple(
        finding.question for finding in result.core_findings
    ) != tuple(CoreQuestion):
        issues.append(ValidationIssue(
            "incomplete_core_findings", "Include each of the four core questions once, in order."
        ))
    if readout_overview_repeats(result):
        # Advisory, like the length checks: a copied sentence weakens the readout
        # but is not an evidence or guardrail failure.
        issues.append(ValidationIssue(
            "readout_overview_repeats_overall_read",
            "readout_overview repeats a sentence from overall_read word for word.",
            severity="advisory",
        ))
    priority_ids = {area.priority_area_id for area in result.priority_areas}
    for finding in result.core_findings:
        if result.metadata.schema_version == "2.1.0" and not finding.summary.strip():
            issues.append(ValidationIssue(
                "incomplete_core_findings",
                "Each core finding requires a concise evidence-grounded summary.",
            ))
        _append_unknown_evidence_issue(
            issues, finding.question.value, finding.evidence_ids, evidence_ids,
            issue_code="unknown_assessment_evidence",
        )
        issues.extend(validate_current_context_support(
            label=finding.question.value, heading=finding.question.value,
            assertion_texts=(finding.assessment, finding.summary),
            evidence_ids=finding.evidence_ids,
            evidence=evidence or {},
        ))
        for prose in (finding.assessment, finding.summary):
            for unit in re.split(r"(?:\r?\n)+|(?<=[.!?])\s+", prose):
                issues.extend(issue for issue in validate_stage_behavior(
                    result.metadata.review_stage, unit,
                ) if issue.severity != "advisory")
        if set(finding.priority_area_ids) - priority_ids:
            issues.append(ValidationIssue(
                "unknown_priority_area", "A core finding links an unknown priority."
            ))
    if result.proposed_context_framing is not None:
        _append_unknown_evidence_issue(
            issues, "context_framing", result.proposed_context_framing.evidence_ids,
            evidence_ids, issue_code="unknown_assessment_evidence",
        )
    if result.corporate_checkpoints is not None:
        _append_unknown_evidence_issue(
            issues,
            "corporate_checkpoint_ida21_fcv_policy_commitment",
            result.corporate_checkpoints.ida21_fcv_policy_commitment.evidence_ids,
            evidence_ids,
            issue_code="unknown_assessment_evidence",
        )
        _append_unknown_evidence_issue(
            issues,
            "corporate_checkpoint_fcv_envelope_alignment",
            result.corporate_checkpoints.fcv_envelope_alignment.evidence_ids,
            evidence_ids,
            issue_code="unknown_assessment_evidence",
        )
    for index, note in enumerate(result.cmu_downstream_notes, start=1):
        _append_unknown_evidence_issue(
            issues,
            f"cmu_downstream_note_{index}",
            note.evidence_ids,
            evidence_ids,
            issue_code="unknown_assessment_evidence",
        )
    _append_diagnostic_date_issue(
        issues, result, attested_diagnostic_dates(_verbatim_document_texts(evidence))
    )
    _append_raw_evidence_id_issue(issues, text, evidence_ids)
    if registry_entry_ids is not None:
        _append_unknown_institutional_referral_issue(
            issues,
            result.institutional_referral_ids,
            registry_entry_ids,
        )
    incomplete_optional_roles = frozenset(incomplete_document_roles) & {
        DocumentRole.PACKAGE,
        DocumentRole.CONTEXT,
    }

    if result.metadata.diagnostic_mode == DiagnosticMode.LIMITED_FRAMING:
        if has_limited_mode_overclaim(text):
            issues.append(
                ValidationIssue(
                    "limited_mode_overclaim",
                    "Limited mode must not claim RRA alignment.",
                )
            )

    if (
        result.metadata.diagnostic_mode == DiagnosticMode.RRA_ALIGNMENT
        and not result.rra_driver_assessments
    ):
        issues.append(
            ValidationIssue(
                "missing_rra_driver_assessment",
                "RRA alignment mode requires at least one RRA driver assessment.",
            )
        )

    shift_counts = Counter(
        assessment.strategic_shift
        for assessment in result.fcv_strategy_assessments
    )
    missing_shifts = [
        shift.value for shift in FCVStrategicShift if shift_counts[shift] == 0
    ]
    duplicate_shifts = [
        shift.value for shift in FCVStrategicShift if shift_counts[shift] > 1
    ]
    if missing_shifts or duplicate_shifts:
        issues.append(
            ValidationIssue(
                "incomplete_strategy_assessment",
                "FCV Strategy assessment requires each strategic shift exactly once; "
                f"missing={missing_shifts}, duplicate={duplicate_shifts}.",
            )
        )

    for assessment in result.rra_driver_assessments:
        _append_unknown_evidence_issue(
            issues,
            assessment.assessment_id,
            assessment.evidence_ids,
            evidence_ids,
            issue_code="unknown_assessment_evidence",
        )
        _append_incomplete_coverage_absence_issue(
            issues,
            assessment.assessment_id,
            assessment.status,
            incomplete_optional_roles,
        )

    for assessment in result.fcv_strategy_assessments:
        _append_unknown_evidence_issue(
            issues,
            assessment.assessment_id,
            assessment.evidence_ids,
            evidence_ids,
            issue_code="unknown_assessment_evidence",
        )
        _append_incomplete_coverage_absence_issue(
            issues,
            assessment.assessment_id,
            assessment.status,
            incomplete_optional_roles,
        )
        if assessment.status is not AssessmentStatus.NOT_ASSESSABLE:
            required_registry_id = STRATEGY_REGISTRY_EVIDENCE_IDS[
                assessment.strategic_shift
            ]
            if required_registry_id not in set(assessment.evidence_ids) & evidence_ids:
                issues.append(
                    ValidationIssue(
                        "incomplete_strategy_assessment",
                        f"{assessment.assessment_id} requires shift-specific FCV Strategy "
                        f"registry evidence: {required_registry_id}.",
                    )
                )

    priority_area_counts = Counter(
        priority_area.priority_area_id for priority_area in result.priority_areas
    )
    duplicate_priority_area_ids = sorted(
        area_id for area_id, count in priority_area_counts.items() if count > 1
    )
    if duplicate_priority_area_ids:
        issues.append(
            ValidationIssue(
                "unknown_priority_area",
                f"Duplicate priority area IDs: {duplicate_priority_area_ids}",
            )
        )

    summary_link_counts = Counter(
        summary.priority_area_id for summary in result.revision_summary
    )
    duplicate_summary_links = sorted(
        area_id for area_id, count in summary_link_counts.items() if count > 1
    )
    if duplicate_summary_links:
        issues.append(
            ValidationIssue(
                "unknown_priority_area",
                f"Duplicate revision summary linkages: {duplicate_summary_links}",
            )
        )

    summary_priority_area_ids = tuple(
        summary.priority_area_id for summary in result.revision_summary
    )
    priority_area_ids = tuple(
        priority_area.priority_area_id for priority_area in result.priority_areas
    )
    if summary_priority_area_ids != priority_area_ids:
        issues.append(
            ValidationIssue(
                "unknown_priority_area",
                "revision_summary priority_area_id order must exactly match "
                "priority_areas order.",
            )
        )

    for summary in result.revision_summary:
        if priority_area_counts.get(summary.priority_area_id, 0) != 1:
            issues.append(
                ValidationIssue(
                    "unknown_priority_area",
                    f"Revision summary title cites priority area that does not resolve uniquely: "
                    f"{summary.priority_area_id}",
                )
            )
        _append_invalid_summary_title_issue(issues, summary, evidence_ids)

    for priority_area in result.priority_areas:
        _append_unknown_evidence_issue(
            issues,
            priority_area.priority_area_id,
            priority_area.evidence_ids,
            evidence_ids,
        )
        issues.extend(validate_current_context_support(
            label=priority_area.priority_area_id, heading=priority_area.heading,
            assertion_texts=(
                priority_area.assessment, priority_area.why_it_matters,
                priority_area.recommended_action,
            ),
            evidence_ids=priority_area.evidence_ids, evidence=evidence or {},
        ))
        _append_missing_registry_issue(
            issues,
            priority_area.priority_area_id,
            priority_area,
            evidence_ids,
        )
        issues.extend(
            validate_stage_behavior(
                result.metadata.review_stage,
                priority_area.recommended_action,
                priority_area.recommendation_scale,
                priority_area_id=priority_area.priority_area_id,
            )
        )
        if priority_area.sensitivity.value == "withhold":
            issues.append(
                ValidationIssue(
                    "withheld_drafting",
                    f"{priority_area.priority_area_id} cannot be ready-to-paste.",
                )
            )
        if result.metadata.review_stage == "response_to_comments" and not (
            priority_area.comment_reference and priority_area.comment_reference.strip()
        ):
            issues.append(
                ValidationIssue(
                    "missing_comment_reference",
                    f"{priority_area.priority_area_id} requires a comment reference.",
                )
            )

    try:
        assert_no_unsupported_policy_claims(text, prohibited_terms)
    except ValueError as exc:
        issues.append(ValidationIssue("prohibited_policy_language", str(exc)))

    return tuple(issues)


def _append_raw_evidence_id_issue(
    issues: list[ValidationIssue], text: str, evidence_ids: set[str]
) -> None:
    raw_ids = sorted(
        evidence_id
        for evidence_id in evidence_ids
        if evidence_id
        and (
            re.search(r"[-_]\d", evidence_id)
            or evidence_id.casefold().startswith("correction-")
        )
        and re.search(
            rf"(?<![A-Za-z0-9_-]){re.escape(evidence_id)}(?![A-Za-z0-9_-])",
            text,
            re.IGNORECASE,
        )
    )
    if raw_ids:
        issues.append(
            ValidationIssue(
                "raw_evidence_id_in_narrative",
                f"User-facing narrative must not include raw evidence IDs: {raw_ids}.",
            )
        )


def _append_unknown_institutional_referral_issue(
    issues: list[ValidationIssue],
    cited_ids: tuple[str, ...],
    registry_entry_ids: set[str],
) -> None:
    unknown = sorted(set(cited_ids) - registry_entry_ids)
    if unknown:
        issues.append(
            ValidationIssue(
                "unknown_institutional_referral",
                f"institutional_referral_ids cite unknown registry entries: {unknown}",
            )
        )


def _append_incomplete_coverage_absence_issue(
    issues: list[ValidationIssue],
    item_id: str,
    status: AssessmentStatus,
    incomplete_optional_roles: frozenset[DocumentRole],
) -> None:
    if status is not AssessmentStatus.NOT_EVIDENCED or not incomplete_optional_roles:
        return
    role_names = ", ".join(
        role.value
        for role in sorted(incomplete_optional_roles, key=lambda item: item.value)
    )
    issues.append(
        ValidationIssue(
            "incomplete_coverage_absence_claim",
            f"{item_id} is marked not_evidenced while optional {role_names} coverage "
            "is incomplete; use not_assessable, or partially_aligned when supplied "
            "evidence shows relevant but scattered or weakly operationalized content.",
        )
    )


def has_current_context_assertion(text: str) -> bool:
    return any(_asserted_topic_directions(text, topic) for topic in _current_fcv_topics(text))


def validate_current_context_support(
    *,
    label: str,
    heading: str,
    assertion_texts: tuple[str, ...],
    evidence_ids: tuple[str, ...],
    evidence: Mapping[str, EvidenceItem],
    evidence_pool: bool = False,
) -> tuple[ValidationIssue, ...]:
    current_items = [
        evidence[evidence_id]
        for evidence_id in evidence_ids
        if evidence_id in evidence
        and evidence[evidence_id].evidence_type == "current_context"
    ]
    asserted_texts = tuple(
        text
        for text in assertion_texts
        if has_current_context_assertion(text)
    )
    asserted_topics = {
        topic
        for text in asserted_texts
        for topic in _current_fcv_topics(text)
        if _asserted_topic_directions(text, topic)
    }
    if not current_items and not asserted_topics:
        return ()

    priority_text = " ".join((heading, *assertion_texts[:2]))
    priority_topics = asserted_topics or _current_fcv_topics(priority_text)
    assertion_scope = " ".join(asserted_texts) or priority_text
    priority_countries = _mentioned_countries(assertion_scope)
    priority_scope = _has_countrywide_scope(assertion_scope)
    covered_topics: set[str] = set()
    unsupported = []
    for item in current_items:
        evidence_text = item.supporting_quote or ""
        if not (
            item.source_title
            and item.source_publisher
            and item.source_date is not None
            and item.source_url
            and evidence_text
        ):
            unsupported.append(item.evidence_id)
            continue
        evidence_topics = _current_fcv_topics(evidence_text)
        shared_topics = priority_topics & evidence_topics
        if not priority_topics or not shared_topics:
            unsupported.append(item.evidence_id)
            continue
        evidence_countries = _mentioned_countries(evidence_text)
        if (
            priority_countries
            and not priority_countries.issubset(evidence_countries)
        ):
            unsupported.append(item.evidence_id)
            continue
        if priority_scope and not _has_countrywide_scope(evidence_text):
            unsupported.append(item.evidence_id)
            continue
        supported_topics = {
            topic
            for topic in shared_topics
            if not (priority_directions := {
                direction for text in assertion_texts
                for direction in _asserted_topic_directions(text, topic)
            })
            or (
                (evidence_directions := _asserted_topic_directions(evidence_text, topic))
                and not evidence_directions.isdisjoint(priority_directions)
            )
        }
        if not supported_topics:
            unsupported.append(item.evidence_id)
            continue
        covered_topics.update(supported_topics)
    if (
        not current_items
        or (unsupported and not evidence_pool)
        or not priority_topics.issubset(covered_topics)
    ):
        return (
            ValidationIssue(
                "missing_current_context_support",
                f"{label} cites current-context evidence that "
                f"does not substantively support its present-day FCV claim: {unsupported}.",
                severity="advisory",
            ),
        )
    return ()


def _current_fcv_topics(text: str) -> set[str]:
    return {
        name
        for name, pattern in CURRENT_FCV_TOPIC_PATTERNS.items()
        if pattern.search(text)
    }


def _current_fcv_directions(text: str) -> set[str]:
    unnegated = NEGATED_DIRECTION_PATTERN.sub("", text)
    return {
        name
        for name, pattern in CURRENT_FCV_DIRECTION_PATTERNS.items()
        if pattern.search(unnegated)
    }


def _topic_directions(text: str, topic: str) -> set[str]:
    pattern = CURRENT_FCV_TOPIC_PATTERNS[topic]
    return {
        direction
        for sentence in re.split(
            r"[.!?;,]|\b(?:and|because|while|whereas|but|although)\b", text, flags=re.IGNORECASE
        )
        if pattern.search(sentence)
        for direction in _current_fcv_directions(sentence)
    }


def _asserted_topic_directions(text: str, topic: str) -> set[str]:
    unmodal = MODAL_CLAUSE_PATTERN.sub("", text)
    return _topic_directions(unmodal, topic)


def _has_countrywide_scope(text: str) -> bool:
    if CURRENT_FCV_SCOPE_PATTERN.search(text):
        return True
    normalized = " ".join(text.casefold().split())
    return any(
        re.search(
            rf"\b(?:(?:across|throughout|all over)\s+(?:the\s+)?{re.escape(marker)}|"
            rf"everywhere\s+in\s+(?:the\s+)?{re.escape(marker)}|in\s+every\s+"
            rf"(?:region|part|area)\s+of\s+(?:the\s+)?{re.escape(marker)})\b",
            normalized,
        )
        for canonical, aliases in COUNTRY_ALIASES.items()
        for name in (canonical, *aliases)
        if (marker := " ".join(name.casefold().split()))
    )


def _mentioned_countries(text: str) -> set[str]:
    normalized = " ".join(text.casefold().split())
    markers = sorted(
        (
            (" ".join(name.casefold().split()), canonical)
            for canonical, aliases in COUNTRY_ALIASES.items()
            for name in (canonical, *aliases)
            if name.strip()
        ),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    occupied: list[tuple[int, int]] = []
    mentioned: set[str] = set()
    for marker, canonical in markers:
        for match in re.finditer(rf"\b{re.escape(marker)}\b", normalized):
            span = match.span()
            if any(span[0] < end and start < span[1] for start, end in occupied):
                continue
            occupied.append(span)
            mentioned.add(canonical)
    return mentioned


def _append_unknown_evidence_issue(
    issues: list[ValidationIssue],
    item_id: str,
    cited_ids: tuple[str, ...],
    evidence_ids: set[str],
    *,
    issue_code: ValidationIssueCode = "unknown_evidence",
) -> None:
    unknown = sorted(set(cited_ids) - evidence_ids)
    if unknown:
        issues.append(
            ValidationIssue(
                issue_code,
                f"{item_id} cites unknown evidence: {unknown}",
            )
        )


def _append_invalid_summary_title_issue(
    issues: list[ValidationIssue],
    summary,
    evidence_ids: set[str],
) -> None:
    title = summary.title.casefold()
    raw_ids = sorted(
        evidence_id
        for evidence_id in evidence_ids
        if (
            evidence_id
            and re.search(r"[-_]\d", evidence_id)
            and evidence_id.casefold() in title
        )
    )
    if raw_ids:
        message = (
            f"{summary.priority_area_id} revision summary title must not include raw "
            f"evidence IDs: {raw_ids}."
        )
    elif SUMMARY_TITLE_LOCATOR_PATTERN.search(summary.title):
        message = (
            f"{summary.priority_area_id} revision summary title must not include "
            "page, section, or paragraph locators."
        )
    elif SUMMARY_TITLE_DRAFTING_INSTRUCTION_PATTERN.search(summary.title):
        message = (
            f"{summary.priority_area_id} revision summary title must be thematic, "
            "not a sentence-count or section-placement instruction."
        )
    else:
        return
    issues.append(ValidationIssue("invalid_revision_summary_title", message))


def _has_finalization_binding_overreach(action: str) -> bool:
    if FINALIZATION_PRESCRIPTIVE_OPENING_PATTERN.match(action) is None:
        return False
    return any(pattern.search(action) for pattern in FINALIZATION_CONTENT_PATTERNS)


def validate_stage_behavior(
    review_stage: str,
    action: str,
    recommendation_scale: RecommendationScale | None = None,
    *,
    priority_area_id: str | None = None,
) -> tuple[ValidationIssue, ...]:
    profile = STAGE_PROFILES.get(review_stage)
    issues: list[ValidationIssue] = []
    if profile is not None and recommendation_scale not in (None, *profile.allowed_scales):
        issues.append(
            ValidationIssue(
                "stage_overreach",
                f"{recommendation_scale.value} is not allowed at {review_stage} stage.",
            )
        )
    if profile is not None and len(action.split()) > profile.max_immediate_insertion_words:
        word_count = len(action.split())
        target = priority_area_id or "Priority area"
        issues.append(
            ValidationIssue(
                "stage_length_overreach",
                f"{target} recommended_action has {word_count} whitespace-separated words; "
                f"{review_stage} allows at most {profile.max_immediate_insertion_words}.",
                severity="advisory",
            )
        )
    if review_stage == "finalization" and any(
        term in action.casefold() for term in FINALIZATION_OVERREACH_TERMS
    ):
        issues.append(
            ValidationIssue(
                "stage_overreach",
                "Finalization permits targeted edits, not wholesale redesign.",
            )
        )
    if review_stage == "finalization" and _has_finalization_binding_overreach(
        action
    ):
        issues.append(
            ValidationIssue(
                "stage_overreach",
                "Finalization actions must stay within existing commitments and architecture.",
            )
        )
    return tuple(issues)


def _append_missing_registry_issue(
    issues: list[ValidationIssue],
    item_id: str,
    priority_area,
    evidence_ids: set[str],
) -> None:
    authored_text = " ".join(
        (
            priority_area.heading,
            priority_area.assessment,
            priority_area.why_it_matters,
            priority_area.recommended_action,
        )
    ).casefold()
    if not ("fcv strategy" in authored_text or "strategy pillar" in authored_text):
        return
    available_registry_ids = {
        evidence_id for evidence_id in evidence_ids if evidence_id.startswith("registry-")
    }
    if available_registry_ids.isdisjoint(priority_area.evidence_ids):
        issues.append(
            ValidationIssue(
                "missing_registry_support",
                f"{item_id} makes an FCV Strategy or Strategy pillar claim without "
                "registry-language evidence.",
            )
        )

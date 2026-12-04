from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping

from pydantic import ValidationError

from .contracts import (
    AssessmentConfidence,
    AssessmentStatus,
    ContextFraming,
    DiagnosticMode,
    DocumentCoverage,
    DocumentRole,
    EvidenceItem,
    EvidencePack,
    FCVStrategicShift,
    FCVStrategyAssessment,
    ReviewDraft,
    ReviewResult,
)
from .extraction import PackageCoverageUnavailable
from .model_gateway import ModelGateway
from .review_profiles import DETAIL_PROFILES, STAGE_PROFILES
from .validators import has_diagnostic_date_conflict, has_limited_mode_overclaim

# "missing_current_context_support" is intentionally excluded: it is raised with
# severity="advisory" and is therefore filtered out by the orchestrator before repair
# is ever called.  Advisory issues are surfaced to the caller via "advisory_notice"
# events; they never reach _validate_repair_issues().
REPAIRABLE_ISSUE_CODES: frozenset[str] = frozenset(
    {
        "limited_mode_overclaim",
        "diagnostic_date_conflict",
        "unknown_priority_area",
        "unknown_evidence",
        "raw_evidence_id_in_narrative",
        "unknown_institutional_referral",
        "unknown_assessment_evidence",
        "missing_rra_driver_assessment",
        "incomplete_strategy_assessment",
        "incomplete_core_findings",
        "missing_registry_support",
        "stage_overreach",
        "stage_length_overreach",
        "missing_comment_reference",
        "prohibited_policy_language",
        "withheld_drafting",
        "invalid_revision_summary_title",
        "incomplete_coverage_absence_claim",
        # Advisory like stage_length_overreach: listed so a repair that runs for
        # another reason may also correct it, but it never triggers or fails a run.
        "readout_overview_repeats_overall_read",
    }
)


def _schema_property_names(schema: object) -> frozenset[str]:
    names = set()
    pending = [schema]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            properties = node.get("properties")
            if isinstance(properties, dict):
                names.update(str(name) for name in properties)
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
    return frozenset(names)


_REVIEW_DRAFT_SCHEMA_FIELDS = _schema_property_names(ReviewDraft.model_json_schema())
_MAX_SCHEMA_RETRY_ISSUES = 25
_MAX_SCHEMA_LOCATION_DEPTH = 8
_SAFE_MODEL_VALIDATION_TYPES = {
    "gap_locus is required for partially_aligned and not_evidenced assessments.": (
        "gap_locus_required"
    ),
    "evidence_ids must contain at least one identifier unless status is not_assessable.": (
        "assessment_evidence_required"
    ),
    "Document evidence requires page, heading, or element.": "document_coordinate_required",
}
# Conservative estimate (characters / 3) against the review model's 1M-token context,
# leaving room for the system prompt and up to 64,000 output tokens.
REVIEW_MAX_ESTIMATED_INPUT_TOKENS = 800_000


def _estimated_input_tokens(payload: dict) -> int:
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return (max(len(serialized), len(serialized.encode("utf-8"))) + 2) // 3


def _safe_schema_issues(error: ValidationError) -> list[dict[str, object]]:
    issues = []
    for item in error.errors(
        include_url=False,
        include_context=True,
        include_input=False,
    )[:_MAX_SCHEMA_RETRY_ISSUES]:
        location = []
        for part in item.get("loc", ())[:_MAX_SCHEMA_LOCATION_DEPTH]:
            if type(part) is int and 0 <= part <= 9999:
                location.append(part)
            elif isinstance(part, str) and part in _REVIEW_DRAFT_SCHEMA_FIELDS:
                location.append(part)
            else:
                location.append("unrecognized_field")
        issue_type = str(item.get("type", "validation_error"))
        if issue_type == "value_error":
            context = item.get("ctx")
            context_error = context.get("error") if isinstance(context, dict) else None
            if (
                type(context_error) is ValueError
                and len(context_error.args) == 1
                and isinstance(context_error.args[0], str)
            ):
                issue_type = _SAFE_MODEL_VALIDATION_TYPES.get(context_error.args[0], issue_type)
        if not re.fullmatch(r"[a-z0-9_]{1,64}", issue_type):
            issue_type = "validation_error"
        issues.append({"loc": location, "type": issue_type})
    return issues


class ReviewSchemaUnavailable(RuntimeError):
    """A terminal review-schema failure with content-free diagnostics."""

    failure_code = "review_schema_invalid"

    def __init__(
        self,
        initial_error: ValidationError,
        retry_error: ValidationError,
    ) -> None:
        self.safe_diagnostics = {
            "attempts": [
                {
                    "attempt": attempt,
                    "issue_count": error.error_count(),
                    "issues": _safe_schema_issues(error),
                }
                for attempt, error in ((1, initial_error), (2, retry_error))
            ]
        }
        super().__init__("Review output failed schema validation after one retry.")


def _validate_repair_issues(issues: list[dict]) -> None:
    for index, issue in enumerate(issues):
        if not isinstance(issue, dict):
            raise ValueError(f"Repair issue at index {index} must be a dictionary.")
        if "code" not in issue:
            raise ValueError(f"Repair issue at index {index} has missing code.")
        code = issue["code"]
        if not isinstance(code, str):
            raise ValueError(f"Repair issue at index {index} must have a string code.")
        if code not in REPAIRABLE_ISSUE_CODES:
            raise ValueError(f"Repair issue has unknown code: {code}")


def _serialize_stage_profile(profile) -> dict[str, object]:
    return {
        "instruction": profile.instruction,
        "allowed_scales": [scale.value for scale in profile.allowed_scales],
        "max_immediate_insertion_words": profile.max_immediate_insertion_words,
    }


def _serialize_detail_profile(profile) -> dict[str, object]:
    return {
        "target_pages": profile.target_pages,
        "priority_area_range": list(profile.priority_area_range),
    }


def _scrub_raw_evidence_ids_from_narrative(
    draft: ReviewDraft,
    evidence_ids: set[str],
) -> ReviewDraft:
    raw_ids = sorted(
        (
            evidence_id
            for evidence_id in evidence_ids
            if evidence_id
            and (
                re.search(r"[-_]\d", evidence_id)
                or evidence_id.casefold().startswith("correction-")
            )
        ),
        key=len,
        reverse=True,
    )
    if not raw_ids:
        return draft
    pattern = re.compile(
        rf"(?<![A-Za-z0-9_-])(?:{'|'.join(re.escape(item) for item in raw_ids)})(?![A-Za-z0-9_-])",
        re.IGNORECASE,
    )

    def scrub(text: str) -> str:
        return pattern.sub("the cited evidence", text)

    return draft.model_copy(
        update={
            "overall_read": scrub(draft.overall_read),
            "alignment_readout": scrub(draft.alignment_readout),
            "strategy_readout": scrub(draft.strategy_readout),
            "core_findings": tuple(
                item.model_copy(update={"assessment": scrub(item.assessment)})
                for item in draft.core_findings
            ),
            "proposed_context_framing": (
                draft.proposed_context_framing.model_copy(update={
                    "rationale": scrub(draft.proposed_context_framing.rationale)
                }) if draft.proposed_context_framing is not None else None
            ),
            "corporate_checkpoints": (
                draft.corporate_checkpoints.model_copy(
                    update={
                        "ida21_fcv_policy_commitment": (
                            draft.corporate_checkpoints.ida21_fcv_policy_commitment.model_copy(
                                update={
                                    "note": scrub(
                                        draft.corporate_checkpoints.ida21_fcv_policy_commitment.note
                                    )
                                }
                            )
                        ),
                        "fcv_envelope_alignment": (
                            draft.corporate_checkpoints.fcv_envelope_alignment.model_copy(
                                update={
                                    "note": scrub(
                                        draft.corporate_checkpoints.fcv_envelope_alignment.note
                                    )
                                }
                            )
                        ),
                    }
                )
                if draft.corporate_checkpoints is not None
                else None
            ),
            "cmu_downstream_notes": tuple(
                item.model_copy(
                    update={
                        "title": scrub(item.title),
                        "note": scrub(item.note),
                    }
                )
                for item in draft.cmu_downstream_notes
            ),
            "section_segues": (
                draft.section_segues.model_copy(
                    update={
                        "rra_and_strategy": scrub(draft.section_segues.rra_and_strategy),
                        "corporate_checkpoints": scrub(
                            draft.section_segues.corporate_checkpoints
                        ),
                        "core_questions": scrub(draft.section_segues.core_questions),
                        "priority_measures": scrub(draft.section_segues.priority_measures),
                        "cmu_downstream": scrub(draft.section_segues.cmu_downstream),
                    }
                )
                if draft.section_segues is not None
                else None
            ),
            "revision_summary": tuple(
                item.model_copy(update={"title": scrub(item.title)})
                for item in draft.revision_summary
            ),
            "priority_areas": tuple(
                item.model_copy(
                    update={
                        "heading": scrub(item.heading),
                        "assessment": scrub(item.assessment),
                        "why_it_matters": scrub(item.why_it_matters),
                        "recommended_action": scrub(item.recommended_action),
                        "readout_summary": scrub(item.readout_summary),
                        "illustrative_wording": scrub(item.illustrative_wording),
                        "comment_reference": (
                            scrub(item.comment_reference)
                            if item.comment_reference is not None
                            else None
                        ),
                    }
                )
                for item in draft.priority_areas
            ),
            "rra_driver_assessments": tuple(
                item.model_copy(
                    update={
                        "driver": scrub(item.driver),
                        "cpf_response": scrub(item.cpf_response),
                        "delivery_mechanism": scrub(item.delivery_mechanism),
                        "result_or_indicator": scrub(item.result_or_indicator),
                        "remaining_gap": scrub(item.remaining_gap),
                    }
                )
                for item in draft.rra_driver_assessments
            ),
            "fcv_strategy_assessments": tuple(
                item.model_copy(update={"assessment": scrub(item.assessment)})
                for item in draft.fcv_strategy_assessments
            ),
            "limitations": tuple(scrub(item) for item in draft.limitations),
            "coverage_note": scrub(draft.coverage_note),
            "readout_overview": scrub(draft.readout_overview),
            "before_review": (
                draft.before_review.model_copy(update={
                    "for_review": scrub(draft.before_review.for_review),
                    "after_approval": scrub(draft.before_review.after_approval),
                }) if draft.before_review is not None else None
            ),
            "review_close": scrub(draft.review_close),
        }
    )


STRATEGY_REGISTRY_EVIDENCE_IDS = {
    shift: f"registry-PUB-FCV-STRAT-{index:03d}"
    for index, shift in enumerate(FCVStrategicShift, start=1)
}


_COVERAGE_REPAIR_STATUSES = frozenset(
    {
        AssessmentStatus.NOT_ASSESSABLE,
        AssessmentStatus.PARTIALLY_ALIGNED,
    }
)


def _is_evidence_safe(row, evidence_ids: set[str]) -> bool:
    return set(row.evidence_ids).issubset(evidence_ids)


def _is_evidence_safe_strategy_row(
    row: FCVStrategyAssessment,
    evidence_ids: set[str],
) -> bool:
    if not _is_evidence_safe(row, evidence_ids):
        return False
    if row.status is AssessmentStatus.NOT_ASSESSABLE:
        return True
    required_registry_id = STRATEGY_REGISTRY_EVIDENCE_IDS[row.strategic_shift]
    return required_registry_id in row.evidence_ids and required_registry_id in evidence_ids


def _is_coverage_status_repair(
    original_row,
    repaired_row,
    *,
    allow_coverage_status_repair: bool,
) -> bool:
    return (
        allow_coverage_status_repair
        and original_row.status is AssessmentStatus.NOT_EVIDENCED
        and repaired_row.status in _COVERAGE_REPAIR_STATUSES
    )


def _normalize_missing_coverage_repair_row(repaired_row):
    if repaired_row.status is AssessmentStatus.NOT_ASSESSABLE:
        return repaired_row.model_copy(update={"evidence_ids": ()})
    return repaired_row


def _normalize_coverage_repair_row(
    original_row,
    repaired_row,
    *,
    original_is_evidence_safe: bool,
):
    if (
        repaired_row.status is AssessmentStatus.PARTIALLY_ALIGNED
        and not original_is_evidence_safe
    ):
        return None
    evidence_ids = (
        ()
        if repaired_row.status is AssessmentStatus.NOT_ASSESSABLE
        else original_row.evidence_ids
    )
    return repaired_row.model_copy(update={"evidence_ids": evidence_ids})


def _fallback_strategy_assessment(shift: FCVStrategicShift) -> FCVStrategyAssessment:
    return FCVStrategyAssessment(
        assessment_id=f"repair-strategy-{shift.value}",
        strategic_shift=shift,
        assessment=(
            "This strategic shift was not assessable after validation repair "
            "because a complete model-authored row was unavailable."
        ),
        status=AssessmentStatus.NOT_ASSESSABLE,
        confidence=AssessmentConfidence.LOW,
        gap_locus=None,
        evidence_ids=(),
    )


def _merge_rra_assessments(
    original_rows,
    repaired_rows,
    evidence_ids: set[str],
    *,
    allow_coverage_status_repair: bool = False,
    allow_new_rra_rows: bool = False,
):
    merged = []
    used_ids = set()
    original_ids = {row.assessment_id for row in original_rows}
    for original_row in original_rows:
        original_is_evidence_safe = _is_evidence_safe(original_row, evidence_ids)
        if (
            allow_coverage_status_repair
            and original_row.status is AssessmentStatus.NOT_EVIDENCED
        ):
            repaired_row = next(
                (
                    row
                    for row in repaired_rows
                    if row.assessment_id == original_row.assessment_id
                    and _is_evidence_safe(row, evidence_ids)
                    and _is_coverage_status_repair(
                        original_row,
                        row,
                        allow_coverage_status_repair=allow_coverage_status_repair,
                    )
                ),
                None,
            )
            normalized_repair = (
                _normalize_coverage_repair_row(
                    original_row,
                    repaired_row,
                    original_is_evidence_safe=original_is_evidence_safe,
                )
                if repaired_row is not None
                else None
            )
            if normalized_repair is not None:
                merged.append(normalized_repair)
                used_ids.add(normalized_repair.assessment_id)
                continue
            if not original_is_evidence_safe:
                used_ids.add(original_row.assessment_id)
        if original_is_evidence_safe:
            merged.append(original_row)
            used_ids.add(original_row.assessment_id)
    for repaired_row in repaired_rows:
        is_new_rra_row = repaired_row.assessment_id not in original_ids
        if (
            allow_coverage_status_repair
            and is_new_rra_row
            and not allow_new_rra_rows
        ):
            continue
        if (
            repaired_row.assessment_id not in used_ids
            and _is_evidence_safe(repaired_row, evidence_ids)
        ):
            normalized_repair = (
                _normalize_missing_coverage_repair_row(repaired_row)
                if allow_new_rra_rows and is_new_rra_row
                else repaired_row
            )
            merged.append(normalized_repair)
            used_ids.add(normalized_repair.assessment_id)
    return tuple(merged)


def _normalize_repaired_assessments(
    original: ReviewResult,
    draft: ReviewDraft,
    evidence_ids: set[str] | None,
    *,
    allow_coverage_status_repair: bool = False,
    allow_new_rra_rows: bool = False,
    allow_missing_strategy_rows: bool = False,
) -> ReviewDraft:
    allowed_evidence_ids = (
        set(evidence_ids)
        if evidence_ids is not None
        else {
            evidence_id
            for row in (
                *original.fcv_strategy_assessments,
                *draft.fcv_strategy_assessments,
                *original.rra_driver_assessments,
                *draft.rra_driver_assessments,
            )
            for evidence_id in row.evidence_ids
        }
    )
    normalized_strategy = []
    for shift in FCVStrategicShift:
        raw_original_row = next(
            (
                row
                for row in original.fcv_strategy_assessments
                if row.strategic_shift is shift
            ),
            None,
        )
        original_row = next(
            (
                row
                for row in original.fcv_strategy_assessments
                if row.strategic_shift is shift
                and _is_evidence_safe_strategy_row(row, allowed_evidence_ids)
            ),
            None,
        )
        repaired_row = next(
            (
                row
                for row in draft.fcv_strategy_assessments
                if row.strategic_shift is shift
                and _is_evidence_safe_strategy_row(row, allowed_evidence_ids)
            ),
            None,
        )
        coverage_identity_mismatch = (
            allow_coverage_status_repair
            and (
                (
                    raw_original_row is None
                    and not allow_missing_strategy_rows
                )
                or (
                    repaired_row is not None
                    and raw_original_row is not None
                    and raw_original_row.assessment_id != repaired_row.assessment_id
                )
            )
        )
        if coverage_identity_mismatch:
            normalized_strategy.append(original_row or _fallback_strategy_assessment(shift))
        elif (
            allow_missing_strategy_rows
            and raw_original_row is None
            and repaired_row is not None
        ):
            normalized_strategy.append(
                _normalize_missing_coverage_repair_row(repaired_row)
            )
        elif (
            allow_coverage_status_repair
            and raw_original_row is not None
            and raw_original_row.status is AssessmentStatus.NOT_EVIDENCED
        ):
            normalized_repair = (
                _normalize_coverage_repair_row(
                    raw_original_row,
                    repaired_row,
                    original_is_evidence_safe=original_row is not None,
                )
                if (
                    repaired_row is not None
                    and _is_coverage_status_repair(
                        raw_original_row,
                        repaired_row,
                        allow_coverage_status_repair=allow_coverage_status_repair,
                    )
                )
                else None
            )
            normalized_strategy.append(
                normalized_repair
                or original_row
                or _fallback_strategy_assessment(shift)
            )
        else:
            normalized_strategy.append(
                original_row or repaired_row or _fallback_strategy_assessment(shift)
            )
    return draft.model_copy(
        update={
            "rra_driver_assessments": _merge_rra_assessments(
                original.rra_driver_assessments,
                draft.rra_driver_assessments,
                allowed_evidence_ids,
                allow_coverage_status_repair=allow_coverage_status_repair,
                allow_new_rra_rows=allow_new_rra_rows,
            ),
            "fcv_strategy_assessments": tuple(normalized_strategy),
        }
    )





_RRA_TEXT_FIELDS = (
    "driver",
    "cpf_response",
    "delivery_mechanism",
    "result_or_indicator",
    "remaining_gap",
)


def _clean_guardrail_fields(
    original, candidate, fields, forbidden_phrases, provenance=None,
    *, repair_limited_mode: bool = False,
):
    phrases = tuple(
        phrase.casefold() for phrase in forbidden_phrases if phrase.strip()
    )
    updates = {}
    for field in fields:
        original_text = getattr(original, field)
        candidate_text = getattr(candidate, field)
        if (
            (any(phrase in original_text.casefold() for phrase in phrases)
             and not any(phrase in candidate_text.casefold() for phrase in phrases))
            or (has_diagnostic_date_conflict(original_text, provenance)
                and not has_diagnostic_date_conflict(candidate_text, provenance))
            or (repair_limited_mode and has_limited_mode_overclaim(original_text)
                and not has_limited_mode_overclaim(candidate_text))
        ):
            updates[field] = candidate_text
    return original.model_copy(update=updates) if updates else original


def _preserve_cleaned_assessment_text(
    normalized: ReviewDraft,
    repaired: ReviewDraft,
    forbidden_phrases: tuple[str, ...],
    provenance=None,
    *,
    repair_limited_mode: bool = False,
) -> ReviewDraft:
    # Ambiguous identities cannot authorize a limited-mode wording replacement.
    original_ids = Counter(row.assessment_id for row in normalized.rra_driver_assessments)
    repaired_ids = Counter(row.assessment_id for row in repaired.rra_driver_assessments)
    repaired_rra = {
        row.assessment_id: row for row in repaired.rra_driver_assessments
        if not repair_limited_mode or original_ids[row.assessment_id]
        == repaired_ids[row.assessment_id] == 1
    }
    rra_rows = tuple(
        _clean_guardrail_fields(
            row,
            repaired_rra[row.assessment_id],
            _RRA_TEXT_FIELDS,
            forbidden_phrases,
            provenance,
            repair_limited_mode=repair_limited_mode,
        )
        if row.assessment_id in repaired_rra
        else row
        for row in normalized.rra_driver_assessments
    )
    original_keys = Counter(
        (row.strategic_shift, row.assessment_id) for row in normalized.fcv_strategy_assessments
    )
    repaired_keys = Counter(
        (row.strategic_shift, row.assessment_id) for row in repaired.fcv_strategy_assessments
    )
    repaired_strategy = {
        (row.strategic_shift, row.assessment_id): row
        for row in repaired.fcv_strategy_assessments
        if not repair_limited_mode or original_keys[(row.strategic_shift, row.assessment_id)]
        == repaired_keys[(row.strategic_shift, row.assessment_id)] == 1
    }
    strategy_rows = tuple(
        _clean_guardrail_fields(
            row,
            repaired_strategy[(row.strategic_shift, row.assessment_id)],
            ("assessment",),
            forbidden_phrases,
            provenance,
            repair_limited_mode=repair_limited_mode,
        )
        if (row.strategic_shift, row.assessment_id) in repaired_strategy
        else row
        for row in normalized.fcv_strategy_assessments
    )
    return normalized.model_copy(
        update={
            "rra_driver_assessments": rra_rows,
            "fcv_strategy_assessments": strategy_rows,
        }
    )

def _preserve_readout_fields(original: ReviewResult, draft: ReviewDraft) -> ReviewDraft:
    """Keep readout and close fields a repair draft omitted, so repair never drops them."""
    updates = {}
    if not draft.readout_overview.strip() and original.readout_overview.strip():
        updates["readout_overview"] = original.readout_overview
    if draft.before_review is None and original.before_review is not None:
        updates["before_review"] = original.before_review
    if not draft.review_close.strip() and original.review_close.strip():
        updates["review_close"] = original.review_close
    original_emphasis = {
        area.priority_area_id: area.emphasis for area in original.priority_areas
    }
    areas = tuple(
        area.model_copy(update={"emphasis": original_emphasis[area.priority_area_id]})
        if area.emphasis is None and original_emphasis.get(area.priority_area_id)
        else area
        for area in draft.priority_areas
    )
    if areas != draft.priority_areas:
        updates["priority_areas"] = areas
    return draft.model_copy(update=updates) if updates else draft


def _document_names(evidence_pack: EvidencePack) -> dict[DocumentRole, tuple[str, ...]]:
    return {
        role: tuple(
            dict.fromkeys(
                item.locator.document_title
                for item in evidence_pack.evidence
                if item.document_role == role and item.locator is not None
            )
        )
        for role in DocumentRole
    }


def _preserve_priority_coverage(original, draft, issue_codes, available_evidence_ids):
    """A repair may correct a priority, but cannot silently remove its assessment."""
    if not original.priority_areas:
        return draft
    priorities = []
    registry_ids = {item for item in available_evidence_ids if item.startswith("registry-")}
    for area in original.priority_areas:
        matches = [item for item in draft.priority_areas
                   if item.priority_area_id == area.priority_area_id]
        if len(matches) != 1:
            # Restoring an invalid original deliberately leaves a residual issue
            # for validation; omission must not make unsupported content disappear.
            priorities.append(area)
            continue
        candidate = matches[0]
        updates = {
            "target_locator": area.target_locator,
            "gap_locus": area.gap_locus,
            "sensitivity": area.sensitivity,
            "destination": area.destination,
            "issue_kind": area.issue_kind,
        }
        # A repair that omits the readout or wording fields must not erase them.
        if not candidate.readout_summary.strip():
            updates["readout_summary"] = area.readout_summary
        if not candidate.illustrative_wording.strip():
            updates["illustrative_wording"] = area.illustrative_wording
        if "stage_overreach" not in issue_codes:
            updates["recommendation_scale"] = area.recommendation_scale
        if "missing_comment_reference" not in issue_codes:
            updates["comment_reference"] = area.comment_reference
        if (
            "unknown_evidence" not in issue_codes
            or set(area.evidence_ids) <= available_evidence_ids
        ):
            updates["evidence_ids"] = area.evidence_ids
            if (
                "missing_registry_support" in issue_codes
                and registry_ids.isdisjoint(area.evidence_ids)
            ):
                updates["evidence_ids"] += tuple(
                    item for item in candidate.evidence_ids
                    if item in registry_ids and item not in area.evidence_ids
                )
        priorities.append(candidate.model_copy(update=updates))
    updates = {"priority_areas": tuple(priorities)}
    if original.revision_summary and "unknown_priority_area" not in issue_codes:
        summaries = {item.priority_area_id: item for item in draft.revision_summary}
        updates["revision_summary"] = tuple(
            summaries.get(item.priority_area_id, item) for item in original.revision_summary
        )
    return draft.model_copy(update=updates)


class ReviewEngine:
    def __init__(self, gateway: ModelGateway):
        self.gateway = gateway

    def review(
        self,
        evidence_pack: EvidencePack,
        *,
        review_focus: str = "",
        current_context_readout: dict | None = None,
        review_questions: str = "",
        framing_override: str = "",
    ) -> ReviewResult:
        stage = evidence_pack.metadata.review_stage
        if stage not in STAGE_PROFILES:
            raise ValueError(f"Unsupported review stage: {stage}")
        names = _document_names(evidence_pack)
        if not names[DocumentRole.PRIMARY]:
            raise ValueError("At least one located primary document evidence item is required.")
        stage_profile = STAGE_PROFILES[stage]
        detail_profile = DETAIL_PROFILES[evidence_pack.metadata.detail_level]
        payload = {
            "evidence_pack": evidence_pack.model_dump(mode="json"),
            "assessment_as_of": evidence_pack.metadata.created_at.date().isoformat(),
            "stage_profile": _serialize_stage_profile(stage_profile),
            "detail_profile": _serialize_detail_profile(detail_profile),
            "review_focus": review_focus,
        }
        provenance = evidence_pack.metadata.diagnostic_provenance
        if provenance is not None:
            payload["diagnostic_provenance"] = provenance.model_dump(mode="json")
        if current_context_readout is not None:
            payload["current_context_readout"] = current_context_readout
        if review_questions:
            payload["review_questions"] = review_questions[:4000]
        if framing_override:
            payload["framing_override"] = framing_override
        if _estimated_input_tokens(payload) > REVIEW_MAX_ESTIMATED_INPUT_TOKENS:
            raise PackageCoverageUnavailable(
                "Complete review request exceeds the safe request budget."
            )
        try:
            draft = self.gateway.generate(
                prompt_name="review",
                payload=payload,
                output_type=ReviewDraft,
            )
        except ValidationError as error:
            retry_payload = {
                **payload,
                "schema_retry": {"issues": _safe_schema_issues(error)},
            }
            if _estimated_input_tokens(retry_payload) > REVIEW_MAX_ESTIMATED_INPUT_TOKENS:
                raise PackageCoverageUnavailable(
                    "Complete review request exceeds the safe request budget."
                )
            try:
                draft = self.gateway.generate(
                    prompt_name="review",
                    payload=retry_payload,
                    output_type=ReviewDraft,
                )
            except ValidationError as retry_error:
                raise ReviewSchemaUnavailable(error, retry_error) from retry_error
        coverage = DocumentCoverage(
            primary_document=names[DocumentRole.PRIMARY][0],
            package_documents=names[DocumentRole.PACKAGE],
            context_documents=names[DocumentRole.CONTEXT],
            coverage_note=draft.coverage_note,
        )
        content = draft.model_dump(exclude={"coverage_note"})
        framing = draft.proposed_context_framing
        if framing is not None:
            framing = framing.model_copy(update={"origin": "model_proposed"})
        if framing_override:
            framing = ContextFraming(
                category=framing_override,
                rationale=(
                    "Coordinator-selected analytical framing; interpret with country evidence."
                ),
                confidence=AssessmentConfidence.LOW,
                evidence_ids=framing.evidence_ids if framing is not None else (),
                origin="coordinator_override",
            )
        elif framing is None and evidence_pack.metadata.schema_version.startswith("2."):
            framing = ContextFraming(
                category="undetermined",
                rationale="Available evidence did not establish a proposed context framing.",
                confidence=AssessmentConfidence.LOW,
            )
        content["proposed_context_framing"] = framing
        return ReviewResult(
            metadata=evidence_pack.metadata,
            document_coverage=coverage,
            **content,
        )

    def repair(
        self,
        result: ReviewResult,
        issues: list[dict],
        *,
        forbidden_phrases: tuple[str, ...] = (),
        evidence_ids: set[str] | None = None,
        evidence: Mapping[str, EvidenceItem] | None = None,
        registry_entry_ids: set[str] | None = None,
    ) -> ReviewResult:
        stage = result.metadata.review_stage
        if stage not in STAGE_PROFILES:
            raise ValueError(f"Unsupported review stage: {stage}")
        _validate_repair_issues(issues)
        stage_profile = STAGE_PROFILES[stage]
        detail_profile = DETAIL_PROFILES[result.metadata.detail_level]
        draft_payload = result.model_dump(
            mode="json",
            exclude={"metadata", "document_coverage"},
        )
        draft_payload["coverage_note"] = result.document_coverage.coverage_note
        available_evidence_ids = evidence_ids or set()
        support_evidence = evidence or {}
        current_support = [
            {
                "evidence_id": item.evidence_id,
                "publisher": (item.source_publisher or "")[:200],
                "source_title": (item.source_title or "")[:500],
                "source_date": item.source_date.isoformat(),
                "source_url": (item.source_url or "")[:2000],
                "supporting_quote": (item.supporting_quote or "")[:1500],
                "source_relevance": (item.source_relevance or "")[:1000],
                "publication_date_basis": item.publication_date_basis,
            }
            for item in sorted(
                support_evidence.values(), key=lambda candidate: candidate.evidence_id
            )
            if item.evidence_id in available_evidence_ids
            and item.evidence_type == "current_context"
            and item.source_publisher
            and item.source_title
            and item.source_date is not None
            and item.source_url
            and item.supporting_quote
        ]
        draft = self.gateway.generate(
            prompt_name="repair",
            payload={
                "draft": draft_payload,
                "assessment_as_of": result.metadata.created_at.date().isoformat(),
                "validation_issues": issues,
                "forbidden_phrases": forbidden_phrases,
                "repair_support_evidence_ids": {
                    "current_context": sorted(
                        item for item in available_evidence_ids if item.startswith("current-")
                    ),
                    "registry_language": sorted(
                        item
                        for item in available_evidence_ids
                        if item.startswith("registry-") and "-PUB-FCV-STRAT-" in item
                    ),
                },
                "repair_support_evidence": current_support,
                "diagnostic_provenance": (
                    result.metadata.diagnostic_provenance.model_dump(mode="json")
                    if result.metadata.diagnostic_provenance is not None else None
                ),
                "diagnostic_mode": result.metadata.diagnostic_mode.value,
                "review_stage": stage,
                "stage_profile": _serialize_stage_profile(stage_profile),
                "detail_profile": _serialize_detail_profile(detail_profile),
            },
            output_type=ReviewDraft,
        )
        issue_codes = {issue["code"] for issue in issues}
        if issue_codes and issue_codes <= {
            "stage_length_overreach", "unknown_institutional_referral",
            "missing_registry_support",
        }:
            # Mechanical correction must preserve the assessment and existing
            # sources, including during the bounded registry-link follow-up.
            repaired_areas = {area.priority_area_id: area for area in draft.priority_areas}
            registry_ids = {
                item for item in available_evidence_ids if item.startswith("registry-")
            }
            priorities = []
            for area in result.priority_areas:
                candidate = repaired_areas.get(area.priority_area_id)
                updates = {}
                if candidate is not None:
                    if (
                        "stage_length_overreach" in issue_codes
                        and len(area.recommended_action.split())
                        > stage_profile.max_immediate_insertion_words
                    ):
                        updates["recommended_action"] = candidate.recommended_action
                    if (
                        "missing_registry_support" in issue_codes
                        and registry_ids.isdisjoint(area.evidence_ids)
                    ):
                        updates["evidence_ids"] = area.evidence_ids + tuple(
                            item for item in candidate.evidence_ids
                            if item in registry_ids and item not in area.evidence_ids
                        )
                priorities.append(area.model_copy(update=updates))
            preserved = dict(draft_payload)
            preserved["priority_areas"] = priorities
            if "unknown_institutional_referral" in issue_codes:
                preserved["institutional_referral_ids"] = draft.institutional_referral_ids
            draft = ReviewDraft.model_validate(preserved)
        draft = _preserve_priority_coverage(
            result, draft, issue_codes, available_evidence_ids,
        )
        allow_coverage_status_repair = any(
            issue["code"] == "incomplete_coverage_absence_claim"
            for issue in issues
        )
        allow_new_rra_rows = allow_coverage_status_repair and any(
            issue["code"] == "missing_rra_driver_assessment"
            for issue in issues
        )
        allow_missing_strategy_rows = allow_coverage_status_repair and any(
            issue["code"] == "incomplete_strategy_assessment"
            for issue in issues
        )
        repaired_assessments = draft
        draft = _normalize_repaired_assessments(
            result,
            draft,
            evidence_ids,
            allow_coverage_status_repair=allow_coverage_status_repair,
            allow_new_rra_rows=allow_new_rra_rows,
            allow_missing_strategy_rows=allow_missing_strategy_rows,
        )
        repair_limited_mode = (
            "limited_mode_overclaim" in issue_codes
            and result.metadata.diagnostic_mode is DiagnosticMode.LIMITED_FRAMING
        )
        if repair_limited_mode and not allow_new_rra_rows:
            original_rra_ids = {row.assessment_id for row in result.rra_driver_assessments}
            draft = draft.model_copy(update={
                "rra_driver_assessments": tuple(
                    row for row in draft.rra_driver_assessments
                    if row.assessment_id in original_rra_ids
                ),
            })
        if issue_codes & {
            "prohibited_policy_language", "diagnostic_date_conflict", "limited_mode_overclaim",
        }:
            draft = _preserve_cleaned_assessment_text(
                draft,
                repaired_assessments,
                forbidden_phrases,
                result.metadata.diagnostic_provenance
                if "diagnostic_date_conflict" in issue_codes else None,
                repair_limited_mode=repair_limited_mode,
            )
        if "incomplete_core_findings" not in issue_codes:
            candidates = {row.question: row for row in draft.core_findings}
            valid_priority_ids = {area.priority_area_id for area in draft.priority_areas}
            rows = []
            for row in result.core_findings:
                candidate = candidates.get(row.question)
                if candidate is not None and (
                    ("unknown_assessment_evidence" in issue_codes
                     and not set(row.evidence_ids) <= available_evidence_ids)
                    or ("unknown_priority_area" in issue_codes
                        and not set(row.priority_area_ids) <= valid_priority_ids)
                ):
                    rows.append(candidate)
                elif candidate is not None:
                    rows.append(_clean_guardrail_fields(
                        row, candidate, ("assessment",), forbidden_phrases,
                        result.metadata.diagnostic_provenance
                        if "diagnostic_date_conflict" in issue_codes else None,
                        repair_limited_mode=repair_limited_mode,
                    ))
                else:
                    rows.append(row)
            draft = draft.model_copy(update={"core_findings": tuple(rows)})
        framing = result.proposed_context_framing
        if framing is not None:
            candidate = draft.proposed_context_framing
            if candidate is not None and set(framing.evidence_ids) <= available_evidence_ids:
                framing = _clean_guardrail_fields(
                    framing, candidate, ("rationale",), forbidden_phrases,
                )
            elif candidate is not None and "unknown_assessment_evidence" in issue_codes:
                framing = candidate.model_copy(update={"origin": framing.origin})
        draft = draft.model_copy(update={"proposed_context_framing": framing})
        checkpoints = result.corporate_checkpoints
        if checkpoints is not None and draft.corporate_checkpoints is not None:
            cand_cp = draft.corporate_checkpoints
            cleaned_ida21 = (
                cand_cp.ida21_fcv_policy_commitment
                if "unknown_assessment_evidence" in issue_codes
                and not set(checkpoints.ida21_fcv_policy_commitment.evidence_ids)
                <= available_evidence_ids
                else _clean_guardrail_fields(
                    checkpoints.ida21_fcv_policy_commitment,
                    cand_cp.ida21_fcv_policy_commitment,
                    ("note",),
                    forbidden_phrases,
                    result.metadata.diagnostic_provenance
                    if "diagnostic_date_conflict" in issue_codes else None,
                    repair_limited_mode=repair_limited_mode,
                )
            )
            cleaned_fcve = (
                cand_cp.fcv_envelope_alignment
                if "unknown_assessment_evidence" in issue_codes
                and not set(checkpoints.fcv_envelope_alignment.evidence_ids)
                <= available_evidence_ids
                else _clean_guardrail_fields(
                    checkpoints.fcv_envelope_alignment,
                    cand_cp.fcv_envelope_alignment,
                    ("note",),
                    forbidden_phrases,
                    result.metadata.diagnostic_provenance
                    if "diagnostic_date_conflict" in issue_codes else None,
                    repair_limited_mode=repair_limited_mode,
                )
            )
            draft = draft.model_copy(
                update={
                    "corporate_checkpoints": checkpoints.model_copy(
                        update={
                            "ida21_fcv_policy_commitment": cleaned_ida21,
                            "fcv_envelope_alignment": cleaned_fcve,
                        }
                    )
                }
            )
        elif checkpoints is not None and draft.corporate_checkpoints is None:
            draft = draft.model_copy(update={"corporate_checkpoints": checkpoints})
        if result.cmu_downstream_notes:
            cand_notes = draft.cmu_downstream_notes
            diag_prov = (
                result.metadata.diagnostic_provenance
                if "diagnostic_date_conflict" in issue_codes
                else None
            )
            if cand_notes:
                preserved_notes = tuple(
                    cand_notes[idx]
                    if (
                        "unknown_assessment_evidence" in issue_codes
                        and idx < len(cand_notes)
                        and not set(note.evidence_ids) <= available_evidence_ids
                    )
                    else (
                        _clean_guardrail_fields(
                            note,
                            cand_notes[idx],
                            ("title", "note"),
                            forbidden_phrases,
                            diag_prov,
                            repair_limited_mode=repair_limited_mode,
                        )
                        if idx < len(cand_notes)
                        else note
                    )
                    for idx, note in enumerate(result.cmu_downstream_notes)
                )
            else:
                preserved_notes = result.cmu_downstream_notes
            draft = draft.model_copy(update={"cmu_downstream_notes": preserved_notes})
        segues = result.section_segues
        if segues is not None and draft.section_segues is not None:
            diag_prov = (
                result.metadata.diagnostic_provenance
                if "diagnostic_date_conflict" in issue_codes
                else None
            )
            cleaned_segues = _clean_guardrail_fields(
                segues,
                draft.section_segues,
                (
                    "rra_and_strategy",
                    "corporate_checkpoints",
                    "core_questions",
                    "priority_measures",
                    "cmu_downstream",
                ),
                forbidden_phrases,
                diag_prov,
                repair_limited_mode=repair_limited_mode,
            )
            draft = draft.model_copy(update={"section_segues": cleaned_segues})
        elif segues is not None and draft.section_segues is None:
            draft = draft.model_copy(update={"section_segues": segues})
        draft = _preserve_readout_fields(result, draft)
        if any(issue["code"] == "raw_evidence_id_in_narrative" for issue in issues):
            draft = _scrub_raw_evidence_ids_from_narrative(draft, available_evidence_ids)
        if "unknown_institutional_referral" in issue_codes and registry_entry_ids is not None:
            # Correct references from the trusted registry, never from model-added IDs.
            # Preserve approved original referrals even when the model drops them.
            draft = draft.model_copy(update={
                "institutional_referral_ids": tuple(
                    entry_id for entry_id in result.institutional_referral_ids
                    if entry_id in registry_entry_ids
                ),
            })
        coverage = result.document_coverage.model_copy(
            update={"coverage_note": draft.coverage_note}
        )
        content = draft.model_dump(exclude={"coverage_note"})
        metadata = result.metadata.model_copy(update={"repair_count": 1})
        return ReviewResult(
            metadata=metadata,
            document_coverage=coverage,
            **content,
        )

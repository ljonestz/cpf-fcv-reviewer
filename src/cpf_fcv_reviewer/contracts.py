from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def _requires_nonblank_text(value: str, field_name: str) -> str:
    if not value.strip():
        raise ValueError(f"{field_name} cannot be blank.")
    return value


def _requires_nonblank_items(values: tuple[str, ...], field_name: str) -> tuple[str, ...]:
    if any(not value.strip() for value in values):
        raise ValueError(f"{field_name} cannot contain blank entries.")
    return values

ReviewNarrative = Annotated[str, Field(description="Must contain non-whitespace text.")]


class ImmutableRegistryVersions(dict[str, str]):
    def __init__(self, values: dict[str, str]) -> None:
        dict.__init__(self, values)

    @staticmethod
    def _immutable(*args: object, **kwargs: object) -> None:
        raise TypeError("Registry versions are immutable.")

    __setitem__ = _immutable
    __delitem__ = _immutable
    clear = _immutable
    pop = _immutable
    popitem = _immutable
    setdefault = _immutable
    update = _immutable
    __ior__ = _immutable


class DiagnosticMode(StrEnum):
    RRA_ALIGNMENT = "rra_alignment"
    LIMITED_FRAMING = "limited_framing"


class AssessmentStatus(StrEnum):
    ALIGNED = "aligned"
    PARTIALLY_ALIGNED = "partially_aligned"
    NOT_EVIDENCED = "not_evidenced"
    NOT_ASSESSABLE = "not_assessable"


class AssessmentConfidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class GapLocus(StrEnum):
    CPF_NARRATIVE = "cpf_narrative"
    RESULTS_FRAMEWORK = "results_framework"
    DELIVERY_ARRANGEMENTS = "delivery_arrangements"
    MONITORING_ADAPTATION = "monitoring_adaptation"
    DOWNSTREAM_OPERATIONALIZATION = "downstream_operationalization"


class FCVStrategicShift(StrEnum):
    ANTICIPATE_BETTER = "anticipate_better"
    DIFFERENTIATED_APPROACH = "differentiated_approach"
    ONE_WBG_JOBS = "one_wbg_jobs"
    TOOLKIT_PARTNERSHIPS_STAFFING = "toolkit_partnerships_staffing"


class CurrentEvidenceTier(StrEnum):
    FULL = "full"
    REDUCED = "reduced"
    DOCUMENT_LED = "document_led"


class DetailLevel(StrEnum):
    BRIEF = "brief"
    STANDARD = "standard"
    IN_DEPTH = "in_depth"


class DocumentRole(StrEnum):
    PRIMARY = "primary"
    PACKAGE = "package"
    CONTEXT = "context"


class SensitivityCategory(StrEnum):
    DIRECT = "direct"
    CAUTIOUS = "cautious"
    CONFIRM = "confirm"
    WITHHOLD = "withhold"


class EvidenceLocator(FrozenModel):
    """
    A real document locator with at least one page, heading, or element coordinate.
    """

    document_title: ReviewNarrative
    document_version: str | None = None
    page: int | None = Field(default=None, ge=1)
    heading: str | None = Field(
        default=None,
        description="When supplied, must contain non-whitespace text.",
    )
    element: str | None = Field(
        default=None,
        description="When supplied, must contain non-whitespace text.",
    )
    excerpt: ReviewNarrative
    is_paraphrase: bool = False

    @field_validator("document_title", "excerpt")
    @classmethod
    def requires_nonblank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Document locator text fields cannot be blank.")
        return value

    @field_validator("heading", "element")
    @classmethod
    def rejects_blank_structural_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Document locator structural text cannot be blank.")
        return value

    @model_validator(mode="after")
    def requires_document_coordinate(self) -> EvidenceLocator:
        if self.page is None and not self.heading and not self.element:
            raise ValueError("Document evidence requires page, heading, or element.")
        return self


class EvidenceItem(FrozenModel):
    evidence_id: str
    evidence_type: Literal[
        "document_fact",
        "current_context",
        "registry_language",
        "user_correction",
        "analytical_inference",
    ]
    text: str
    locator: EvidenceLocator | None = None
    confidence: Literal["high", "medium", "low"]
    source_title: str | None = None
    source_publisher: str | None = None
    source_date: date | None = None
    supporting_quote: str | None = Field(default=None, max_length=1500)
    source_relevance: str | None = Field(default=None, max_length=1000)
    publication_date_basis: Literal[
        "provider_metadata",
        "canonical_url",
        "source_excerpt",
        "article_metadata",
        "title_month",
        "conflicting",
    ] | None = None
    source_url: str | None = None
    document_role: DocumentRole | None = None
    verification: Literal["verified", "partially_verified", "unverified"] = "unverified"

    @model_validator(mode="after")
    def requires_evidence_source(self) -> EvidenceItem:
        if self.evidence_type == "document_fact" and self.locator is None:
            raise ValueError("Document facts require a document locator.")
        if self.source_url is not None and self.source_url.strip():
            lowered = self.source_url.strip().lower()
            if not lowered.startswith(("http://", "https://")):
                raise ValueError("Source URL must use http or https.")
        if self.evidence_type == "current_context" and (
            self.source_url is None or not self.source_url.strip()
        ):
            raise ValueError("Current-context evidence requires a source URL.")
        return self


class UserCorrection(FrozenModel):
    correction_id: str
    created_at: datetime
    affected_priority_area_id: str | None = None
    text: str
    rationale: str | None = None
    independently_supported: bool = False


class DiagnosticEntry(FrozenModel):
    entry_id: str
    short_name: str
    group: Literal[
        "principal_driver",
        "delivery_risk",
        "contextual_condition",
        "resilience_opportunity",
    ]
    materiality: Literal["high", "medium", "low"]
    source_evidence_ids: tuple[str, ...]
    grouping_rationale: str


class DiagnosticMap(FrozenModel):
    entries: tuple[DiagnosticEntry, ...] = Field(min_length=1, max_length=20)


class DocumentDigestPoint(FrozenModel):
    point: ReviewNarrative
    source_evidence_ids: tuple[str, ...] = ()

    @field_validator("point")
    @classmethod
    def requires_nonblank_point(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Digest point")


class DocumentDigest(FrozenModel):
    """Model-authored summary of one document that was read in full."""

    document_type: ReviewNarrative = Field(max_length=200)
    significance: Literal["core", "background"]
    summary: ReviewNarrative = Field(max_length=4000)
    key_points: tuple[DocumentDigestPoint, ...] = Field(min_length=1, max_length=25)

    @field_validator("document_type", "summary")
    @classmethod
    def requires_nonblank_digest_text(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Digest text")


class RRADriverAssessment(FrozenModel):
    assessment_id: ReviewNarrative
    driver: ReviewNarrative
    cpf_response: ReviewNarrative
    delivery_mechanism: ReviewNarrative
    result_or_indicator: ReviewNarrative
    remaining_gap: ReviewNarrative
    status: AssessmentStatus
    confidence: AssessmentConfidence
    gap_locus: GapLocus | None = Field(
        default=None,
        description="Required when status is partially_aligned or not_evidenced.",
    )
    evidence_ids: tuple[ReviewNarrative, ...] = Field(
        description="Must contain at least one identifier unless status is not_assessable."
    )

    @field_validator(
        "assessment_id",
        "driver",
        "cpf_response",
        "delivery_mechanism",
        "result_or_indicator",
        "remaining_gap",
    )
    @classmethod
    def requires_nonblank_narrative(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Assessment narrative fields")

    @field_validator("evidence_ids")
    @classmethod
    def requires_nonblank_evidence_ids(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _requires_nonblank_items(value, "Assessment evidence identifiers")

    @model_validator(mode="after")
    def validates_assessment_requirements(self) -> RRADriverAssessment:
        if self.status in {
            AssessmentStatus.PARTIALLY_ALIGNED,
            AssessmentStatus.NOT_EVIDENCED,
        } and self.gap_locus is None:
            raise ValueError(
                "gap_locus is required for partially_aligned and not_evidenced assessments."
            )
        if self.status is not AssessmentStatus.NOT_ASSESSABLE and not self.evidence_ids:
            raise ValueError(
                "evidence_ids must contain at least one identifier unless status is "
                "not_assessable."
            )
        return self


class FCVStrategyAssessment(FrozenModel):
    assessment_id: ReviewNarrative
    strategic_shift: FCVStrategicShift
    assessment: ReviewNarrative
    status: AssessmentStatus
    confidence: AssessmentConfidence
    gap_locus: GapLocus | None = Field(
        default=None,
        description="Required when status is partially_aligned or not_evidenced.",
    )
    evidence_ids: tuple[ReviewNarrative, ...] = Field(
        description="Must contain at least one identifier unless status is not_assessable."
    )

    @field_validator("assessment_id", "assessment")
    @classmethod
    def requires_nonblank_narrative(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Assessment narrative fields")

    @field_validator("evidence_ids")
    @classmethod
    def requires_nonblank_evidence_ids(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _requires_nonblank_items(value, "Assessment evidence identifiers")

    @model_validator(mode="after")
    def validates_assessment_requirements(self) -> FCVStrategyAssessment:
        if self.status in {
            AssessmentStatus.PARTIALLY_ALIGNED,
            AssessmentStatus.NOT_EVIDENCED,
        } and self.gap_locus is None:
            raise ValueError(
                "gap_locus is required for partially_aligned and not_evidenced assessments."
            )
        if self.status is not AssessmentStatus.NOT_ASSESSABLE and not self.evidence_ids:
            raise ValueError(
                "evidence_ids must contain at least one identifier unless status is "
                "not_assessable."
            )
        return self


class CoreQuestion(StrEnum):
    DRIVERS_PRIORITIES = "drivers_priorities"
    ACTIONS_COMMITMENT = "actions_commitment"
    PROGRAM_IMPLICATIONS = "program_implications"
    IF_THEN_CALIBRATION = "if_then_calibration"


class CorporateCheckpoint(FrozenModel):
    """Qualitative corporate checkpoint observation, never a compliance rating."""

    note: ReviewNarrative = Field(max_length=1200)
    evidence_ids: tuple[ReviewNarrative, ...] = ()

    @field_validator("note")
    @classmethod
    def nonblank_note(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Corporate checkpoint note")

    @field_validator("evidence_ids")
    @classmethod
    def nonblank_evidence(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _requires_nonblank_items(value, "Corporate checkpoint evidence")


class CorporateCheckpoints(FrozenModel):
    ida21_fcv_policy_commitment: CorporateCheckpoint
    fcv_envelope_alignment: CorporateCheckpoint


class SectionSegues(FrozenModel):
    """Short lead-in sentences for the priority-measure and follow-up sections.

    Since prompt 4.4.0 only ``priority_measures`` and ``cmu_downstream`` are
    authored and rendered; the other three fields are retained, optional, so
    earlier saved sessions still validate.
    """

    rra_and_strategy: str = Field(default="", max_length=900)
    corporate_checkpoints: str = Field(default="", max_length=900)
    core_questions: str = Field(default="", max_length=900)
    priority_measures: ReviewNarrative = Field(max_length=900)
    cmu_downstream: ReviewNarrative = Field(max_length=900)

    @field_validator("priority_measures", "cmu_downstream")
    @classmethod
    def nonblank_segue(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Section segue")


class BeforeReview(FrozenModel):
    """Stage-aware close for the five-minute readout.

    The application supplies the stage label ("For the ROC/OC", "After approval"
    or "Later"); the model supplies only the sentences.
    """

    for_review: str = Field(
        default="",
        max_length=600,
        description=(
            "One or two sentences: what the draft CPF must settle at this review stage."
        ),
    )
    after_approval: str = Field(
        default="",
        max_length=600,
        description=(
            "One or two sentences: what can follow later, only where the PLR, annual "
            "business planning or a named operation will carry it."
        ),
    )


MAX_RAISE_PRIORITIES = 2


def _cap_raise_emphasis(data):
    """Downgrade any "raise" label beyond the first two, in rank order.

    This is an application normalisation, never a validation failure.
    """
    if not isinstance(data, dict):
        return data
    areas = data.get("priority_areas")
    if not isinstance(areas, (list, tuple)):
        return data
    raised = 0
    normalized = []
    changed = False
    for area in areas:
        emphasis = (
            area.get("emphasis") if isinstance(area, dict) else getattr(area, "emphasis", None)
        )
        if emphasis == "raise":
            raised += 1
            if raised > MAX_RAISE_PRIORITIES:
                changed = True
                area = (
                    {**area, "emphasis": "consider"}
                    if isinstance(area, dict)
                    else area.model_copy(update={"emphasis": "consider"})
                )
        normalized.append(area)
    if not changed:
        return data
    return {**data, "priority_areas": tuple(normalized)}


class CmuDownstreamNote(FrozenModel):
    """Behind-the-scenes CMU verification or downstream operational observation."""

    title: ReviewNarrative = Field(max_length=200)
    note: ReviewNarrative = Field(max_length=1200)
    category: Literal["cmu_check", "downstream_operations"] = "cmu_check"
    evidence_ids: tuple[ReviewNarrative, ...] = ()

    @field_validator("title", "note")
    @classmethod
    def nonblank_text(cls, value: str) -> str:
        return _requires_nonblank_text(value, "CMU downstream note")

    @field_validator("evidence_ids")
    @classmethod
    def nonblank_evidence(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _requires_nonblank_items(value, "CMU downstream note evidence")


class CoreFinding(FrozenModel):
    question: CoreQuestion
    assessment: ReviewNarrative = Field(max_length=5000)
    summary: str = Field(default="", max_length=900)
    basis: Literal["assessed", "limited"]
    evidence_ids: tuple[ReviewNarrative, ...] = ()
    priority_area_ids: tuple[ReviewNarrative, ...] = ()

    @field_validator("assessment")
    @classmethod
    def nonblank_assessment(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Core finding")

    @field_validator("evidence_ids", "priority_area_ids")
    @classmethod
    def nonblank_references(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _requires_nonblank_items(value, "Core finding references")

    @model_validator(mode="after")
    def requires_assessment_evidence(self) -> CoreFinding:
        if self.basis == "assessed" and not self.evidence_ids:
            raise ValueError("An assessed core finding requires evidence.")
        return self


class ContextFraming(FrozenModel):
    """A proposed analytical framing, never an official country classification."""

    category: Literal[
        "in_crisis", "in_transition", "conflict_affected", "at_risk", "undetermined"
    ]
    rationale: ReviewNarrative = Field(max_length=800)
    confidence: AssessmentConfidence
    evidence_ids: tuple[ReviewNarrative, ...] = ()
    origin: Literal["model_proposed", "coordinator_override"] = "model_proposed"

    @field_validator("rationale")
    @classmethod
    def nonblank_rationale(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Framing rationale")

    @field_validator("evidence_ids")
    @classmethod
    def nonblank_evidence(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _requires_nonblank_items(value, "Framing evidence")

    @model_validator(mode="after")
    def requires_proposal_evidence(self) -> ContextFraming:
        if (
            self.category != "undetermined" and self.origin == "model_proposed"
            and not self.evidence_ids
        ):
            raise ValueError("A proposed context framing requires evidence.")
        return self


class RecommendationDestination(StrEnum):
    CPF_TEXT = "cpf_text"
    RESULTS_FRAMEWORK = "results_framework"
    MEETING_RECORD = "meeting_record"
    ANNUAL_BUSINESS_PLANNING = "annual_business_planning"


class RecommendationScale(StrEnum):
    PREPARATION_PRIORITY = "preparation_priority"
    SUBSTANTIVE_REVISION = "substantive_revision"
    TARGETED_EDIT = "targeted_edit"
    FINE_TUNING = "fine_tuning"
    COMMENT_RESPONSE = "comment_response"


class RevisionSummaryItem(FrozenModel):
    priority_area_id: ReviewNarrative
    title: ReviewNarrative = Field(max_length=100)

    @field_validator("priority_area_id", "title")
    @classmethod
    def requires_nonblank_summary_text(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Revision summary fields")


class PriorityArea(FrozenModel):
    priority_area_id: ReviewNarrative
    heading: ReviewNarrative
    assessment: ReviewNarrative
    why_it_matters: ReviewNarrative = Field(
        description=(
            "The first sentence must state the evidenced direct or indirect FCV "
            "causal pathway for why this priority matters."
        )
    )
    recommended_action: ReviewNarrative
    target_locator: EvidenceLocator
    recommendation_scale: RecommendationScale
    evidence_ids: tuple[ReviewNarrative, ...] = Field(min_length=1)
    sensitivity: SensitivityCategory
    gap_locus: GapLocus
    comment_reference: str | None = None
    destination: RecommendationDestination = RecommendationDestination.CPF_TEXT
    issue_kind: Literal["explanation", "program_design"] = "explanation"
    readout_summary: str = Field(
        default="",
        max_length=600,
        description=(
            "One or two sentences for the five-minute readout: the gap in brief "
            "and the suggested action with its location in the draft."
        ),
    )
    illustrative_wording: str = Field(
        default="",
        max_length=900,
        description=(
            "Optional short passage in the CPF's own voice showing how the "
            "suggested edit could read, with [placeholders] for details only the "
            "team can supply. Empty when sensitivity is withhold."
        ),
    )
    emphasis: Literal["raise", "consider"] | None = Field(
        default=None,
        description=(
            '"raise" for at most two measures the meeting should take up at this '
            'stage; "consider" for the rest. The application keeps at most two.'
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def withheld_area_has_no_wording(cls, data):
        # Withheld points are never ready-to-paste, so any wording is dropped.
        if isinstance(data, dict) and str(data.get("sensitivity", "")) in {
            "withhold", SensitivityCategory.WITHHOLD
        }:
            data = {**data, "illustrative_wording": ""}
        return data

    @field_validator(
        "priority_area_id",
        "heading",
        "assessment",
        "why_it_matters",
        "recommended_action",
    )
    @classmethod
    def requires_nonblank_narrative(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Narrative review fields")

    @field_validator("evidence_ids")
    @classmethod
    def requires_nonblank_evidence_ids(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _requires_nonblank_items(value, "Evidence identifiers")

    @field_validator("comment_reference")
    @classmethod
    def rejects_blank_comment_reference(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _requires_nonblank_text(value, "Comment reference")


class PeerEmailComment(FrozenModel):
    heading: ReviewNarrative = Field(max_length=200)
    text: ReviewNarrative = Field(max_length=3000)
    priority_area_ids: tuple[ReviewNarrative, ...] = Field(min_length=1)
    tier: Literal["tier_1", "tier_2"] | None = None

    @field_validator("heading", "text")
    @classmethod
    def nonblank_text(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Email comment")

    @field_validator("priority_area_ids")
    @classmethod
    def nonblank_priority_ids(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _requires_nonblank_items(value, "Email priority references")


class PeerEmailDraft(FrozenModel):
    opening: ReviewNarrative = Field(max_length=1800)
    comments: tuple[PeerEmailComment, ...] = Field(max_length=10)

    @field_validator("opening")
    @classmethod
    def nonblank_opening(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Email opening")


class DocumentCoverage(FrozenModel):
    primary_document: str
    package_documents: tuple[str, ...] = ()
    context_documents: tuple[str, ...] = ()
    coverage_note: str

    @field_validator("primary_document", "coverage_note")
    @classmethod
    def requires_nonblank_coverage_text(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Document coverage fields")

    @field_validator("package_documents", "context_documents")
    @classmethod
    def rejects_blank_document_entries(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _requires_nonblank_items(value, "Document coverage entries")


class DiagnosticProvenance(FrozenModel):
    """Application-owned publication month and its supporting document location."""

    document_title: str
    publication_date: date | None = None
    date_basis: Literal["cover", "publication_statement", "unestablished"] = "unestablished"
    locator: EvidenceLocator | None = None

    @model_validator(mode="after")
    def requires_supported_publication_month(self) -> DiagnosticProvenance:
        if self.publication_date is None:
            if self.date_basis != "unestablished" or self.locator is not None:
                raise ValueError("Unknown publication dates must remain unestablished.")
        elif (
            self.date_basis == "unestablished"
            or self.locator is None
            or self.locator.document_title != self.document_title
            or self.publication_date.day != 1
        ):
            raise ValueError("Publication months require their document location.")
        return self


class RunMetadata(FrozenModel):
    run_id: str
    created_at: datetime
    review_stage: str
    diagnostic_mode: DiagnosticMode
    app_release: str
    schema_version: str
    rubric_version: str
    prompt_bundle_version: str
    registry_versions: dict[str, str]
    model_id: str
    current_evidence_tier: CurrentEvidenceTier = CurrentEvidenceTier.FULL
    current_evidence_limitation: str | None = None
    source_scan_at: datetime | None = None
    output_language: Literal["en"] = "en"
    detail_level: DetailLevel = DetailLevel.STANDARD
    document_fingerprints: dict[str, str] = Field(
        default_factory=lambda: ImmutableRegistryVersions({})
    )
    registry_bundle_hash: str = ""
    guidance_hash: str = ""
    prompt_hashes: dict[str, str] = Field(default_factory=lambda: ImmutableRegistryVersions({}))
    validation_outcomes: tuple[str, ...] = ()
    correction_ids: tuple[str, ...] = ()
    parent_run_id: str | None = None
    repair_count: int = Field(default=0, ge=0, le=1)
    diagnostic_provenance: DiagnosticProvenance | None = None
    research_diagnostics: dict[str, Any] | None = None
    digest_exclusions: tuple[dict[str, str], ...] = ()

    @field_validator("document_fingerprints", "prompt_hashes")
    @classmethod
    def freezes_content_hashes(cls, value: dict[str, str]) -> dict[str, str]:
        return ImmutableRegistryVersions(value)

    @field_validator("registry_versions")
    @classmethod
    def freezes_registry_versions(cls, value: dict[str, str]) -> dict[str, str]:
        return ImmutableRegistryVersions(value)

    @model_validator(mode="after")
    def validates_current_evidence_status(self) -> RunMetadata:
        if self.current_evidence_tier is CurrentEvidenceTier.FULL:
            if self.current_evidence_limitation is not None:
                raise ValueError(
                    "current_evidence_limitation must be None for full current evidence."
                )
        elif self.current_evidence_limitation is None or not self.current_evidence_limitation.strip():
            raise ValueError(
                "current_evidence_limitation must be nonblank for reduced or document-led evidence."
            )
        return self


class EvidencePack(FrozenModel):
    metadata: RunMetadata
    evidence: tuple[EvidenceItem, ...]
    diagnostic_entries: tuple[DiagnosticEntry, ...]
    user_corrections: tuple[UserCorrection, ...] = ()
    warnings: tuple[str, ...] = ()


class ReviewResult(FrozenModel):
    metadata: RunMetadata
    overall_read: str
    alignment_readout: str
    strategy_readout: str
    revision_summary: tuple[RevisionSummaryItem, ...]
    priority_areas: tuple[PriorityArea, ...]
    rra_driver_assessments: tuple[RRADriverAssessment, ...] = ()
    fcv_strategy_assessments: tuple[FCVStrategyAssessment, ...]
    institutional_referral_ids: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    document_coverage: DocumentCoverage
    core_findings: tuple[CoreFinding, ...] = ()
    proposed_context_framing: ContextFraming | None = None
    corporate_checkpoints: CorporateCheckpoints | None = None
    cmu_downstream_notes: tuple[CmuDownstreamNote, ...] = ()
    section_segues: SectionSegues | None = None
    readout_overview: str = Field(
        default="",
        max_length=1600,
        description=(
            "Two paragraphs (110-140 words) for the five-minute readout, written for "
            "the meeting chair. Closely linked to overall_read but never repeating "
            "any of its sentences."
        ),
    )
    before_review: BeforeReview | None = None
    review_close: str = Field(
        default="",
        max_length=3000,
        description=(
            "Three paragraphs closing the detailed note under the stage heading: the "
            "shared aim; questions the meeting should answer and edits by priority "
            "number; what can follow and who picks it up."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def caps_raise_emphasis(cls, data):
        return _cap_raise_emphasis(data)

    @field_validator("overall_read")
    @classmethod
    def requires_nonblank_overall_read(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Overall read")

    @field_validator("alignment_readout", "strategy_readout")
    @classmethod
    def requires_nonblank_readout(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Review readout")


class ReviewDraft(FrozenModel):
    """Model-authored review content; authoritative run metadata is attached locally."""

    overall_read: ReviewNarrative
    alignment_readout: ReviewNarrative
    strategy_readout: ReviewNarrative
    revision_summary: tuple[RevisionSummaryItem, ...]
    priority_areas: tuple[PriorityArea, ...]
    rra_driver_assessments: tuple[RRADriverAssessment, ...] = ()
    fcv_strategy_assessments: tuple[FCVStrategyAssessment, ...]
    institutional_referral_ids: tuple[str, ...]
    limitations: tuple[str, ...]
    coverage_note: ReviewNarrative
    core_findings: tuple[CoreFinding, ...] = ()
    proposed_context_framing: ContextFraming | None = None
    corporate_checkpoints: CorporateCheckpoints | None = None
    cmu_downstream_notes: tuple[CmuDownstreamNote, ...] = ()
    section_segues: SectionSegues | None = None
    readout_overview: str = Field(
        default="",
        max_length=1600,
        description=(
            "Two paragraphs (110-140 words) for the five-minute readout, written for "
            "the meeting chair. Closely linked to overall_read but never repeating "
            "any of its sentences."
        ),
    )
    before_review: BeforeReview | None = None
    review_close: str = Field(
        default="",
        max_length=3000,
        description=(
            "Three paragraphs closing the detailed note under the stage heading: the "
            "shared aim; questions the meeting should answer and edits by priority "
            "number; what can follow and who picks it up."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def caps_raise_emphasis(cls, data):
        return _cap_raise_emphasis(data)

    @field_validator("overall_read", "coverage_note")
    @classmethod
    def requires_nonblank_draft_text(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Review draft text")

    @field_validator("alignment_readout", "strategy_readout")
    @classmethod
    def requires_nonblank_readout(cls, value: str) -> str:
        return _requires_nonblank_text(value, "Review readout")

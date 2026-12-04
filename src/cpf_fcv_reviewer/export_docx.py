from __future__ import annotations

import re
from copy import deepcopy
from datetime import UTC, datetime
from io import BytesIO

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.text.paragraph import Paragraph

from .contracts import (
    AssessmentConfidence,
    AssessmentStatus,
    DiagnosticMode,
    EvidenceItem,
    EvidenceLocator,
    FCVStrategicShift,
    ReviewResult,
)
from .email_draft import FALLBACK_NOTICE
from .prior_comments import PriorCommentReport
from .public_research import is_standard_trusted_host
from .review_profiles import (
    CORE_QUESTION_EXPLANATIONS,
    document_type_label,
    emphasis_label,
    stage_close_label,
)

BLUE = RGBColor(0x15, 0x39, 0x56)
DARK_BLUE = RGBColor(0x15, 0x39, 0x56)
MUTED = RGBColor(0x66, 0x70, 0x85)
BLACK = RGBColor(0, 0, 0)
ADVISORY_NOTE = (
    "Be aware: LLMs are not magic, and neither is the CPF Screener. "
    "This language model gives advice based on supplied documents, guidance and the evidence "
    "it has retrieved, and it can be wrong. Treat all findings, dates and suggestions as advisory. "
    "References to WBG policies, instruments or procedures should be verified with OPCS. "
    "Consult a country or FCV expert and relevant OPCS human experts."
)
RECOMMENDATION_NOTE = (
    "Recommendations may go beyond what is feasible at the selected review stage or miss country "
    "realities the tool cannot see. Use your judgment to select the few comments that matter and "
    "adapt them to the scope for change. You are responsible for the final review comments; "
    "there is no obligation to use every recommendation."
)

PAGE_WIDTH_DXA = 9360
LIST_TEXT_INDENT_DXA = 720
LIST_HANGING_DXA = 360
APPLICATION_AUTHOR = "CPF Screener"
ASSESSMENT_STATUS_LABELS = {
    AssessmentStatus.ALIGNED: "Aligned",
    AssessmentStatus.PARTIALLY_ALIGNED: "Partially aligned",
    AssessmentStatus.NOT_EVIDENCED: "Not evidenced",
    AssessmentStatus.NOT_ASSESSABLE: "Not assessable",
}
ASSESSMENT_CONFIDENCE_LABELS = {
    AssessmentConfidence.HIGH: "High",
    AssessmentConfidence.MEDIUM: "Medium",
    AssessmentConfidence.LOW: "Low",
}
STRATEGIC_SHIFT_LABELS = {
    FCVStrategicShift.ANTICIPATE_BETTER: "Anticipate better",
    FCVStrategicShift.DIFFERENTIATED_APPROACH: "Differentiated approach",
    FCVStrategicShift.ONE_WBG_JOBS: "One WBG approach to jobs",
    FCVStrategicShift.TOOLKIT_PARTNERSHIPS_STAFFING: (
        "Toolkit, partnerships, and staffing"
    ),
}


FIT_HEADING = "Fit with the country's fragility context and the FCV Strategy"


def fit_heading(country: str = "") -> str:
    """Name the country when the application knows it."""
    name = " ".join((country or "").split())
    if not name:
        return FIT_HEADING
    possessive = f"{name}'" if name.endswith("s") else f"{name}'s"
    return f"Fit with {possessive} fragility context and the FCV Strategy"
FRAMING_ARTICLES = {
    "at_risk": "an at-risk",
    "conflict_affected": "a conflict-affected",
    "in_crisis": "an in-crisis",
    "in_transition": "an in-transition",
}
NO_DETERMINATION_LINE = (
    "This review makes no determination of policy applicability, compliance or eligibility."
)
FIRST_PASS_NOTE = (
    "This note is an AI-assisted first pass for the CPF team and FCV reviewers, "
    "not a review or clearance."
)
BASIS_PURPOSE = (
    "This note gives advisory, evidence-linked observations on how the draft {doc_type} "
    "responds to fragility, conflict and violence, to support expert judgment."
)
ABSENCE_RULE = (
    "Where the note says something is missing, it means it was not found in the "
    "documents supplied."
)
FALLBACK_MODEL_LINE = "Part of this review used a fallback model; quality may differ."
MODEL_NOTE = (
    "The note was drafted by a language model from the documents and sources listed; "
    "check findings, quotations and dates against them."
)
CLOSING_BOUNDARY = (
    "This note is not an official WBG classification and not a compliance, "
    "eligibility, adequacy or clearance decision."
)
NO_EXTERNAL_SOURCES_LINE = "No external public sources are cited in this note."
UNRESOLVED_SOURCES_LINE = (
    "The note cites current-context sources whose details are not available in this "
    "saved session."
)


def rra_alignment_question(document_type: str) -> str:
    return f"How well does the draft {document_type} respond to the RRA and current FCV dynamics?"


def strategy_alignment_question(document_type: str) -> str:
    return (
        f"How does the draft {document_type} contribute to current FCV Strategy priorities?"
    )


EVIDENCE_APPENDIX_HEADING = "Evidence and reproducibility"
EVIDENCE_LOCATIONS_HEADING = "Evidence and document locations"
REPRODUCIBILITY_HEADING = "Reproducibility information"
class EvidenceCompletenessError(ValueError):
    """Raised when a narrative priority area cites unavailable evidence."""


def _set_style_font(style, *, name: str, size: float, color: RGBColor) -> None:
    style.font.name = name
    style.font.size = Pt(size)
    style.font.color.rgb = color
    style.element.rPr.rFonts.set(qn("w:ascii"), name)
    style.element.rPr.rFonts.set(qn("w:hAnsi"), name)


def _set_list_style(style) -> None:
    _set_style_font(style, name="Calibri", size=11, color=BLACK)
    style.paragraph_format.left_indent = Inches(0.5)
    style.paragraph_format.first_line_indent = Inches(-0.25)
    style.paragraph_format.space_before = Pt(0)
    style.paragraph_format.space_after = Pt(8)
    style.paragraph_format.line_spacing = 1.167


def _next_numbering_id(numbering, tag: str, attribute: str) -> int:
    values = [int(element.get(qn(attribute))) for element in numbering.findall(qn(tag))]
    return max(values, default=-1) + 1


def _add_numbering_definition(document: Document, *, fmt: str, level_text: str) -> int:
    numbering = document.part.numbering_part.element
    if fmt == "bullet":
        level_text = "•"
    marker = {"decimal": "C0F00001", "bullet": "C0F00002"}[fmt]
    for abstract in numbering.findall(qn("w:abstractNum")):
        nsid = abstract.find(qn("w:nsid"))
        if nsid is None or nsid.get(qn("w:val")) != marker:
            continue
        abstract_id = abstract.get(qn("w:abstractNumId"))
        for number in numbering.findall(qn("w:num")):
            reference = number.find(qn("w:abstractNumId"))
            if reference is not None and reference.get(qn("w:val")) == abstract_id:
                return int(number.get(qn("w:numId")))

    abstract_id = _next_numbering_id(numbering, "w:abstractNum", "w:abstractNumId")
    num_id = _next_numbering_id(numbering, "w:num", "w:numId")

    abstract = OxmlElement("w:abstractNum")
    abstract.set(qn("w:abstractNumId"), str(abstract_id))
    nsid = OxmlElement("w:nsid")
    nsid.set(qn("w:val"), marker)
    abstract.append(nsid)
    multi_level = OxmlElement("w:multiLevelType")
    multi_level.set(qn("w:val"), "singleLevel")
    abstract.append(multi_level)

    level = OxmlElement("w:lvl")
    level.set(qn("w:ilvl"), "0")
    start = OxmlElement("w:start")
    start.set(qn("w:val"), "1")
    level.append(start)
    num_fmt = OxmlElement("w:numFmt")
    num_fmt.set(qn("w:val"), fmt)
    level.append(num_fmt)
    lvl_text = OxmlElement("w:lvlText")
    lvl_text.set(qn("w:val"), level_text)
    level.append(lvl_text)
    lvl_jc = OxmlElement("w:lvlJc")
    lvl_jc.set(qn("w:val"), "left")
    level.append(lvl_jc)
    paragraph_properties = OxmlElement("w:pPr")
    tabs = OxmlElement("w:tabs")
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "num")
    tab.set(qn("w:pos"), str(LIST_TEXT_INDENT_DXA))
    tabs.append(tab)
    paragraph_properties.append(tabs)
    indent = OxmlElement("w:ind")
    indent.set(qn("w:left"), str(LIST_TEXT_INDENT_DXA))
    indent.set(qn("w:hanging"), str(LIST_HANGING_DXA))
    paragraph_properties.append(indent)
    level.append(paragraph_properties)
    abstract.append(level)
    numbering.append(abstract)

    number = OxmlElement("w:num")
    number.set(qn("w:numId"), str(num_id))
    abstract_reference = OxmlElement("w:abstractNumId")
    abstract_reference.set(qn("w:val"), str(abstract_id))
    number.append(abstract_reference)
    numbering.append(number)
    return num_id


def _apply_num_id(paragraph, num_id: int) -> None:
    paragraph_properties = paragraph._p.get_or_add_pPr()
    num_properties = paragraph_properties.find(qn("w:numPr"))
    if num_properties is None:
        num_properties = OxmlElement("w:numPr")
        paragraph_properties.append(num_properties)
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    num_id_element = OxmlElement("w:numId")
    num_id_element.set(qn("w:val"), str(num_id))
    num_properties.extend((ilvl, num_id_element))


def _add_list_paragraph(document: Document, text: str, *, style_name: str, num_id: int):
    paragraph = document.add_paragraph(text, style=style_name)
    _apply_num_id(paragraph, num_id)
    return paragraph


def _add_page_field(paragraph) -> None:
    for field_type in ("begin", "separate", "end"):
        run = paragraph.add_run()
        run.font.name = "Calibri"
        run.font.size = Pt(8.5)
        run.font.color.rgb = MUTED
        field = OxmlElement("w:fldChar")
        field.set(qn("w:fldCharType"), field_type)
        run._r.append(field)
        if field_type == "begin":
            instruction_run = paragraph.add_run()
            instruction_run.font.name = "Calibri"
            instruction_run.font.size = Pt(8.5)
            instruction_run.font.color.rgb = MUTED
            instruction = OxmlElement("w:instrText")
            instruction.set(qn("xml:space"), "preserve")
            instruction.text = " PAGE "
            instruction_run._r.append(instruction)
        elif field_type == "separate":
            result_run = paragraph.add_run("1")
            result_run.font.name = "Calibri"
            result_run.font.size = Pt(8.5)
            result_run.font.color.rgb = MUTED


def _configure_document(document: Document, *, created_at: datetime) -> tuple[int, int]:
    section = document.sections[0]
    document.settings.odd_and_even_pages_header_footer = False
    section.different_first_page_header_footer = False
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0)
    section.footer_distance = Inches(0.492)

    normal = document.styles["Normal"]
    _set_style_font(normal, name="Calibri", size=11, color=BLACK)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1

    timestamp = created_at
    if timestamp.tzinfo is not None:
        timestamp = timestamp.astimezone(UTC).replace(tzinfo=None)
    properties = document.core_properties
    properties.author = APPLICATION_AUTHOR
    properties.last_modified_by = APPLICATION_AUTHOR
    properties.created = timestamp
    properties.modified = timestamp

    title = document.styles["Title"]
    _set_style_font(title, name="Calibri", size=23, color=BLACK)
    title.paragraph_format.space_before = Pt(0)
    title.paragraph_format.space_after = Pt(8)
    for border in title.element.xpath("./w:pPr/w:pBdr"):
        border.getparent().remove(border)

    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = document.styles[name]
        _set_style_font(style, name="Calibri", size=size, color=color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.line_spacing = 1.1
        style.paragraph_format.keep_with_next = True

    for name in ("CPF Decimal List", "CPF Bullet List"):
        if name in document.styles:
            style = document.styles[name]
        else:
            style = document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        _set_list_style(style)

    revision_num_id = _add_numbering_definition(document, fmt="decimal", level_text="%1.")
    limitation_num_id = _add_numbering_definition(
        document,
        fmt="bullet",
        level_text="•",
    )

    header = section.header.paragraphs[0]
    header.text = "CPF FCV REVIEW | ADVISORY FIRST PASS"
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    header.paragraph_format.space_after = Pt(0)
    for run in header.runs:
        run.font.name = "Calibri"
        run.font.size = Pt(8.5)
        run.font.color.rgb = MUTED

    footer = section.footer.paragraphs[0]
    footer.clear()
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    footer.paragraph_format.space_before = Pt(0)
    label = footer.add_run("CPF FCV review | Page ")
    label.font.name = "Calibri"
    label.font.size = Pt(8.5)
    label.font.color.rgb = MUTED
    _add_page_field(footer)
    # Explicit even-page content also avoids workstation-template substitutions.
    even_footer = section.even_page_footer.paragraphs[0]
    even_footer._p.getparent().replace(even_footer._p, deepcopy(footer._p))

    return revision_num_id, limitation_num_id


def target_text(locator: EvidenceLocator) -> str:
    parts = [locator.document_title]
    if locator.page is not None:
        parts.append(f"page {locator.page}")
    if locator.heading:
        parts.append(locator.heading)
    if locator.element:
        parts.append(locator.element)
    return " | ".join(dict.fromkeys(parts))


def _evidence_type_label(item: EvidenceItem) -> str:
    return {
        "current_context": "Current context",
        "registry_language": "Registry language",
        "user_correction": "User correction",
        "analytical_inference": "Analytical inference",
        "document_fact": "Document source",
    }.get(item.evidence_type, "Source")


def current_context_chip_label(verification: str) -> str:
    return {
        "verified": "Verified",
        "partially_verified": "Partially verified — verify before use",
        "unverified": "Unverified — verify before use",
    }.get(verification, "Unverified — verify before use")


def current_context_banner_text() -> str:
    return "AI-generated from trusted sources — verify before use."


def locator_text(item: EvidenceItem) -> str:
    parts = []
    if item.evidence_type == "current_context":
        parts.append(_evidence_type_label(item))
    if item.locator is not None:
        parts.append(target_text(item.locator))
    if item.source_url:
        parts.append(item.source_url)
    if not parts:
        parts.append(_evidence_type_label(item))
    if item.evidence_type == "current_context":
        parts.append(current_context_chip_label(item.verification))
    return " | ".join(parts)


def evidence_excerpt(item: EvidenceItem) -> str:
    if item.evidence_type == "current_context":
        return item.text
    return item.locator.excerpt if item.locator is not None else item.text


def validate_evidence_completeness(
    result: ReviewResult,
    evidence: dict[str, EvidenceItem],
) -> None:
    missing = [
        (area.priority_area_id, evidence_id)
        for area in result.priority_areas
        for evidence_id in area.evidence_ids
        if evidence_id not in evidence
    ]
    if missing:
        details = ", ".join(
            f"{priority_area_id}: {evidence_id}"
            for priority_area_id, evidence_id in missing
        )
        raise EvidenceCompletenessError(
            f"Missing evidence for priority area citations: {details}."
        )

    missing_assessments = [
        ("RRA", assessment.assessment_id, evidence_id)
        for assessment in result.rra_driver_assessments
        for evidence_id in assessment.evidence_ids
        if evidence_id not in evidence
    ]
    missing_assessments.extend(
        ("Strategy", assessment.assessment_id, evidence_id)
        for assessment in result.fcv_strategy_assessments
        for evidence_id in assessment.evidence_ids
        if evidence_id not in evidence
    )
    missing_assessments.extend(
        ("Core", finding.question.value, evidence_id)
        for finding in result.core_findings
        for evidence_id in finding.evidence_ids
        if evidence_id not in evidence
    )
    if result.proposed_context_framing is not None:
        missing_assessments.extend(
            ("Framing", "context", evidence_id)
            for evidence_id in result.proposed_context_framing.evidence_ids
            if evidence_id not in evidence
        )
    if result.corporate_checkpoints is not None:
        missing_assessments.extend(
            ("CorporateCheckpoint", "ida21_fcv_policy_commitment", evidence_id)
            for evidence_id in result.corporate_checkpoints.ida21_fcv_policy_commitment.evidence_ids
            if evidence_id not in evidence
        )
        missing_assessments.extend(
            ("CorporateCheckpoint", "fcv_envelope_alignment", evidence_id)
            for evidence_id in result.corporate_checkpoints.fcv_envelope_alignment.evidence_ids
            if evidence_id not in evidence
        )
    for index, note in enumerate(result.cmu_downstream_notes, start=1):
        missing_assessments.extend(
            ("CmuDownstreamNote", f"note-{index}", evidence_id)
            for evidence_id in note.evidence_ids
            if evidence_id not in evidence
        )
    if missing_assessments:
        details = "; ".join(
            f"{kind} {assessment_id}: {evidence_id}"
            for kind, assessment_id, evidence_id in missing_assessments
        )
        raise EvidenceCompletenessError(
            f"Missing evidence for assessment citations: {details}"
        )


def _sentence_parts(text: str) -> tuple[str, ...]:
    normalized = " ".join(str(text).split())
    if not normalized:
        return ()

    parts: list[str] = []
    start = 0
    for match in re.finditer(r"[.!?](?=[\"')\]]?(?:\s|$))", normalized):
        end = match.end()
        sentence = normalized[start:end].strip()
        if sentence:
            parts.append(sentence)
        start = end
    trailing = normalized[start:].strip()
    if trailing:
        parts.append(trailing)
    return tuple(parts)


def _readable_chunks(text: str) -> tuple[str, ...]:
    # Preserve authored arguments; sentence counts do not define paragraphs.
    return tuple(block.strip() for block in re.split(r"\n\s*\n", str(text)) if block.strip())


def _append_inline_prose(paragraph, text: str) -> None:
    # Only intentional emphasis is bold, never an arbitrary first sentence.
    text = re.sub(r"^#{1,6}\s+", "", text)
    for part in re.split(r"(\*\*[^*]+\*\*)", text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            paragraph.add_run(part[2:-2]).bold = True
        else:
            paragraph.add_run(part)


def _add_readable_paragraph(
    document: Document,
    text: str,
    *,
    style_name: str | None = None,
    num_id: int | None = None,
    lead_bold: bool = False,
) -> tuple:
    chunks = _readable_chunks(text) or ("",)
    paragraphs = []
    for chunk in chunks:
        paragraph = (
            document.add_paragraph(style=style_name)
            if style_name is not None
            else document.add_paragraph()
        )
        if num_id is not None:
            _apply_num_id(paragraph, num_id)
        sentences = _sentence_parts(chunk) if lead_bold and "**" not in chunk else ()
        if len(sentences) >= 2:
            paragraph.add_run(sentences[0]).bold = True
            paragraph.add_run(" " + " ".join(sentences[1:]))
        else:
            _append_inline_prose(paragraph, chunk)
        paragraphs.append(paragraph)
    return tuple(paragraphs)


def _add_labelled_paragraph(document: Document, label: str, value: str) -> None:
    chunks = _readable_chunks(value) or ("",)
    for index, chunk in enumerate(chunks):
        paragraph = document.add_paragraph()
        if index == 0:
            paragraph.add_run(f"{label}: ").bold = True
        _append_inline_prose(paragraph, chunk)


def _add_readable_list_paragraph(
    document: Document,
    text: str,
    *,
    style_name: str,
    num_id: int,
) -> None:
    for chunk in _readable_chunks(text) or ("",):
        paragraph = document.add_paragraph(style=style_name)
        _apply_num_id(paragraph, num_id)
        _append_inline_prose(paragraph, chunk)



def _add_assessment_evidence(
    document: Document,
    evidence_ids: tuple[str, ...],
    evidence: dict[str, EvidenceItem],
) -> None:
    del evidence
    if not evidence_ids:
        document.add_paragraph(
            "No supporting evidence was recorded for this assessment."
        )
    return


def _add_rra_assessments(
    document: Document,
    result: ReviewResult,
) -> None:
    document.add_heading("RRA driver-to-response assessment", level=2)
    if not result.rra_driver_assessments:
        message = (
            "No current RRA was supplied; RRA alignment was not assessed."
            if result.metadata.diagnostic_mode is DiagnosticMode.LIMITED_FRAMING
            else "No RRA alignment assessments were returned for this review."
        )
        document.add_paragraph(message)
        return
    for index, assessment in enumerate(result.rra_driver_assessments, start=1):
        document.add_heading(f"RRA driver {index}", level=3)
        standing = (
            f"{ASSESSMENT_STATUS_LABELS[assessment.status]} - "
            f"{ASSESSMENT_CONFIDENCE_LABELS[assessment.confidence]} confidence"
        )
        for label, value in (
            ("Driver", assessment.driver),
            ("CPF response", assessment.cpf_response),
            ("Remaining gap", assessment.remaining_gap),
            ("Status and confidence", standing),
        ):
            _add_labelled_paragraph(document, label, value)


def _add_strategy_assessments(
    document: Document,
    result: ReviewResult,
) -> None:
    document.add_heading("2026-2030 FCV Strategy alignment", level=2)
    if not result.fcv_strategy_assessments:
        document.add_paragraph(
            "No FCV Strategy alignment assessments were returned for this review."
        )
        return
    for assessment in result.fcv_strategy_assessments:
        shift = STRATEGIC_SHIFT_LABELS[assessment.strategic_shift]
        document.add_heading(shift, level=3)
        standing = (
            f"{ASSESSMENT_STATUS_LABELS[assessment.status]} - "
            f"{ASSESSMENT_CONFIDENCE_LABELS[assessment.confidence]} confidence"
        )
        for label, value in (
            ("Strategic shift", shift),
            ("Assessment", assessment.assessment),
            ("Status and confidence", standing),
        ):
            _add_labelled_paragraph(document, label, value)


def _add_evidence_register(
    document: Document,
    result: ReviewResult,
    evidence: dict[str, EvidenceItem],
) -> None:
    references: dict[str, list[str]] = {}

    def register(evidence_ids: tuple[str, ...], used_for: str) -> None:
        for evidence_id in evidence_ids:
            references.setdefault(evidence_id, []).append(used_for)

    for index, assessment in enumerate(result.rra_driver_assessments, start=1):
        register(assessment.evidence_ids, f"RRA driver {index}: {assessment.driver}")
    for assessment in result.fcv_strategy_assessments:
        shift = STRATEGIC_SHIFT_LABELS[assessment.strategic_shift]
        register(assessment.evidence_ids, f"FCV Strategy: {shift}")
    for area in result.priority_areas:
        register(area.evidence_ids, f"Priority area: {area.heading}")

    if not references:
        document.add_paragraph("No evidence citations were recorded for the visible findings.")
        return

    current_context_banner_emitted = False
    for number, (evidence_id, used_for) in enumerate(references.items(), start=1):
        item = evidence[evidence_id]
        if item.evidence_type == "current_context" and not current_context_banner_emitted:
            document.add_paragraph(current_context_banner_text())
            current_context_banner_emitted = True
        _add_labelled_paragraph(document, "Evidence reference", str(number))
        _add_labelled_paragraph(document, "Used for", "; ".join(dict.fromkeys(used_for)))
        _add_labelled_paragraph(document, "Source", locator_text(item))
        _add_labelled_paragraph(document, "Excerpt", evidence_excerpt(item))

def _add_coverage(document: Document, result: ReviewResult) -> None:
    coverage = result.document_coverage
    _add_labelled_paragraph(document, "Primary document", coverage.primary_document)
    _add_labelled_paragraph(
        document,
        "Package documents",
        ", ".join(coverage.package_documents or ("None supplied",)),
    )
    _add_labelled_paragraph(
        document,
        "Context documents",
        ", ".join(coverage.context_documents or ("None supplied",)),
    )
    _add_labelled_paragraph(document, "Coverage note", coverage.coverage_note)


def _add_reproducibility_metadata(document: Document, result: ReviewResult) -> None:
    metadata = result.metadata
    for label, value in (
        ("Run", metadata.run_id),
        ("Created", metadata.created_at.isoformat()),
        ("Review stage", metadata.review_stage),
        ("Application", metadata.app_release),
        ("Schema", metadata.schema_version),
        ("Rubric", metadata.rubric_version),
        ("Prompts", metadata.prompt_bundle_version),
        ("Model", metadata.model_id),
        ("Diagnostic mode", metadata.diagnostic_mode.value),
        ("Detail level", metadata.detail_level.value),
        ("Current evidence tier", metadata.current_evidence_tier.value),
        (
            "Current evidence limitation",
            metadata.current_evidence_limitation or "None",
        ),
        ("Repair count", str(metadata.repair_count)),
        (
            "Source scan",
            metadata.source_scan_at.isoformat()
            if metadata.source_scan_at is not None
            else "Not recorded",
        ),
        ("Output language", metadata.output_language),
        ("Registry bundle hash", metadata.registry_bundle_hash),
        ("Guidance hash", metadata.guidance_hash),
    ):
        _add_labelled_paragraph(document, label, value)

    if metadata.parent_run_id is not None:
        _add_labelled_paragraph(document, "Parent run", metadata.parent_run_id)
    for registry_name, version in sorted(metadata.registry_versions.items()):
        _add_labelled_paragraph(document, f"Registry {registry_name}", version)
    for document_name, fingerprint in sorted(metadata.document_fingerprints.items()):
        _add_labelled_paragraph(document, f"Document {document_name}", fingerprint)
    for prompt_name, prompt_digest in sorted(metadata.prompt_hashes.items()):
        _add_labelled_paragraph(document, f"Prompt {prompt_name}", prompt_digest)
    for outcome in metadata.validation_outcomes:
        _add_labelled_paragraph(document, "Validation", outcome)
    for correction_id in metadata.correction_ids:
        _add_labelled_paragraph(document, "Correction", correction_id)


def _shade_paragraph(paragraph, fill: str, *, accent: bool = False) -> None:
    properties = paragraph._p.get_or_add_pPr()
    shade = OxmlElement("w:shd")
    shade.set(qn("w:fill"), fill)
    properties.append(shade)
    if accent:
        borders = OxmlElement("w:pBdr")
        left = OxmlElement("w:left")
        for key, value in {"val": "single", "sz": "16", "space": "8", "color": "13A6A4"}.items():
            left.set(qn(f"w:{key}"), value)
        borders.append(left)
        properties.append(borders)
    paragraph.paragraph_format.left_indent = Inches(0.12)
    paragraph.paragraph_format.right_indent = Inches(0.12)
    paragraph.paragraph_format.space_before = Pt(8)
    paragraph.paragraph_format.space_after = Pt(10)


def _apply_report_layout(document: Document, *, created_at: datetime) -> None:
    """Apply a restrained editorial layout without changing assessment content."""
    for paragraph in document.paragraphs:
        paragraph.paragraph_format.widow_control = True
        if paragraph.style.name == "Title":
            for border in paragraph._p.xpath("./w:pPr/w:pBdr"):
                border.getparent().remove(border)
            paragraph.paragraph_format.space_after = Pt(4)
            subtitle = OxmlElement("w:p")
            paragraph._p.addnext(subtitle)
            line = Paragraph(subtitle, paragraph._parent)
            run = line.add_run(f"FULL ASSESSMENT  |  {created_at.strftime('%d %B %Y')}")
            run.font.name = "Calibri"
            run.font.size = Pt(9)
            run.font.bold = True
            run.font.color.rgb = DARK_BLUE
            line.paragraph_format.space_after = Pt(12)
        elif paragraph.text in (ADVISORY_NOTE, FIRST_PASS_NOTE, RECOMMENDATION_NOTE):
            paragraph.paragraph_format.space_after = Pt(14)
            for run in paragraph.runs:
                run.font.size = Pt(9)
                run.font.color.rgb = MUTED
        elif paragraph.style.name == "Heading 1":
            paragraph.paragraph_format.space_before = Pt(18)
        elif paragraph.style.name == "Heading 3":
            _shade_paragraph(paragraph, "F0F4F7")
        elif paragraph.text.startswith("Illustrative wording"):
            _shade_paragraph(paragraph, "F0F4F7", accent=True)
        elif paragraph.text.startswith("Status and confidence:"):
            paragraph.paragraph_format.space_after = Pt(14)
            for run in paragraph.runs:
                run.font.size = Pt(9)
                run.font.color.rgb = DARK_BLUE
        elif paragraph.text.startswith(("Target:", "Comment addressed:")):
            for run in paragraph.runs:
                run.font.size = Pt(9)
                run.font.color.rgb = MUTED
    document.styles["Title"].font.size = Pt(26)
    header = document.sections[0].header.paragraphs[0]
    header.text = "CPF SCREENER  /  EXPERT REVIEW NOTE"
    header.paragraph_format.space_before = Pt(0)
    header.paragraph_format.space_after = Pt(0)
    header.paragraph_format.line_spacing = Pt(42.5)
    # Extend only the shaded header into the page margins. The first-line indent
    # keeps its text aligned with the one-inch body margin.
    header.paragraph_format.left_indent = Inches(-1)
    header.paragraph_format.right_indent = Inches(-1)
    header.paragraph_format.first_line_indent = Inches(1)
    properties = header._p.get_or_add_pPr()
    # Native paragraph shading and a bottom rule repeat without floating objects.
    for existing in properties.xpath("./w:shd | ./w:pBdr"):
        properties.remove(existing)
    shade = OxmlElement("w:shd")
    shade.set(qn("w:val"), "clear")
    shade.set(qn("w:fill"), "153956")
    properties.append(shade)
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, value in {"val": "single", "sz": "18", "space": "1", "color": "13A6A4"}.items():
        bottom.set(qn(f"w:{key}"), value)
    borders.append(bottom)
    properties.append(borders)
    for run in header.runs:
        run.font.name = "Calibri"
        run.font.size = Pt(8)
        run.font.bold = True
        run.font.color.rgb = RGBColor(255, 255, 255)


def _lead_in(document: Document, text: str | None, *, lead_bold: bool) -> None:
    if text and text.strip():
        _add_readable_paragraph(document, text, lead_bold=lead_bold)


_MODE_LABEL_PREFIX = re.compile(
    r"^\s*limited\s+fcv\s+diagnostic[- ]framing(?:\s+assessment)?\s*[:.\-]\s*", re.I
)


def _strip_mode_label(text: str) -> str:
    """Drop a leading limited-framing mode label; Basis and limitations states it."""
    stripped = _MODE_LABEL_PREFIX.sub("", text or "", count=1)
    if stripped == (text or "") or not stripped:
        return text
    return stripped[0].upper() + stripped[1:]


def _framing_rationale(rationale: str) -> str:
    """Drop rationale sentences that repeat the fixed classification caveat."""
    sentences = re.split(r"(?<=[.!?])\s+", rationale.strip())
    return " ".join(
        s for s in sentences if not re.search(r"official\s+(?:\w+\s+)?classification", s, re.I)
    )


def _framing_paragraph(result: ReviewResult) -> str | None:
    framing = result.proposed_context_framing
    if framing is None or framing.category == "undetermined":
        return None
    label = FRAMING_ARTICLES[framing.category]
    rationale = _framing_rationale(framing.rationale)
    if framing.origin == "coordinator_override":
        plain = label.split(" ", 1)[1]
        return (
            f"The coordinator asked for this review to use the {plain} framing. "
            f"{rationale} This is a suggested designation to frame the AI "
            "analysis, not an official classification."
        )
    return (
        f"As part of this AI review, the country was assessed as {label} setting. "
        f"{rationale} This is a suggested designation to frame the AI analysis, "
        "not an official classification."
    )


def _add_basis_paragraph(document: Document, label: str, text: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.add_run(f"{label} ").bold = True
    paragraph.add_run(" ".join(text.split()))


def cited_evidence_ids(result: ReviewResult) -> set[str]:
    """Every evidence ID the review itself cites, in any structured field."""
    cited: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "evidence_ids" and isinstance(value, (list, tuple)):
                    cited.update(str(item) for item in value)
                else:
                    walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(result.model_dump(mode="json", exclude={"metadata", "document_coverage"}))
    return cited


def cited_external_sources(
    result: ReviewResult, evidence: dict[str, EvidenceItem]
) -> tuple[list[EvidenceItem], bool]:
    """Return the cited current-context sources, deduplicated, and whether any
    cited current-context evidence lacks its source details."""
    cited = cited_evidence_ids(result)
    sources: dict[tuple[str, str], EvidenceItem] = {}
    for evidence_id in sorted(cited):
        item = evidence.get(evidence_id)
        if item is None or item.evidence_type != "current_context":
            continue
        key = ((item.source_url or "").strip(), (item.source_title or item.text[:60]).strip())
        sources.setdefault(key, item)
    unresolved = any(
        evidence_id.startswith("current-") and evidence_id not in evidence
        for evidence_id in cited
    )
    return list(sources.values()), unresolved


_TELEMETRY_LIMITATIONS = (
    re.compile(r"pages attempted;.*thematic diagnostic synthesis complete\.?\s*$"),
    re.compile(r"distinct URLs? and .* originating publishers? (?:was|were) established"),
)
_FALLBACK_LIMITATION = re.compile(
    r"fallback model|ran on .+ because .+ usage limit", re.I
)
_MODE_LIMITATION = re.compile(
    r"limited fcv diagnostic[- ]framing|rra alignment was not (?:assessed|rated)", re.I
)
_MISSING_LIMITATION = re.compile(
    r"\bnot (?:supplied|available|provided|included)\b|\bunavailable\b"
    r"|\bneither appears\b|\bdoes not appear\b|\bnot among\b"
    r"|\bno\b.+\b(?:was|were) (?:supplied|available|provided)\b",
    re.I,
)
_TIME_LIMITATION = re.compile(
    r"\bdates?\b|\bdated\b|\bundated\b|\bcurrent[- ]context\b|\brecent\b|\btiming\b"
    r"|\bpresent conditions\b|\bpredates?\b|\bpostdates?\b"
    r"|\bcurrent (?:conditions|sources|evidence)\b",
    re.I,
)


# Near-duplicate detection for Basis text. Mirrored in static/app.js
# (BASIS_STOPWORDS, basisTokens, basisNearDuplicate); keep the two in step.
_BASIS_STOPWORDS = frozenset(
    "the and for with that this from were was are not any its into than have has "
    "been which their they them only also more most such over under some other "
    "these those would could should while where when there here each what being "
    "does draft note review".split()
)
_BASIS_NEAR_DUPLICATE = 0.6
# The absence rule and the advisory boundary are stated once by the application;
# drop model restatements.
_ABSENCE_RESTATEMENT = re.compile(
    r"evidence of absence|missing items? (?:are|is) not treated|makes? no determination",
    re.I,
)


def _basis_tokens(text: str) -> frozenset[str]:
    words = re.findall(r"[a-z0-9]+", text.casefold())
    return frozenset(
        w[:-1] if w.endswith("s") and len(w) > 4 else w
        for w in words
        if len(w) > 3 and w not in _BASIS_STOPWORDS
    )


def _basis_clause_tokens(text: str) -> list[frozenset[str]]:
    """Token sets for each sentence and each semicolon clause within it."""
    out: list[frozenset[str]] = []
    for sentence in _basis_sentences(text):
        out.append(_basis_tokens(sentence))
        clauses = [c for c in sentence.split(";") if c.strip()]
        if len(clauses) > 1:
            out.extend(_basis_tokens(c) for c in clauses)
    return out


def _basis_near_duplicate(tokens: frozenset[str], seen: list[frozenset[str]]) -> bool:
    if len(tokens) < 3:
        return False
    return any(
        len(tokens & other) / min(len(tokens), len(other)) >= _BASIS_NEAR_DUPLICATE
        for other in seen
        if len(other) >= 3
    )


def _basis_sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", " ".join(str(text or "").split())) if s]


def basis_coverage_note(result: ReviewResult) -> str:
    """The coverage note with absence-rule restatements and repeated sentences removed."""
    kept: list[str] = []
    seen: list[frozenset[str]] = []
    for sentence in _basis_sentences(result.document_coverage.coverage_note):
        tokens = _basis_tokens(sentence)
        if _ABSENCE_RESTATEMENT.search(sentence) or _basis_near_duplicate(tokens, seen):
            continue
        kept.append(sentence)
        seen.extend(_basis_clause_tokens(sentence))
    return " ".join(kept)


def basis_limitation_groups(
    result: ReviewResult, *, undated_sources: bool = False
) -> dict[str, list[str]]:
    """Sort each limitation once into its Basis part, dropping duplicates,
    near-duplicates of the coverage note or earlier limitations, absence-rule
    restatements and run telemetry. Groups: mode, other, missing, time, fallback."""
    groups: dict[str, list[str]] = {
        "mode": [], "other": [], "missing": [], "time": [], "fallback": [],
    }
    candidates = list(result.limitations)
    if result.metadata.current_evidence_limitation:
        candidates.append(result.metadata.current_evidence_limitation)
    seen: set[str] = set()
    seen_tokens = _basis_clause_tokens(basis_coverage_note(result))
    for raw in candidates:
        entry = " ".join(str(raw or "").split())
        key = entry.casefold()
        if not entry or key in seen or any(p.search(entry) for p in _TELEMETRY_LIMITATIONS):
            continue
        tokens = _basis_tokens(entry)
        if _ABSENCE_RESTATEMENT.search(entry) or (
            not _FALLBACK_LIMITATION.search(entry) and _basis_near_duplicate(tokens, seen_tokens)
        ):
            continue
        seen_tokens.extend(_basis_clause_tokens(entry))
        if undated_sources and entry.startswith("Retrieved ") and (
            "without publication dates" in entry
        ):
            # Each listed source already carries "(page undated)".
            continue
        seen.add(key)
        if _FALLBACK_LIMITATION.search(entry):
            group = "fallback"
        elif _MODE_LIMITATION.search(entry):
            group = "mode"
        elif _MISSING_LIMITATION.search(entry):
            group = "missing"
        elif _TIME_LIMITATION.search(entry):
            group = "time"
        else:
            group = "other"
        groups[group].append(entry)
    return groups


def external_source_line(index: int, item: EvidenceItem) -> str:
    pub = item.source_publisher or "Public source"
    title = item.source_title or item.text[:80]
    when = item.source_date.isoformat() if item.source_date else "page undated"
    line = f"{index}. {pub}: {title} ({when})."
    if item.source_url:
        line += f" {item.source_url}"
        if not is_standard_trusted_host(item.source_url):
            line += " Outside the standard trusted list; verify before use."
    return line


def _add_basis_and_limitations(
    document: Document,
    result: ReviewResult,
    evidence: dict[str, EvidenceItem],
    *,
    bullet_num_id: int,
) -> None:
    document.add_heading("Basis and limitations", level=1)
    doc_type = document_type_label(result.document_coverage.primary_document)
    sources, unresolved = cited_external_sources(result, evidence)
    groups = basis_limitation_groups(
        result, undated_sources=any(item.source_date is None for item in sources)
    )

    def bullets(items: list[str]) -> None:
        for item in items:
            _add_list_paragraph(
                document, item, style_name="CPF Bullet List", num_id=bullet_num_id,
            )

    # 1. Purpose and boundary.
    purpose = [BASIS_PURPOSE.format(doc_type=doc_type), *groups["mode"]]
    _add_basis_paragraph(document, "Purpose and boundary.", " ".join(purpose))
    framing_text = _framing_paragraph(result)
    if framing_text is not None:
        framing = result.proposed_context_framing
        if framing is not None and framing.confidence is AssessmentConfidence.LOW:
            framing_text += " Confidence in this framing is low."
        _add_basis_paragraph(document, "Framing used for this review.", framing_text)

    # 2. Documents reviewed.
    coverage = result.document_coverage
    reviewed = [
        f"Primary draft: {coverage.primary_document}.",
        "Accompanying package documents: "
        + (", ".join(coverage.package_documents) or "none supplied") + ".",
        "Wider contextual documents: "
        + (", ".join(coverage.context_documents) or "none supplied") + ".",
        basis_coverage_note(result),
    ]
    _add_basis_paragraph(document, "Documents reviewed.", " ".join(r for r in reviewed if r))
    bullets(groups["other"])

    # 3. Documents not available, with the absence rule.
    _add_basis_paragraph(
        document, "Documents not available.",
        ABSENCE_RULE if groups["missing"] else f"None noted. {ABSENCE_RULE}",
    )
    bullets(groups["missing"])

    # 4. Time limits.
    if groups["time"]:
        document.add_paragraph().add_run("Time limits.").bold = True
        bullets(groups["time"])

    # 5. External sources, one line each.
    document.add_paragraph().add_run("External sources.").bold = True
    if sources:
        for index, item in enumerate(sources, start=1):
            document.add_paragraph(external_source_line(index, item))
    elif unresolved:
        document.add_paragraph(UNRESOLVED_SOURCES_LINE)
    else:
        document.add_paragraph(NO_EXTERNAL_SOURCES_LINE)

    # 6. Model note.
    model_note = [MODEL_NOTE]
    if groups["fallback"]:
        model_note.append(FALLBACK_MODEL_LINE)
    _add_basis_paragraph(document, "Model note.", " ".join(model_note))

    document.add_paragraph(CLOSING_BOUNDARY)


def _add_illustrative_wording(document: Document, wording: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.add_run("Illustrative wording").bold = True
    paragraph.add_run().add_break()
    paragraph.add_run(" ".join(wording.split())).italic = True


def build_docx(
    result: ReviewResult,
    *,
    evidence: dict[str, EvidenceItem],
    hydrated_referrals: tuple[dict, ...],
    prior_comment_report: PriorCommentReport | None = None,
    review_comments: str = "",
    review_comment_headings: tuple[str, ...] = (),
    comments_stale: bool = False,
    comments_fallback: bool = False,
    country: str = "",
) -> bytes:
    validate_evidence_completeness(result, evidence)
    if prior_comment_report is not None:
        for check in prior_comment_report.checks:
            refs = set((*check.prior_evidence_ids, *check.current_evidence_ids))
            if not refs <= evidence.keys():
                raise EvidenceCompletenessError("Follow-through citations are unavailable.")
    document = Document()
    del hydrated_referrals
    _, bullet_num_id = _configure_document(
        document,
        created_at=result.metadata.created_at,
    )
    doc_type = document_type_label(result.document_coverage.primary_document)
    core = bool(result.core_findings)
    segues = result.section_segues

    document.add_heading("CPF Screener Review", level=0)
    document.add_paragraph(ADVISORY_NOTE)
    document.add_paragraph(FIRST_PASS_NOTE)
    document.add_paragraph(RECOMMENDATION_NOTE)

    document.add_heading("Overall assessment", level=1)
    _add_readable_paragraph(document, result.overall_read, lead_bold=core)
    framing = result.proposed_context_framing
    if framing is not None and not core:
        _add_labelled_paragraph(
            document,
            ("Coordinator FCV Strategy category used for the framing"
             if framing.origin == "coordinator_override"
             else "Proposed FCV Strategy category used for the framing"),
            framing.category.replace("_", " ").capitalize() + ": " + framing.rationale,
        )
    if core:
        document.add_heading(fit_heading(country), level=1)
    elif segues is not None:
        _lead_in(document, segues.rra_and_strategy, lead_bold=False)
    document.add_heading(rra_alignment_question(doc_type), level=2)
    _add_readable_paragraph(
        document, _strip_mode_label(result.alignment_readout), lead_bold=core
    )
    if not core:
        _add_rra_assessments(document, result)
    document.add_heading(strategy_alignment_question(doc_type), level=2)
    _add_readable_paragraph(document, result.strategy_readout, lead_bold=core)
    if not core:
        _add_strategy_assessments(document, result)
    if core:
        document.add_heading("Assessment against the four review questions", level=1)
        for index, finding in enumerate(result.core_findings, start=1):
            document.add_heading(
                f"{index}. {CORE_QUESTION_EXPLANATIONS[finding.question]}",
                level=2,
            )
            _add_readable_paragraph(document, finding.assessment, lead_bold=True)
    if result.corporate_checkpoints is not None:
        checkpoints = result.corporate_checkpoints
        document.add_heading("Corporate checkpoints", level=1)
        if not core and segues is not None:
            _lead_in(document, segues.corporate_checkpoints, lead_bold=False)
        if core and not checkpoints.fcv_envelope_alignment.evidence_ids:
            _add_readable_paragraph(
                document, checkpoints.ida21_fcv_policy_commitment.note, lead_bold=True,
            )
            _add_readable_paragraph(
                document, checkpoints.fcv_envelope_alignment.note, lead_bold=True,
            )
        else:
            document.add_heading("IDA21 FCV Policy Commitment", level=2)
            _add_readable_paragraph(
                document, checkpoints.ida21_fcv_policy_commitment.note, lead_bold=core,
            )
            document.add_heading("FCV Envelope alignment", level=2)
            _add_readable_paragraph(
                document, checkpoints.fcv_envelope_alignment.note, lead_bold=core,
            )

    document.add_heading(
        f"Priority measures to strengthen the draft {doc_type}" if core
        else "Priority areas for strengthening",
        level=1,
    )
    if segues is not None:
        _lead_in(document, segues.priority_measures, lead_bold=core)
    if result.priority_areas:
        for number, area in enumerate(result.priority_areas, start=1):
            heading = document.add_heading(
                f"{number}. {area.heading}" if core else area.heading, level=2,
            )
            label = emphasis_label(result.metadata.review_stage, area.emphasis)
            if label:
                label_run = heading.add_run(f"   {label}")
                label_run.bold = False
                label_run.font.size = Pt(10)
                label_run.font.color.rgb = MUTED
            if core:
                _add_readable_paragraph(
                    document, f"{area.assessment} {area.why_it_matters}", lead_bold=True,
                )
                _add_readable_paragraph(document, area.recommended_action, lead_bold=True)
                if area.illustrative_wording.strip():
                    _add_illustrative_wording(document, area.illustrative_wording)
            else:
                _add_readable_paragraph(document, area.assessment)
                _add_readable_paragraph(document, area.why_it_matters)
                _add_labelled_paragraph(document, "Recommended action", area.recommended_action)
                _add_labelled_paragraph(document, "Target", target_text(area.target_locator))
            if area.comment_reference:
                _add_labelled_paragraph(document, "Comment addressed", area.comment_reference)
    else:
        document.add_paragraph("No priority areas were returned for this review.")
    operations = [
        n for n in result.cmu_downstream_notes if n.category == "downstream_operations"
    ]
    if core and result.review_close.strip():
        close_label = stage_close_label(result.metadata.review_stage)
        document.add_heading(
            f"{close_label} and for operations" if operations else close_label, level=1,
        )
        if operations:
            document.add_heading(close_label, level=2)
        _add_readable_paragraph(document, result.review_close, lead_bold=True)
        if operations:
            document.add_heading("For operations", level=2)
            for item in operations:
                _add_readable_paragraph(document, item.note, lead_bold=True)
    elif result.cmu_downstream_notes:
        if core:
            document.add_heading("Before the meeting and for operations", level=1)
            if segues is not None:
                _lead_in(document, segues.cmu_downstream, lead_bold=True)
            for heading, category in (
                ("Before the meeting", "cmu_check"),
                ("For operations", "downstream_operations"),
            ):
                notes = [n for n in result.cmu_downstream_notes if n.category == category]
                if not notes:
                    continue
                document.add_heading(heading, level=2)
                for item in notes:
                    _add_readable_paragraph(document, item.note, lead_bold=True)
        else:
            document.add_heading("Check with CMU and downstream operational notes", level=1)
            if segues is not None:
                _lead_in(document, segues.cmu_downstream, lead_bold=False)
            for item in result.cmu_downstream_notes:
                document.add_heading(item.title, level=2)
                category_label = (
                    "Check with CMU"
                    if item.category == "cmu_check"
                    else "Downstream operational note"
                )
                _add_labelled_paragraph(document, "Scope", category_label)
                _add_readable_paragraph(document, item.note)
    if prior_comment_report is not None:
        document.add_heading("Earlier comments: follow-through", level=1)
        for check in prior_comment_report.checks:
            document.add_heading(check.comment_label, level=2)
            _add_readable_paragraph(document, check.assessment)
            _add_labelled_paragraph(
                document, "Follow-through", check.status.replace("_", " ").capitalize(),
            )
        _add_readable_paragraph(document, prior_comment_report.coverage_note)

    if review_comments.strip() or comments_fallback or comments_stale:
        document.add_heading("Draft review comments", level=1)
        if comments_fallback:
            document.add_paragraph(FALLBACK_NOTICE)
        if comments_stale:
            document.add_paragraph(
                "These wording edits were made for an earlier assessment. "
                "Compare them with the updated findings before use."
            )
        if review_comments.strip():
            for block in review_comments.split("\n\n"):
                if block.strip() in review_comment_headings:
                    document.add_heading(block.strip(), level=2)
                else:
                    _add_readable_paragraph(document, block)
        else:
            document.add_paragraph("Draft review comments are not available for this assessment.")
    if core:
        _add_basis_and_limitations(document, result, evidence, bullet_num_id=bullet_num_id)

    _apply_report_layout(document, created_at=result.metadata.created_at)

    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def build_email_docx(
    text: str, *, created_at: datetime, stale: bool = False, fallback: bool = False,
) -> bytes:
    """Export the displayed coordinator wording as editable native paragraphs."""
    document = Document()
    _configure_document(document, created_at=created_at)
    document.add_heading("Draft review comments", level=0)
    if fallback:
        document.add_paragraph(FALLBACK_NOTICE)
    document.add_paragraph(ADVISORY_NOTE)
    document.add_paragraph(RECOMMENDATION_NOTE)
    if stale:
        document.add_paragraph(
            "These wording edits were made for an earlier assessment. "
            "Compare them with the updated findings before use."
        )
    for block in text.split("\n\n"):
        document.add_paragraph(block)
    _apply_report_layout(document, created_at=created_at)
    for paragraph in document.paragraphs:
        for run in paragraph.runs:
            if "FULL ASSESSMENT" in run.text:
                run.text = run.text.replace("FULL ASSESSMENT", "DRAFT REVIEW COMMENTS", 1)
    output = BytesIO()
    document.save(output)
    return output.getvalue()

from __future__ import annotations

import re
from copy import deepcopy
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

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

FONT = "Arial"
NAVY_HEX = "002244"
CYAN_HEX = "009FDA"
BODY_HEX = "111827"
GREY_HEX = "5F6B7A"
GREY_LIGHT_HEX = "D9DDE3"
TINT_HEX = "E8F5FC"
AMBER_BG_HEX, AMBER_EDGE_HEX, AMBER_TEXT_HEX = "FFF7E6", "F9AA2A", "4A3000"
BLUE = RGBColor.from_string(NAVY_HEX)
DARK_BLUE = BLUE
CYAN = RGBColor.from_string(CYAN_HEX)
MUTED = RGBColor.from_string(GREY_HEX)
BLACK = RGBColor.from_string(BODY_HEX)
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
WORD_CAUTION_TITLE = "Be aware: LLMs are not magic, and neither is the CPF Screener."
WORD_CAUTION = (
    "This note is an AI-assisted first pass for the CPF team and FCV reviewers, not a "
    "review or clearance. The language model behind it gives advice based on supplied "
    "documents, guidance and the evidence it has retrieved, and it can be wrong. Treat all "
    "findings, dates and "
    "suggestions as advisory, and verify references to WBG policies, instruments or "
    "procedures with OPCS and a country or FCV expert. Select the few recommendations "
    "that matter at this stage; there is no obligation to use every one."
)
BASIS_ANNEX_HEADING = "Annex A. Basis and limitations"
STAGE_DISPLAY_LABELS = {
    "early_drafting": "Early drafting",
    "concept_review": "Concept Review",
    "decision_review": "Decision Review",
    "roc_oc": "ROC/OC",
    "finalization": "Finalization",
    "response_to_comments": "Response to comments",
}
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
    _set_style_font(style, name=FONT, size=10, color=BLACK)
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


def _add_page_field(paragraph, instruction_text: str = "PAGE") -> None:
    for field_type in ("begin", "separate", "end"):
        run = paragraph.add_run()
        run.font.name = FONT
        run.font.size = Pt(7.5)
        run.font.color.rgb = MUTED
        field = OxmlElement("w:fldChar")
        field.set(qn("w:fldCharType"), field_type)
        run._r.append(field)
        if field_type == "begin":
            instruction_run = paragraph.add_run()
            instruction_run.font.name = FONT
            instruction_run.font.size = Pt(7.5)
            instruction_run.font.color.rgb = MUTED
            instruction = OxmlElement("w:instrText")
            instruction.set(qn("xml:space"), "preserve")
            instruction.text = f" {instruction_text} "
            instruction_run._r.append(instruction)
        elif field_type == "separate":
            result_run = paragraph.add_run("1")
            result_run.font.name = FONT
            result_run.font.size = Pt(7.5)
            result_run.font.color.rgb = MUTED


def _configure_document(
    document: Document, *, created_at: datetime, review_stage: str = ""
) -> tuple[int, int]:
    section = document.sections[0]
    document.settings.odd_and_even_pages_header_footer = False
    section.different_first_page_header_footer = False
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.85)
    section.right_margin = Inches(0.9)
    section.bottom_margin = Inches(0.8)
    section.left_margin = Inches(0.9)
    section.header_distance = Inches(0)
    section.footer_distance = Inches(0.35)

    normal = document.styles["Normal"]
    _set_style_font(normal, name=FONT, size=10, color=BLACK)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15

    timestamp = created_at
    if timestamp.tzinfo is not None:
        timestamp = timestamp.astimezone(UTC).replace(tzinfo=None)
    properties = document.core_properties
    properties.author = APPLICATION_AUTHOR
    properties.last_modified_by = APPLICATION_AUTHOR
    properties.created = timestamp
    properties.modified = timestamp

    title = document.styles["Title"]
    _set_style_font(title, name=FONT, size=22, color=BLUE)
    title.paragraph_format.space_before = Pt(0)
    title.paragraph_format.space_after = Pt(8)
    for border in title.element.xpath("./w:pPr/w:pBdr"):
        border.getparent().remove(border)

    for name, size, color, before, after in (
        ("Heading 1", 15, BLUE, 18, 8),
        ("Heading 2", 11, BLUE, 12, 5),
        ("Heading 3", 10.5, DARK_BLUE, 8, 4),
    ):
        style = document.styles[name]
        _set_style_font(style, name=FONT, size=size, color=color)
        style.font.bold = True
        style.font.italic = False
        rfonts = style.element.rPr.rFonts
        for attribute in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rfonts.get(qn(attribute)) is not None:
                del rfonts.attrib[qn(attribute)]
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

    content_width = section.page_width - section.left_margin - section.right_margin
    header = section.header.paragraphs[0]
    header.clear()
    # Normal style: the built-in Header style adds centre and right tab stops.
    header.style = document.styles["Normal"]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    header.paragraph_format.space_before = Pt(28.8)
    header.paragraph_format.space_after = Pt(0)
    header.paragraph_format.line_spacing = 1.0
    header.paragraph_format.tab_stops.add_tab_stop(content_width, alignment=2)
    _styled_run(header, "CPF Screener", 7.5, bold=True, color=CYAN, caps=True, spacing=1)
    _styled_run(header, "   FCV review note", 7.5, color=MUTED)
    stage = STAGE_DISPLAY_LABELS.get(review_stage, "")
    if stage:
        _styled_run(header, f"\t{stage}", 7.5, bold=True, color=MUTED, caps=True, spacing=0.5)
    _paragraph_border(header, "bottom", 4, GREY_LIGHT_HEX, space=4)

    footer = section.footer.paragraphs[0]
    footer.clear()
    footer.style = document.styles["Normal"]
    footer.alignment = WD_ALIGN_PARAGRAPH.LEFT
    footer.paragraph_format.space_before = Pt(0)
    footer.paragraph_format.tab_stops.add_tab_stop(content_width, alignment=2)
    _paragraph_border(footer, "top", 4, GREY_LIGHT_HEX, space=4)
    _styled_run(footer, "CPF FCV review", 7.5, bold=True, color=MUTED, caps=True, spacing=0.5)
    _styled_run(footer, "   |   ", 7.5, color=MUTED)
    _styled_run(
        footer, "AI-assisted output - verify before operational use", 7.5,
        color=MUTED, italic=True,
    )
    _styled_run(footer, "\tPage ", 7.5, color=MUTED)
    _add_page_field(footer)
    _styled_run(footer, " of ", 7.5, color=MUTED)
    _add_page_field(footer, "NUMPAGES")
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


_NON_TERMINAL_ABBREVIATIONS = frozenset(
    {
        "p", "pp", "e.g", "i.e", "no", "nos", "para", "paras", "vs", "etc", "cf",
        "al", "fig", "u.s", "u.k", "u.n", "mr", "mrs", "ms", "dr", "st", "art",
        "sec", "ch", "vol", "approx", "jan", "feb", "mar", "apr", "jun", "jul",
        "aug", "sep", "sept", "oct", "nov", "dec",
    }
)
_SENTENCE_OPENERS = "\"'(“‘["


def _is_sentence_boundary(text: str, mark_index: int, end: int) -> bool:
    """True when the punctuation at mark_index ends a sentence.

    Rejects abbreviations ("p. 14", "e.g. the"), list numerals ("1. Do X") and
    initials, and requires the next sentence to open with a capital, a digit or
    an opening quote or bracket.
    """
    if text[mark_index] == ".":
        token = re.search(r"([A-Za-z0-9.]+)$", text[:mark_index])
        word = token.group(1).casefold() if token else ""
        if word in _NON_TERMINAL_ABBREVIATIONS or word.isdigit() or len(word) == 1:
            return False
    following = text[end:].lstrip()
    if not following:
        return True
    first = following[0]
    return first.isupper() or first.isdigit() or first in _SENTENCE_OPENERS


_PLACEHOLDER_COMMENT_REFERENCE_RE = re.compile(
    r"\b(?:not\s+(?:supplied|provided|available|readable)|no\s+(?:comment|review comments?)\b"
    r"|unavailable|placeholder)",
    re.IGNORECASE,
)


def is_informative_comment_reference(value: str | None) -> bool:
    """False for empty or placeholder references such as 'Comment text not supplied'."""
    text = (value or "").strip()
    return bool(text) and not _PLACEHOLDER_COMMENT_REFERENCE_RE.search(text)


def _sentence_parts(text: str) -> tuple[str, ...]:
    normalized = " ".join(str(text).split())
    if not normalized:
        return ()

    parts: list[str] = []
    start = 0
    for match in re.finditer(r"[.!?](?=[\"')\]]?(?:\s|$))", normalized):
        end = match.end()
        if not _is_sentence_boundary(normalized, match.start(), end):
            continue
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


_XML_ILLEGAL_CHARS_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]"
)


def _xml_safe(value: str) -> str:
    return _XML_ILLEGAL_CHARS_RE.sub("", value)


def _xml_safe_tree(value):
    if isinstance(value, str):
        return _xml_safe(value)
    if isinstance(value, dict):
        return {key: _xml_safe_tree(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(_xml_safe_tree(item) for item in value)
    return value


def _add_readable_paragraph(
    document: Document,
    text: str,
    *,
    style_name: str | None = None,
    num_id: int | None = None,
    lead_bold: bool = False,
) -> tuple:
    chunks = _readable_chunks(_xml_safe(text)) or ("",)
    paragraphs = []
    for chunk in chunks:
        paragraph = (
            document.add_paragraph(style=style_name)
            if style_name is not None
            else document.add_paragraph()
        )
        if num_id is not None:
            _apply_num_id(paragraph, num_id)
        plain_prose = (
            lead_bold
            and "**" not in chunk
            and "\n" not in chunk
            and not re.match(r"\s*(?:[-*•#]|\d+[.)]\s)", chunk)
        )
        sentences = _sentence_parts(chunk) if plain_prose else ()
        if len(sentences) >= 2:
            paragraph.add_run(sentences[0]).bold = True
            paragraph.add_run(" " + " ".join(sentences[1:]))
        else:
            _append_inline_prose(paragraph, chunk)
        paragraphs.append(paragraph)
    return tuple(paragraphs)


def _add_labelled_paragraph(document: Document, label: str, value: str) -> None:
    chunks = _readable_chunks(_xml_safe(value)) or ("",)
    for index, chunk in enumerate(chunks):
        paragraph = document.add_paragraph()
        if index == 0:
            paragraph.add_run(f"{_xml_safe(label)}: ").bold = True
        _append_inline_prose(paragraph, chunk)


def _add_readable_list_paragraph(
    document: Document,
    text: str,
    *,
    style_name: str,
    num_id: int,
) -> None:
    for chunk in _readable_chunks(_xml_safe(text)) or ("",):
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


# Paragraph-property children in schema order; Word rejects out-of-order elements.
_PPR_ORDER = (
    "pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl",
    "numPr", "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens",
    "kinsoku", "wordWrap", "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN",
    "bidi", "adjustRightInd", "snapToGrid", "spacing", "ind", "contextualSpacing",
    "mirrorIndents", "suppressOverlap", "jc", "textDirection", "textAlignment",
    "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr", "sectPr", "pPrChange",
)


def _put_paragraph_property(paragraph, child) -> None:
    properties = paragraph._p.get_or_add_pPr()
    for old in properties.findall(child.tag):
        properties.remove(old)
    position = _PPR_ORDER.index(child.tag.split("}")[1])
    for existing in list(properties):
        name = existing.tag.split("}")[1]
        if name in _PPR_ORDER and _PPR_ORDER.index(name) > position:
            existing.addprevious(child)
            return
    properties.append(child)


def _paragraph_border(paragraph, side: str, size: int, color: str, *, space: int = 4) -> None:
    properties = paragraph._p.get_or_add_pPr()
    borders = properties.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        _put_paragraph_property(paragraph, borders)
    for old in borders.findall(qn(f"w:{side}")):
        borders.remove(old)
    edge = OxmlElement(f"w:{side}")
    attributes = {"val": "single", "sz": str(size), "space": str(space), "color": color}
    for key, value in attributes.items():
        edge.set(qn(f"w:{key}"), value)
    borders.append(edge)
    order = ("top", "left", "bottom", "right", "between", "bar")
    for item in sorted(borders, key=lambda e: order.index(e.tag.split("}")[1])):
        borders.remove(item)
        borders.append(item)


def _paragraph_shade(paragraph, fill: str) -> None:
    shade = OxmlElement("w:shd")
    shade.set(qn("w:val"), "clear")
    shade.set(qn("w:color"), "auto")
    shade.set(qn("w:fill"), fill)
    _put_paragraph_property(paragraph, shade)


def _styled_run(
    paragraph,
    text: str,
    size: float | None = None,
    *,
    bold: bool | None = None,
    italic: bool | None = None,
    color: RGBColor | None = None,
    caps: bool = False,
    spacing: float | None = None,
):
    run = paragraph.add_run(text)
    run.font.name = FONT
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    if color is not None:
        run.font.color.rgb = color
    if caps:
        run.font.all_caps = True
    if spacing is not None:
        properties = run._r.get_or_add_rPr()
        element = OxmlElement("w:spacing")
        element.set(qn("w:val"), str(int(spacing * 20)))
        size_element = properties.find(qn("w:sz"))
        if size_element is not None:
            size_element.addprevious(element)
        else:
            properties.append(element)
    return run


def _panel(paragraph, fill: str, edge: str, *, edge_size: int = 36) -> None:
    """A shaded paragraph with a thick left rule: an editable, non-floating box."""
    _paragraph_shade(paragraph, fill)
    _paragraph_border(paragraph, "left", edge_size, edge, space=8)
    paragraph.paragraph_format.left_indent = Inches(0.14)
    paragraph.paragraph_format.right_indent = Inches(0.1)


SCREENER_MARK = Path(__file__).parent / "static" / "fcv_screener_mark_white.png"
BANNER_CLASSIFICATION = "AI-assisted first pass"
_BANNER_HEIGHT_IN = 1.75
_BANNER_MARK_COL_IN = 1.35


def _xml(tag: str, **attributes: str):
    element = OxmlElement(tag)
    for key, value in attributes.items():
        element.set(qn(key), str(value))
    return element


def _dxa(inches: float) -> str:
    return str(int(round(inches * 1440)))


def _banner_cell(cell, width_in: float, *, right_pad_in: float) -> None:
    properties = cell._tc.get_or_add_tcPr()
    for child in list(properties):
        properties.remove(child)
    properties.append(_xml("w:tcW", **{"w:w": _dxa(width_in), "w:type": "dxa"}))
    borders = _xml("w:tcBorders")
    for side, size, color in (("top", 4, NAVY_HEX), ("bottom", 48, CYAN_HEX)):
        borders.append(_xml(f"w:{side}", **{
            "w:val": "single", "w:sz": str(size), "w:space": "0", "w:color": color,
        }))
    for side in ("left", "right"):
        borders.append(_xml(f"w:{side}", **{"w:val": "nil"}))
    # Schema order inside tcBorders: top, left, bottom, right.
    order = ("top", "left", "bottom", "right")
    for item in sorted(borders, key=lambda e: order.index(e.tag.split("}")[1])):
        borders.remove(item)
        borders.append(item)
    properties.append(borders)
    properties.append(_xml("w:shd", **{"w:val": "clear", "w:color": "auto", "w:fill": NAVY_HEX}))
    margins = _xml("w:tcMar")
    for side, value in (("top", 0), ("left", 0), ("bottom", 0), ("right", right_pad_in)):
        margins.append(_xml(f"w:{side}", **{"w:w": _dxa(value), "w:type": "dxa"}))
    properties.append(margins)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def _add_first_page_banner(document: Document, *, title: str, subtitle: str) -> None:
    """Full-bleed navy banner on page 1, as in the FCV Project Screener's Word note.

    A page-anchored table in the first-page header holds the screener mark and the
    title; later pages carry the light running header. All text stays editable.
    """
    section = document.sections[0]
    section.different_first_page_header_footer = True
    page_width_in = section.page_width / 914400
    header = section.first_page_header
    reserve = header.paragraphs[0]
    reserve.style = document.styles["Normal"]
    reserve.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    reserve.paragraph_format.space_before = Pt(112)
    reserve.paragraph_format.space_after = Pt(14)
    reserve.paragraph_format.line_spacing = 1.0
    _styled_run(reserve, BANNER_CLASSIFICATION, 7.5, bold=True, color=MUTED, caps=True,
                spacing=0.5)

    widths = (_BANNER_MARK_COL_IN, page_width_in - _BANNER_MARK_COL_IN)
    table = header.add_table(rows=1, cols=2, width=section.page_width)
    table_properties = table._tbl.tblPr
    look = table_properties.find(qn("w:tblLook"))
    for child in list(table_properties):
        table_properties.remove(child)
    table_properties.append(_xml("w:tblpPr", **{
        "w:leftFromText": "0", "w:rightFromText": "0", "w:topFromText": "0",
        "w:bottomFromText": "0", "w:vertAnchor": "page", "w:horzAnchor": "page",
        "w:tblpX": "0", "w:tblpY": "0",
    }))
    table_properties.append(_xml("w:tblOverlap", **{"w:val": "never"}))
    table_properties.append(_xml("w:tblW", **{"w:w": _dxa(sum(widths)), "w:type": "dxa"}))
    table_properties.append(_xml("w:tblInd", **{"w:w": "0", "w:type": "dxa"}))
    table_borders = _xml("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        table_borders.append(_xml(f"w:{side}", **{"w:val": "nil"}))
    table_properties.append(table_borders)
    table_properties.append(_xml("w:tblLayout", **{"w:type": "fixed"}))
    if look is not None:
        table_properties.append(look)
    for column, width in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), widths, strict=True):
        column.set(qn("w:w"), _dxa(width))
    row_properties = table.rows[0]._tr.get_or_add_trPr()
    row_properties.append(_xml("w:trHeight", **{
        "w:val": _dxa(_BANNER_HEIGHT_IN), "w:hRule": "exact",
    }))
    reserve._p.addprevious(table._tbl)

    mark_cell, text_cell = table.rows[0].cells
    _banner_cell(mark_cell, widths[0], right_pad_in=0.24)
    _banner_cell(text_cell, widths[1], right_pad_in=0.9)
    mark = mark_cell.paragraphs[0]
    mark.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if SCREENER_MARK.is_file():
        mark.add_run().add_picture(str(SCREENER_MARK), width=Inches(0.7))
    eyebrow = text_cell.paragraphs[0]
    eyebrow.paragraph_format.space_after = Pt(3)
    _styled_run(eyebrow, "CPF Screener", 8.5, bold=True, color=CYAN, caps=True, spacing=2)
    heading = text_cell.add_paragraph()
    heading.paragraph_format.space_after = Pt(4)
    heading.paragraph_format.line_spacing = 1.0
    _styled_run(heading, title, 24, bold=True, color=RGBColor(255, 255, 255))
    line = text_cell.add_paragraph()
    line.paragraph_format.space_after = Pt(0)
    _styled_run(line, subtitle, 9.5, color=RGBColor(0xD6, 0xE2, 0xEC))

    # The first page keeps the standard footer.
    first_footer = section.first_page_footer.paragraphs[0]
    first_footer._p.getparent().replace(
        first_footer._p, deepcopy(section.footer.paragraphs[0]._p)
    )


def _add_word_caution(document: Document) -> None:
    paragraph = document.add_paragraph()
    _panel(paragraph, AMBER_BG_HEX, AMBER_EDGE_HEX)
    paragraph.paragraph_format.space_after = Pt(12)
    paragraph.paragraph_format.line_spacing = 1.15
    _styled_run(paragraph, WORD_CAUTION_TITLE + " ", 8.5, bold=True,
                color=RGBColor.from_string(AMBER_TEXT_HEX))
    _styled_run(paragraph, WORD_CAUTION, 8.5, color=RGBColor.from_string(AMBER_TEXT_HEX))


def _add_heading_numbering(document: Document) -> int:
    """Numbered section headings ("01") through Word numbering, not typed text."""
    numbering = document.part.numbering_part.element
    abstract_id = _next_numbering_id(numbering, "w:abstractNum", "w:abstractNumId")
    num_id = _next_numbering_id(numbering, "w:num", "w:numId")
    abstract = OxmlElement("w:abstractNum")
    abstract.set(qn("w:abstractNumId"), str(abstract_id))
    for tag, value in (("w:nsid", "C0F00003"), ("w:multiLevelType", "singleLevel")):
        element = OxmlElement(tag)
        element.set(qn("w:val"), value)
        abstract.append(element)
    level = OxmlElement("w:lvl")
    level.set(qn("w:ilvl"), "0")
    for tag, value in (
        ("w:start", "1"), ("w:numFmt", "decimalZero"), ("w:suff", "tab"),
        ("w:lvlText", "%1"), ("w:lvlJc", "left"),
    ):
        element = OxmlElement(tag)
        element.set(qn("w:val"), value)
        level.append(element)
    paragraph_properties = OxmlElement("w:pPr")
    tabs = OxmlElement("w:tabs")
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "num")
    tab.set(qn("w:pos"), "540")
    tabs.append(tab)
    paragraph_properties.append(tabs)
    indent = OxmlElement("w:ind")
    indent.set(qn("w:left"), "540")
    indent.set(qn("w:hanging"), "540")
    paragraph_properties.append(indent)
    level.append(paragraph_properties)
    run_properties = OxmlElement("w:rPr")
    fonts = OxmlElement("w:rFonts")
    fonts.set(qn("w:ascii"), FONT)
    fonts.set(qn("w:hAnsi"), FONT)
    run_properties.append(fonts)
    run_properties.append(OxmlElement("w:b"))
    color = OxmlElement("w:color")
    color.set(qn("w:val"), CYAN_HEX)
    run_properties.append(color)
    size = OxmlElement("w:sz")
    size.set(qn("w:val"), "20")
    run_properties.append(size)
    level.append(run_properties)
    abstract.append(level)
    first_num = numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(abstract)
    else:
        numbering.append(abstract)
    number = OxmlElement("w:num")
    number.set(qn("w:numId"), str(num_id))
    reference = OxmlElement("w:abstractNumId")
    reference.set(qn("w:val"), str(abstract_id))
    number.append(reference)
    numbering.append(number)
    return num_id


def _is_label_heading(text: str) -> bool:
    """Short sub-headings (stage close, checkpoints) render as cyan capitals."""
    return not text.endswith("?") and not text[:1].isdigit()


def _apply_report_layout(document: Document, *, created_at: datetime) -> None:
    """Apply the Project Screener-aligned editorial layout without changing content."""
    del created_at
    heading_num_id = _add_heading_numbering(document)
    for paragraph in document.paragraphs:
        paragraph.paragraph_format.widow_control = True
        style = paragraph.style.name
        if style == "Heading 1":
            paragraph.paragraph_format.space_before = Pt(18)
            paragraph.paragraph_format.space_after = Pt(8)
            if paragraph.text.startswith("Annex "):
                paragraph.paragraph_format.page_break_before = True
            else:
                _apply_num_id(paragraph, heading_num_id)
                _paragraph_border(paragraph, "bottom", 12, CYAN_HEX, space=3)
        elif style == "Heading 2":
            if _is_label_heading(paragraph.text):
                paragraph.paragraph_format.space_before = Pt(10)
                paragraph.paragraph_format.space_after = Pt(4)
                for run in paragraph.runs:
                    run.font.all_caps = True
                    run.font.size = Pt(9)
                    run.font.color.rgb = CYAN
            else:
                _paragraph_border(paragraph, "left", 24, CYAN_HEX, space=6)
        elif style == "Heading 3":
            _paragraph_shade(paragraph, "F7F8FA")
        elif paragraph.text.startswith("Illustrative wording"):
            _panel(paragraph, TINT_HEX, CYAN_HEX, edge_size=24)
            paragraph.paragraph_format.left_indent = Inches(0.25)
            paragraph.paragraph_format.space_before = Pt(4)
            paragraph.paragraph_format.space_after = Pt(10)
            label = paragraph.runs[0]
            label.font.all_caps = True
            label.font.size = Pt(7)
            label.font.color.rgb = CYAN
            for run in paragraph.runs[1:]:
                if run.font.color.rgb == MUTED:
                    if run.font.size is None:
                        run.font.size = Pt(8.5)
                    continue
                run.font.size = Pt(9.5)
                run.font.color.rgb = RGBColor(0x2B, 0x3A, 0x48)
        elif paragraph.text.startswith("Status and confidence:"):
            paragraph.paragraph_format.space_after = Pt(14)
            for run in paragraph.runs:
                run.font.size = Pt(9)
                run.font.color.rgb = DARK_BLUE
        elif paragraph.text.startswith(("Target:", "Comment addressed:")):
            for run in paragraph.runs:
                run.font.size = Pt(9)
                run.font.color.rgb = MUTED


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


def _add_basis_paragraph(document: Document, label: str, text: str):
    paragraph = document.add_paragraph()
    _styled_run(paragraph, f"{label} ", bold=True, color=BLUE)
    paragraph.add_run(" ".join(text.split()))
    return paragraph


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
# The main review never sees earlier comments (they are checked separately
# afterwards), so it may say they were "not supplied"; drop that claim when the
# follow-through report exists.
PRIOR_COMMENTS_WITHHELD_NOTE = (
    "Earlier review comments were held back from the main review and checked "
    "separately under \"Earlier comments: follow-through\"."
)
_PRIOR_COMMENTS_UNAVAILABLE = re.compile(
    r"\b(?:earlier|previous|prior)\s+(?:review\s+)?comments?\b[^.;]*"
    r"\b(?:not\s+(?:supplied|available|provided|readable)|placeholders?)\b",
    re.I,
)
_ABSENCE_RESTATEMENT = re.compile(
    r"evidence of absence|missing items? (?:are|is) not treated"
    r"|\bmakes? no\b[^.;]*\bdeterminations?\b",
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
    result: ReviewResult, *, undated_sources: bool = False, prior_comments_checked: bool = False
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
        if prior_comments_checked and _PRIOR_COMMENTS_UNAVAILABLE.search(entry):
            continue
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
    prior_comments_checked: bool = False,
) -> None:
    document.add_heading(BASIS_ANNEX_HEADING, level=1)
    doc_type = document_type_label(result.document_coverage.primary_document)
    sources, unresolved = cited_external_sources(result, evidence)
    groups = basis_limitation_groups(
        result,
        undated_sources=any(item.source_date is None for item in sources),
        prior_comments_checked=prior_comments_checked,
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
        PRIOR_COMMENTS_WITHHELD_NOTE if prior_comments_checked else "",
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
        _styled_run(document.add_paragraph(), "Time limits.", bold=True, color=BLUE)
        bullets(groups["time"])

    # 5. External sources, one line each.
    _styled_run(document.add_paragraph(), "External sources.", bold=True, color=BLUE)
    if sources:
        for index, item in enumerate(sources, start=1):
            document.add_paragraph(external_source_line(index, item))
    elif unresolved:
        document.add_paragraph(UNRESOLVED_SOURCES_LINE)
    else:
        document.add_paragraph(NO_EXTERNAL_SOURCES_LINE)

    # 6. Model note: the caution panel already covers model limits; disclose fallback only.
    if groups["fallback"]:
        model_para = _add_basis_paragraph(document, "Model note.", FALLBACK_MODEL_LINE)
        model_para.paragraph_format.keep_with_next = True

    document.add_paragraph(CLOSING_BOUNDARY)


def _set_cell_shading(cell, fill: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    for old in properties.findall(qn("w:shd")):
        properties.remove(old)
    properties.append(_xml("w:shd", **{"w:val": "clear", "w:color": "auto", "w:fill": fill}))


def _set_cell_margins(cell, *, top: float = 0.06, bottom: float = 0.06,
                      left: float = 0.08, right: float = 0.08) -> None:
    properties = cell._tc.get_or_add_tcPr()
    for old in properties.findall(qn("w:tcMar")):
        properties.remove(old)
    margins = _xml("w:tcMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        margins.append(_xml(f"w:{side}", **{"w:w": _dxa(val), "w:type": "dxa"}))
    properties.append(margins)


def _set_cell_borders(cell, *, bottom: tuple[int, str] | None = None) -> None:
    properties = cell._tc.get_or_add_tcPr()
    for old in properties.findall(qn("w:tcBorders")):
        properties.remove(old)
    borders = _xml("w:tcBorders")
    for side in ("top", "left", "bottom", "right"):
        if side == "bottom" and bottom is not None:
            borders.append(_xml("w:bottom", **{
                "w:val": "single", "w:sz": str(bottom[0]), "w:space": "0", "w:color": bottom[1],
            }))
        else:
            borders.append(_xml(f"w:{side}", **{"w:val": "nil"}))
    properties.append(borders)


def _add_priority_summary_table(document: Document, result: ReviewResult, doc_type: str) -> None:
    widths = (0.4, 2.5, 1.4, 2.2)
    headers = ("#", "Priority measure", "Emphasis", "Where")
    areas = result.priority_areas
    table = document.add_table(rows=1 + len(areas), cols=4)
    table_properties = table._tbl.tblPr
    for child in list(table_properties):
        table_properties.remove(child)
    table_properties.append(_xml("w:tblW", **{"w:w": _dxa(sum(widths)), "w:type": "dxa"}))
    table_properties.append(_xml("w:tblInd", **{"w:w": "0", "w:type": "dxa"}))
    borders = _xml("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        if side == "bottom":
            borders.append(_xml("w:bottom", **{
                "w:val": "single", "w:sz": "8", "w:space": "0", "w:color": NAVY_HEX,
            }))
        elif side == "insideH":
            borders.append(_xml("w:insideH", **{
                "w:val": "single", "w:sz": "4", "w:space": "0", "w:color": GREY_LIGHT_HEX,
            }))
        else:
            borders.append(_xml(f"w:{side}", **{"w:val": "nil"}))
    table_properties.append(borders)
    table_properties.append(_xml("w:tblLayout", **{"w:type": "fixed"}))
    for column, width in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), widths, strict=True):
        column.set(qn("w:w"), _dxa(width))

    header_row = table.rows[0]
    header_tr_pr = header_row._tr.get_or_add_trPr()
    header_tr_pr.append(_xml("w:cantSplit"))
    header_tr_pr.append(_xml("w:tblHeader"))
    for idx, heading in enumerate(headers):
        cell = header_row.cells[idx]
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        cell._tc.get_or_add_tcPr().append(
            _xml("w:tcW", **{"w:w": _dxa(widths[idx]), "w:type": "dxa"})
        )
        _set_cell_shading(cell, NAVY_HEX)
        _set_cell_borders(cell, bottom=(18, CYAN_HEX))
        _set_cell_margins(cell)
        paragraph = cell.paragraphs[0]
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.keep_with_next = True
        if idx == 0:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _styled_run(paragraph, heading, 8.5, bold=True, color=RGBColor(255, 255, 255))

    for row_idx, area in enumerate(areas, start=1):
        row = table.rows[row_idx]
        row._tr.get_or_add_trPr().append(_xml("w:cantSplit"))
        where = _illustrative_wording_placement(area, doc_type) or target_text(area.target_locator)
        label = emphasis_label(result.metadata.review_stage, area.emphasis) or "-"
        values = (str(row_idx), _xml_safe(area.heading), _xml_safe(label), _xml_safe(where or "-"))
        for col_idx, val in enumerate(values):
            cell = row.cells[col_idx]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cell._tc.get_or_add_tcPr().append(
                _xml("w:tcW", **{"w:w": _dxa(widths[col_idx]), "w:type": "dxa"})
            )
            if row_idx % 2 == 0:
                _set_cell_shading(cell, "F5F9FC")
            _set_cell_margins(cell)
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            if row_idx < len(areas):
                paragraph.paragraph_format.keep_with_next = True
            if col_idx == 0:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _styled_run(paragraph, val, 10, bold=True, color=CYAN)
            elif col_idx == 1:
                _styled_run(paragraph, val, 9, bold=True, color=BLUE)
            else:
                _styled_run(paragraph, val, 8.5, color=BLACK if col_idx == 2 else MUTED)


_RESULTS_HEADING_RE = re.compile(
    r"results|annex|matrix|framework|hlo|objective|indicator|outcome", re.IGNORECASE
)


def _illustrative_wording_placement(area, doc_type: str) -> str:
    dest = getattr(area, "destination", None)
    dest_labels = {
        "cpf_text": f"Draft {doc_type} text",
        "results_framework": "Results framework",
        "meeting_record": "Review meeting record",
        "annual_business_planning": "Annual business planning",
    }
    dest_label = dest_labels.get(dest or "", "")
    locator = getattr(area, "target_locator", None)
    heading = (getattr(locator, "heading", None) or "").strip() if locator else ""
    page = getattr(locator, "page", None) if locator else None
    element = (getattr(locator, "element", None) or "").strip() if locator else ""
    if heading and page:
        loc_part = f'"{heading}" (p. {page})'
    elif heading:
        loc_part = f'"{heading}"'
    elif page:
        loc_part = f"p. {page}"
    elif element:
        loc_part = element
    else:
        loc_part = ""
    if (
        dest == "results_framework"
        and loc_part
        and (not heading or not _RESULTS_HEADING_RE.search(heading))
    ):
        return f"{dest_label} (see {loc_part})"
    if dest_label and loc_part:
        return f"{dest_label} - {loc_part}"
    return dest_label or loc_part


def _add_illustrative_wording(
    document: Document,
    wording: str,
    *,
    placement: str = "",
) -> None:
    paragraph = document.add_paragraph()
    _styled_run(paragraph, "Illustrative wording", bold=True)
    _styled_run(paragraph, " (sample text to consider)", size=8.5, color=MUTED)
    if placement:
        paragraph.add_run().add_break()
        _styled_run(
            paragraph,
            f"Where to consider adding: {_xml_safe(placement)}",
            size=8.5,
            color=MUTED,
        )
    paragraph.add_run().add_break()
    _styled_run(paragraph, _xml_safe(" ".join(wording.split())), italic=True)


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
    # Model output and imported sessions can carry characters lxml rejects;
    # sanitize every string once here rather than at each Word call site.
    result = type(result).model_validate(_xml_safe_tree(result.model_dump(mode="python")))
    evidence = {
        key: type(item).model_validate(_xml_safe_tree(item.model_dump(mode="python")))
        for key, item in evidence.items()
    }
    if prior_comment_report is not None:
        prior_comment_report = type(prior_comment_report).model_validate(
            _xml_safe_tree(prior_comment_report.model_dump(mode="python"))
        )
    country = _xml_safe(country)
    review_comments = _xml_safe(review_comments)
    review_comment_headings = tuple(_xml_safe(h) for h in review_comment_headings)
    document = Document()
    del hydrated_referrals
    _, bullet_num_id = _configure_document(
        document,
        created_at=result.metadata.created_at,
        review_stage=result.metadata.review_stage,
    )
    doc_type = document_type_label(result.document_coverage.primary_document)
    core = bool(result.core_findings)
    segues = result.section_segues

    stage = STAGE_DISPLAY_LABELS.get(result.metadata.review_stage, "")
    subtitle = "  \u00b7  ".join(
        part for part in (
            stage,
            result.metadata.created_at.strftime("%d %B %Y").lstrip("0"),
            result.document_coverage.primary_document,
        ) if part
    )
    _add_first_page_banner(
        document,
        title=f"{country.strip()} {doc_type} review" if country.strip() else f"{doc_type} review",
        subtitle=subtitle,
    )
    _add_word_caution(document)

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
        if core:
            _add_priority_summary_table(document, result, doc_type)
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
                    _add_illustrative_wording(
                        document,
                        area.illustrative_wording,
                        placement=_illustrative_wording_placement(area, doc_type),
                    )
            else:
                _add_readable_paragraph(document, area.assessment)
                _add_readable_paragraph(document, area.why_it_matters)
                _add_labelled_paragraph(document, "Recommended action", area.recommended_action)
                _add_labelled_paragraph(document, "Target", target_text(area.target_locator))
            if is_informative_comment_reference(area.comment_reference):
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
            normalized_comments = _xml_safe(review_comments).replace("\r\n", "\n")
            for block in normalized_comments.split("\n\n"):
                if block.strip() in review_comment_headings:
                    document.add_heading(block.strip(), level=2)
                else:
                    _add_readable_paragraph(document, block)
        else:
            document.add_paragraph("Draft review comments are not available for this assessment.")
    if core:
        _add_basis_and_limitations(
            document, result, evidence, bullet_num_id=bullet_num_id,
            prior_comments_checked=prior_comment_report is not None,
        )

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
    _add_first_page_banner(
        document,
        title="Draft review comments",
        subtitle=created_at.strftime("%d %B %Y").lstrip("0"),
    )
    label = document.add_paragraph()
    _styled_run(label, "DRAFT REVIEW COMMENTS", 8, bold=True, color=MUTED, spacing=0.8)
    if fallback:
        document.add_paragraph(FALLBACK_NOTICE)
    _add_word_caution(document)
    if stale:
        document.add_paragraph(
            "These wording edits were made for an earlier assessment. "
            "Compare them with the updated findings before use."
        )
    for block in _xml_safe(text).replace("\r\n", "\n").split("\n\n"):
        document.add_paragraph(block)
    _apply_report_layout(document, created_at=created_at)
    output = BytesIO()
    document.save(output)
    return output.getvalue()

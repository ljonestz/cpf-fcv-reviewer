"""Word export contract for the restructured detailed note (core_findings layout)."""
from datetime import date
from io import BytesIO

from docx import Document

from cpf_fcv_reviewer.app import create_app
from cpf_fcv_reviewer.contracts import (
    AssessmentConfidence,
    CmuDownstreamNote,
    ContextFraming,
    CoreFinding,
    CoreQuestion,
    CorporateCheckpoint,
    CorporateCheckpoints,
    DocumentCoverage,
    EvidenceItem,
    RecommendationDestination,
    SectionSegues,
)
from cpf_fcv_reviewer.export_docx import build_docx

TWO = "First sentence states the point. Second sentence adds the reason."


def core_result(result, **updates):
    area = result.priority_areas[0].model_copy(update={
        "assessment": "The link remains implicit.",
        "why_it_matters": "The results chain is not explicit.",
        "recommended_action": "Clarify the causal link.",
        "illustrative_wording": "The programme will track regional reach.",
    })
    base = {
        "overall_read": TWO,
        "alignment_readout": TWO,
        "strategy_readout": "A single sentence only.",
        "priority_areas": (area,),
        "core_findings": tuple(
            CoreFinding(
                question=q, assessment=f"{q.value} assessed. Evidence is partial.",
                basis="assessed", evidence_ids=("ev-1",),
            )
            for q in CoreQuestion
        ),
        "limitations": (),
    }
    base.update(updates)
    return result.model_copy(update=base)


def render(result, evidence):
    doc = Document(BytesIO(build_docx(result, evidence=evidence, hydrated_referrals=())))
    return doc, [p.text for p in doc.paragraphs]


def headings(doc, level):
    return [p.text for p in doc.paragraphs if p.style.name == f"Heading {level}"]


def test_h1_order_for_core_findings_result(make_valid_result):
    result, evidence = make_valid_result
    result = core_result(
        result,
        corporate_checkpoints=CorporateCheckpoints(
            ida21_fcv_policy_commitment=CorporateCheckpoint(note="IDA21 note."),
            fcv_envelope_alignment=CorporateCheckpoint(note="Envelope note."),
        ),
        cmu_downstream_notes=(
            CmuDownstreamNote(title="T", note="Check this.", category="cmu_check"),
        ),
    )
    doc, _ = render(result, evidence)
    assert headings(doc, 1) == [
        "Overall assessment",
        "Fit with the country's fragility context and the FCV Strategy",
        "Assessment against the four review questions",
        "Corporate checkpoints",
        "Priority measures to strengthen the draft CPF",
        "Before the meeting and for operations",
        "Annex A. Basis and limitations",
    ]


def test_fit_section_has_two_question_headings_for_cpf_and_cen(make_valid_result):
    result, evidence = make_valid_result
    doc, _ = render(core_result(result), evidence)
    h2 = headings(doc, 2)
    assert "How well does the draft CPF respond to the RRA and current FCV dynamics?" in h2
    assert "How does the draft CPF contribute to current FCV Strategy priorities?" in h2

    cen = result.model_copy(update={"document_coverage": DocumentCoverage(
        primary_document="Benin_CEN_2026.pdf", coverage_note="Covers the CEN.",
    )})
    doc, paragraphs = render(core_result(cen), evidence)
    assert "How well does the draft CEN respond to the RRA and current FCV dynamics?" in (
        headings(doc, 2)
    )
    assert "Priority measures to strengthen the draft CEN" in headings(doc, 1)
    assert not any("CPF / CEN" in p for p in paragraphs)


def test_envelope_without_evidence_renders_as_closing_paragraph_without_h2(make_valid_result):
    result, evidence = make_valid_result
    checkpoints = CorporateCheckpoints(
        ida21_fcv_policy_commitment=CorporateCheckpoint(note="IDA21 note.", evidence_ids=("ev-1",)),
        fcv_envelope_alignment=CorporateCheckpoint(note="Envelope note.", evidence_ids=()),
    )
    doc, paragraphs = render(core_result(result, corporate_checkpoints=checkpoints), evidence)
    assert "IDA21 FCV Policy Commitment" not in headings(doc, 2)
    assert "FCV Envelope alignment" not in headings(doc, 2)
    start = paragraphs.index("Corporate checkpoints")
    assert paragraphs[start + 1 : start + 3] == ["IDA21 note.", "Envelope note."]

    checkpoints = CorporateCheckpoints(
        ida21_fcv_policy_commitment=CorporateCheckpoint(note="IDA21 note."),
        fcv_envelope_alignment=CorporateCheckpoint(note="Envelope note.", evidence_ids=("ev-1",)),
    )
    doc, _ = render(core_result(result, corporate_checkpoints=checkpoints), evidence)
    assert "IDA21 FCV Policy Commitment" in headings(doc, 2)
    assert "FCV Envelope alignment" in headings(doc, 2)


def test_priority_measure_layout(make_valid_result):
    result, evidence = make_valid_result
    result = core_result(result)
    doc, paragraphs = render(result, evidence)
    heading = f"1. {result.priority_areas[0].heading}"
    assert heading in headings(doc, 2)
    start = paragraphs.index(heading)
    assert paragraphs[start + 1] == "The link remains implicit. The results chain is not explicit."
    assert paragraphs[start + 2] == "Clarify the causal link."
    wording = doc.paragraphs[start + 3]
    assert wording.text.startswith("Illustrative wording")
    assert "The programme will track regional reach." in wording.text
    assert wording.runs[0].bold
    assert all(run.italic for run in wording.runs if "regional reach" in run.text)
    body = "\n".join(paragraphs)
    for retired in ("Where to act", "Recommended action", "Target:", "Scope:"):
        assert retired not in body


def test_priority_summary_table_renders_with_expected_columns(make_valid_result):
    result, evidence = make_valid_result
    doc, _ = render(core_result(result), evidence)
    assert len(doc.tables) == 1
    table = doc.tables[0]
    headers = [cell.text.strip() for cell in table.rows[0].cells]
    assert headers == ["#", "Priority measure", "Emphasis", "Where"]
    first_row = [cell.text.strip() for cell in table.rows[1].cells]
    assert first_row[0] == "1"
    assert first_row[1] == result.priority_areas[0].heading

    main_text_rf = result.priority_areas[0].model_copy(update={
        "destination": RecommendationDestination.RESULTS_FRAMEWORK,
        "target_locator": result.priority_areas[0].target_locator.model_copy(update={
            "heading": "Implementing the Strategy",
            "page": 7,
        }),
    })
    doc2, _ = render(core_result(result, priority_areas=(main_text_rf,)), evidence)
    assert doc2.tables[0].rows[1].cells[3].text.strip() == (
        'Results framework (see "Implementing the Strategy" (p. 7))'
    )


def test_first_sentence_bold_only_for_multi_sentence_body_paragraphs(make_valid_result):
    result, evidence = make_valid_result
    doc, paragraphs = render(core_result(result), evidence)

    overall = doc.paragraphs[paragraphs.index("Overall assessment") + 1]
    assert overall.runs[0].bold and overall.runs[0].text == "First sentence states the point."
    assert not any(run.bold for run in overall.runs[1:])
    assert overall.text == TWO

    single = doc.paragraphs[paragraphs.index("A single sentence only.")]
    assert not any(run.bold for run in single.runs)

    wording = next(p for p in doc.paragraphs if p.text.startswith("Illustrative wording"))
    assert not any(run.bold for run in wording.runs[1:])

    basis_at = paragraphs.index("Annex A. Basis and limitations")
    for paragraph in doc.paragraphs[basis_at + 1 :]:
        if paragraph.text.startswith("Documents reviewed."):
            assert [r.text for r in paragraph.runs if r.bold] == ["Documents reviewed. "]
        elif paragraph.style.name == "CPF Bullet List":
            assert not any(run.bold for run in paragraph.runs)


def test_basis_starts_with_framing_paragraph(make_valid_result):
    result, evidence = make_valid_result
    framing = ContextFraming(
        category="at_risk", rationale="Governance gaps drive the risk.",
        confidence=AssessmentConfidence.HIGH,
        evidence_ids=("ev-1",),
    )
    doc, paragraphs = render(core_result(result, proposed_context_framing=framing), evidence)
    assert paragraphs[paragraphs.index("Annex A. Basis and limitations") + 1].startswith(
        "Purpose and boundary."
    )
    first = paragraphs[paragraphs.index("Annex A. Basis and limitations") + 2]
    assert first.startswith("Framing used for this review.")
    assert "assessed as an at-risk setting" in first
    assert "not an official classification" in first
    assert "Proposed FCV Strategy category used for the framing" not in "\n".join(paragraphs)

    override = framing.model_copy(update={
        "category": "conflict_affected", "origin": "coordinator_override",
    })
    _, paragraphs = render(core_result(result, proposed_context_framing=override), evidence)
    first = paragraphs[paragraphs.index("Annex A. Basis and limitations") + 2]
    assert "The coordinator asked for this review to use the conflict-affected framing." in first
    assert "not an official classification" in first

    undetermined = framing.model_copy(update={"category": "undetermined"})
    _, paragraphs = render(core_result(result, proposed_context_framing=undetermined), evidence)
    assert not any(p.startswith("Framing used for this review.") for p in paragraphs)


def test_research_breadth_telemetry_is_dropped_from_basis(make_valid_result):
    result, evidence = make_valid_result
    telemetry = (
        "3 recent observations across 2 distinct URLs and 2 originating publishers were "
        "established; this is sufficient for a reduced current update, while broader "
        "coverage remains unavailable for the minimum number of claims."
    )
    _, paragraphs = render(
        core_result(result, limitations=(telemetry, "No RRA was available.")), evidence
    )
    assert telemetry not in paragraphs
    assert "No RRA was available." in paragraphs


def test_framing_caveat_stated_once_when_rationale_repeats_it(make_valid_result):
    result, evidence = make_valid_result
    framing = ContextFraming(
        category="at_risk",
        rationale=(
            "Recurrent localized violence points to a prevention setting. "
            "This is a proposed analytical lens only, not an official classification."
        ),
        confidence=AssessmentConfidence.HIGH,
        evidence_ids=("ev-1",),
    )
    _, paragraphs = render(core_result(result, proposed_context_framing=framing), evidence)
    first = paragraphs[paragraphs.index("Annex A. Basis and limitations") + 2]
    assert first.count("official classification") == 1
    assert "points to a prevention setting." in first
    assert "analytical lens only" not in first


def _sources(count):
    return {
        f"web-{i}": EvidenceItem(
            evidence_id=f"web-{i}", evidence_type="current_context",
            text=f"Context {i}.", supporting_quote=f"Context {i}.",
            source_title=f"Title {i}", source_publisher="World Bank",
            source_url=f"https://www.worldbank.org/en/{i}", confidence="medium",
        )
        for i in range(count)
    }


def test_source_flag_pluralisation_and_duplicate_limitation_dropped(make_valid_result):
    result, evidence = make_valid_result
    retrieved = "Retrieved 3 current sources without publication dates."
    for count in (1, 3):
        sources = _sources(count)
        cited = core_result(result, limitations=(retrieved, "No RRA was available."))
        cited = cited.model_copy(update={"priority_areas": tuple(
            area.model_copy(update={"evidence_ids": (*area.evidence_ids, *sources)})
            for area in cited.priority_areas
        )})
        _, paragraphs = render(cited, {**evidence, **sources})
        # Undated sources are marked on their own line, once each.
        assert sum("(page undated)" in p for p in paragraphs) == count
        assert retrieved not in paragraphs
        assert "No RRA was available." in paragraphs
    # Without any undated external source the model limitation is kept.
    dated = {
        key: item.model_copy(update={"source_date": date(2026, 1, 1)})
        for key, item in _sources(1).items()
    }
    _, paragraphs = render(core_result(result, limitations=(retrieved,)), {**evidence, **dated})
    assert retrieved in paragraphs


def test_limitations_are_deduplicated_and_telemetry_dropped(make_valid_result):
    result, evidence = make_valid_result
    telemetry = (
        "rra.pdf: 40 pages attempted; 39 pages with extractable text; "
        "thematic diagnostic synthesis complete."
    )
    result = core_result(result, limitations=(
        "No RRA was available.", "no  rra was AVAILABLE.", telemetry,
    ))
    _, paragraphs = render(result, evidence)
    normalised = [" ".join(p.lower().split()) for p in paragraphs]
    assert normalised.count("no rra was available.") == 1
    assert telemetry not in paragraphs
    assert paragraphs[-1] == (
        "This note is not an official WBG classification and not a compliance, "
        "eligibility, adequacy or clearance decision."
    )


def test_no_em_dashes_in_new_basis_text(make_valid_result):
    result, evidence = make_valid_result
    _, paragraphs = render(core_result(result), {**evidence, **_sources(2)})
    start = paragraphs.index("Annex A. Basis and limitations")
    assert "—" not in "\n".join(paragraphs[start:])


def test_summary_view_is_removed(make_valid_result):
    result, evidence = make_valid_result
    app = create_app({"TESTING": True})
    store = app.extensions["session_store"]
    assessment_id = store.create({"status": "created"})
    store.update(
        assessment_id, status="complete", result=result.model_dump(mode="json"),
        evidence_by_id={k: v.model_dump(mode="json") for k, v in evidence.items()},
    )
    client = app.test_client()
    response = client.get(f"/api/reviews/{assessment_id}/export.docx?view=summary")
    assert response.status_code == 400
    assert response.get_json() == {"error": "Unknown export view."}
    assert client.get(f"/api/reviews/{assessment_id}/export.docx").status_code == 200


def test_section_segue_models_without_retired_fields_still_render(make_valid_result):
    result, evidence = make_valid_result
    segues = SectionSegues(priority_measures="Lead-in for measures.", cmu_downstream="Lead-in.")
    _, paragraphs = render(core_result(result, section_segues=segues), evidence)
    start = paragraphs.index("Priority measures to strengthen the draft CPF")
    assert paragraphs[start + 1] == "Lead-in for measures."


def test_fit_answer_drops_leading_limited_framing_label():
    from cpf_fcv_reviewer.export_docx import _strip_mode_label

    assert _strip_mode_label(
        "Limited FCV diagnostic-framing assessment: the draft CPF responds to the drivers."
    ) == "The draft CPF responds to the drivers."
    unchanged = "The draft CPF responds to the drivers it names."
    assert _strip_mode_label(unchanged) == unchanged

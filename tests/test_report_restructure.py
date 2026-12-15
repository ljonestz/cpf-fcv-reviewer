"""Regression tests for the December 2026 report restructure (prompt 4.4.0)."""

from __future__ import annotations

from cpf_fcv_reviewer.contracts import PriorityArea, SectionSegues, SensitivityCategory
from cpf_fcv_reviewer.prompts import load_prompt
from cpf_fcv_reviewer.review_engine import _preserve_priority_coverage
from cpf_fcv_reviewer.validators import result_text
from tests.test_contracts import priority_area_values


def _normalized(name: str) -> str:
    return " ".join(load_prompt(name).split())


def test_review_prompt_sets_reader_voice_and_report_flow():
    prompt = _normalized("review")
    for phrase in (
        "team drafting or reviewing the primary document",
        '"the draft CPF"',
        "Never use a reviewer \"we\" or \"our\"",
        "There are no separate transition paragraphs",
        '"below", "above", "the next section"',
        "Caveats are stated once",
        "keep a light qualifier on that sentence",
        "First check whether Annex 1 already",
    ):
        assert phrase in prompt


def test_review_prompt_requests_readout_summary_and_illustrative_wording():
    prompt = _normalized("review")
    assert "readout_summary: two sentences (30-55 words)" in prompt
    assert "illustrative_wording: one to three sentences" in prompt
    assert "[square-bracket placeholders]" in prompt
    assert "Leave it empty when sensitivity is withhold" in prompt


def test_review_prompt_limits_segues_to_two_lead_ins():
    prompt = _normalized("review")
    assert "two short sentences only" in prompt
    assert "No meta lead-ins" in prompt
    assert "`rra_and_strategy`, `corporate_checkpoints` and `core_questions` as empty strings" in (
        prompt
    )
    assert "five tailored 2-3 sentence transitions" not in prompt


def test_repair_prompt_preserves_new_priority_fields_and_voice():
    prompt = _normalized("repair")
    assert "readout_summary, illustrative_wording and emphasis" in prompt
    assert "Leave empty segue fields empty" in prompt


def test_withheld_priority_area_drops_illustrative_wording():
    values = priority_area_values() | {
        "sensitivity": SensitivityCategory.WITHHOLD,
        "illustrative_wording": "The program will [do something].",
    }
    assert PriorityArea(**values).illustrative_wording == ""


def test_new_priority_fields_default_to_empty_for_older_payloads():
    area = PriorityArea(**priority_area_values())
    assert area.readout_summary == ""
    assert area.illustrative_wording == ""


def test_section_segues_accept_only_the_two_rendered_lead_ins():
    segues = SectionSegues(
        priority_measures="Each measure turns a gap into an edit.",
        cmu_downstream="Some points depend on documents the CMU holds.",
    )
    assert segues.rra_and_strategy == ""
    assert segues.core_questions == ""


def test_result_text_covers_new_priority_fields(make_valid_result):
    result, _ = make_valid_result
    area = result.priority_areas[0].model_copy(
        update={
            "readout_summary": "READOUT-SENTINEL",
            "illustrative_wording": "WORDING-SENTINEL",
        }
    )
    result = result.model_copy(update={"priority_areas": (area,)})
    text = result_text(result)
    assert "READOUT-SENTINEL" in text
    assert "WORDING-SENTINEL" in text


def test_repair_keeps_readout_and_wording_when_candidate_omits_them(make_valid_result):
    result, _ = make_valid_result
    original_area = result.priority_areas[0].model_copy(
        update={
            "readout_summary": "Keep this readout.",
            "illustrative_wording": "Keep this [wording].",
        }
    )
    original = result.model_copy(update={"priority_areas": (original_area,)})
    candidate_area = original_area.model_copy(
        update={"readout_summary": "", "illustrative_wording": "", "assessment": "Repaired."}
    )
    candidate = result.model_copy(update={"priority_areas": (candidate_area,)})

    repaired = _preserve_priority_coverage(
        original, candidate, set(), set(original_area.evidence_ids)
    )

    area = repaired.priority_areas[0]
    assert area.assessment == "Repaired."
    assert area.readout_summary == "Keep this readout."
    assert area.illustrative_wording == "Keep this [wording]."

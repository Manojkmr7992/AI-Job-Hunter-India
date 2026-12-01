"""Regression tests for ambiguous SAFe skill evidence."""

import pytest

from job_classifier import (
    contains_phrase,
    classify_skills,
    load_taxonomy,
)


@pytest.mark.parametrize(
    "description",
    [
        "We provide a safe and welcoming environment.",
        "Keep customer data safe.",
        "A SAFE and inclusive workplace.",
        "We prioritize safe working conditions.",
    ],
)
def test_generic_safe_is_not_scaled_agile(description):

    assert not contains_phrase(description, "safe")

    result = classify_skills(
        "Senior Product Manager",
        description,
        load_taxonomy(),
    )

    assert "product_management" not in result["skill_categories"]


@pytest.mark.parametrize(
    "description",
    [
        "Experience with SAFe.",
        "SAFe certification preferred.",
        "Knowledge of Scaled Agile Framework.",
        "Experience with SAFE Agile methodology.",
    ],
)
def test_scaled_agile_evidence_recognized(description):

    assert contains_phrase(description, "safe")

    result = classify_skills(
        "Senior Product Manager",
        description,
        load_taxonomy(),
    )

    assert "product_management" in result["skill_categories"]


def test_nium_style_ai_evidence_without_false_positive():

    result = classify_skills(
        "Senior Product Manager - Payments Platform",
        (
            "Design payments through AI agents. "
            "We provide a safe and welcoming environment."
        ),
        load_taxonomy(),
    )

    assert result["skill_categories"] == [
        "artificial_intelligence"
    ]

    assert result["skill_evidence"] == {
        "artificial_intelligence": ["ai agents"]
    }


def test_other_keyword_matching_unchanged():

    assert contains_phrase("AWS cloud infrastructure", "aws")
    assert contains_phrase("Python and SQL", "python")
    assert contains_phrase("Own the product roadmap", "product roadmap")
    assert not contains_phrase("NoSQL databases", "sql")

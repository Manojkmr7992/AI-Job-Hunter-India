"""Regression coverage for complete Lever ingestion."""

from live_job_discovery import (
    assemble_lever_description,
    normalize_posting,
)

from live_job_ranking import rank_live_discovery
from job_persistence_fields import METADATA_FIELDS
from core import load_rules


def make_raw():

    return {
        "id": "qa-lever-001",
        "text": "Senior Technical Product Owner",
        "hostedUrl": "https://example.com/jobs/lever-001",
        "categories": {
            "location": "Bangalore",
            "commitment": "Full-time",
        },
        "workplaceType": "onsite",
        "descriptionPlain": "Banking technology platform.",
        "lists": [
            {
                "text": "Responsibilities",
                "content": (
                    "<ul><li>Own the product roadmap.</li>"
                    "<li>Design AI agents.</li></ul>"
                ),
            },
            {
                "text": "Requirements",
                "content": (
                    "<li>SQL and Python experience.</li>"
                    "<li>8 years of experience.</li>"
                ),
            },
        ],
        "additionalPlain": "Learning and development benefits.",
        "createdAt": 1795590509409,
    }


def make_board():

    return {
        "company": "Barclays",
        "board_id": "lever_qa",
        "provider": "lever",
    }


def test_complete_description_sections():

    description = assemble_lever_description(make_raw())

    for expected in (
        "Banking technology platform.",
        "Responsibilities",
        "Own the product roadmap.",
        "Design AI agents.",
        "Requirements",
        "SQL and Python experience.",
        "8 years of experience.",
        "Learning and development benefits.",
    ):
        assert expected in description

    assert "<li>" not in description
    assert "<ul>" not in description


def test_html_fallback_and_script_removal():

    raw = {
        "description": (
            "<p>Banking &amp; payments</p>"
            "<script>hidden_script</script>"
            "<style>hidden_style</style>"
        ),
        "additional": "<p>Additional information</p>",
    }

    description = assemble_lever_description(raw)

    assert "Banking & payments" in description
    assert "Additional information" in description
    assert "hidden_script" not in description
    assert "hidden_style" not in description


def test_opening_and_body_fallback():

    raw = {
        "openingPlain": "Company introduction.",
        "descriptionBodyPlain": "Role-specific description.",
    }

    description = assemble_lever_description(raw)

    assert "Company introduction." in description
    assert "Role-specific description." in description


def test_duplicate_sections_removed():

    raw = {
        "descriptionPlain": "Company introduction.",
        "additionalPlain": "Company introduction.",
    }

    description = assemble_lever_description(raw)

    assert description.count("Company introduction.") == 1


def test_missing_optional_sections():

    assert assemble_lever_description({}) == ""

    raw = {
        "descriptionPlain": "Valid introduction.",
        "lists": [None, "invalid", {}],
        "additionalPlain": None,
    }

    assert (
        assemble_lever_description(raw)
        == "Valid introduction."
    )


def test_employment_metadata_normalization():

    job = normalize_posting(
        "lever",
        make_raw(),
        make_board(),
    )

    assert job["employment_type"] == "Full-time"
    assert job["posted_at"] == ""
    assert job["valid_through"] == ""
    assert job["work_mode"] == "Onsite"
    assert job["location"] == "Bengaluru"
    assert job["source_job_id"] == "qa-lever-001"


def test_explicit_date_metadata():

    raw = make_raw()

    raw["publishedAt"] = "2026-11-25T10:00:00Z"
    raw["validThrough"] = "2026-12-31T23:59:59Z"

    job = normalize_posting(
        "lever",
        raw,
        make_board(),
    )

    assert job["posted_at"] == raw["publishedAt"]
    assert job["valid_through"] == raw["validThrough"]


def test_complete_metadata_survives_ranking():

    job = normalize_posting(
        "lever",
        make_raw(),
        make_board(),
    )

    report = rank_live_discovery(
        {
            "india_jobs": [job],
            "sources": [],
            "summary": {},
        },
        existing=[],
        rules=load_rules(),
    )

    assert len(report["results"]) == 1

    result = report["results"][0]

    for field in METADATA_FIELDS:
        assert result[field] == job[field]

    assert result["score_breakdown"]["skills_relevance"] == 15.0
    assert result["row"] == 1

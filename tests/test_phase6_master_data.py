"""Phase 6 employer, source and taxonomy acceptance tests."""

import json
from pathlib import Path

import pytest

from company_master import (
    load_company_master,
    resolve_company
)

from source_registry import (
    get_sources,
    get_source
)

from job_classifier import (
    load_taxonomy,
    classify_role,
    classify_location
)

from job_ranker import rank_job


@pytest.mark.parametrize(
    "title,expected",
    [
        ("API Product Manager", "product_management"),
        ("Banking Product Manager", "banking_leadership"),
        ("Payments Product Manager", "banking_leadership"),
        ("Credit Card Product Manager", "banking_leadership"),
        ("Risk Product Manager", "banking_leadership"),
        ("AML Product Owner", "banking_leadership"),
        ("Fraud Product Manager", "banking_leadership"),
        ("Compliance Product Manager", "banking_leadership"),
        ("Lending Product Manager", "banking_leadership"),
        ("Core Banking Product Owner", "banking_leadership"),
        ("Treasury Product Manager", "banking_leadership"),
        ("Product & Business Strategy Manager", "product_strategy"),
        ("Technical Program Manager", "technical_program_management"),
        ("Senior Technical Program Manager", "technical_program_management")
    ]
)
def test_expanded_role_classification(title, expected):

    result = classify_role(title)

    assert result["primary_role"] == expected
    assert result["role_status"] == "matched"


@pytest.mark.parametrize(
    "location",
    [
        "Chennai",
        "Gurugram",
        "Gurgaon",
        "Noida",
        "New Delhi",
        "Delhi",
        "Ahmedabad",
        "Kolkata"
    ]
)
def test_expanded_preferred_locations(location):

    result = classify_location({
        "location": location,
        "country": "India",
        "work_mode": "onsite"
    })

    assert result["location_status"] == "preferred"


def test_nonpreferred_indian_city():

    result = classify_location({
        "location": "Jaipur",
        "country": "India",
        "work_mode": "onsite"
    })

    assert result["location_status"] == "outside_preferred_cities"


def test_required_portal_coverage():

    required = {
        "naukri",
        "linkedin",
        "indeed",
        "foundit",
        "iimjobs",
        "glassdoor",
        "instahyre",
        "cutshort",
        "wellfound",
        "hirist",
        "timesjobs",
        "shine",
        "adzuna",
        "jooble"
    }

    actual = {
        source["source_id"]
        for source in get_sources()
        if source["category"] in {
            "job_portal",
            "job_aggregator"
        }
    }

    assert required.issubset(actual)


def test_required_ats_coverage():

    required = {
        "greenhouse",
        "lever",
        "ashby",
        "workday",
        "smartrecruiters",
        "workable",
        "oracle_recruiting",
        "sap_successfactors",
        "icims",
        "taleo",
        "personio",
        "teamtailor"
    }

    actual = {
        source["source_id"]
        for source in get_sources(category="ats")
    }

    assert required.issubset(actual)


def test_unverified_sources_remain_disabled():

    for source in get_sources():

        if source["configuration_status"] == "pending_validation":
            assert source["enabled"] is False


def test_expanded_employer_count():
    companies = load_company_master()["companies"]

    assert len(companies) >= 212

    assert len({
        company["company_id"]
        for company in companies
    }) == len(companies)


@pytest.mark.parametrize(
    "alias,expected",
    [
        ("AWS", "Amazon"),
        ("Amazon Web Services", "Amazon"),
        ("Google Cloud", "Google"),
        ("GCP", "Google"),
        ("Facebook", "Meta"),
        ("BCG", "Boston Consulting Group"),
        ("PNC", "PNC Financial Services"),
        ("LTTS", "L&T Technology Services")
    ]
)
def test_expanded_employer_aliases(alias, expected):

    company = resolve_company(alias)

    assert company is not None
    assert company["company_name"] == expected


def test_expanded_taxonomy_title_count():

    taxonomy = load_taxonomy()

    titles = [
        title.casefold().strip()
        for group in taxonomy["role_families"].values()
        for title in group
    ]

    assert len(titles) == 129
    assert len(titles) == len(set(titles))
    assert len(taxonomy["role_families"]) == 10
    assert len(taxonomy["search_policy"]["target_locations"]) == 13


def test_technical_program_manager_ranking():

    taxonomy = load_taxonomy()

    result = rank_job({
        "title": "Senior Technical Program Manager",
        "company": "Citi",
        "location": "Mumbai",
        "country": "India",
        "work_mode": "hybrid",
        "description": (
            "AML transaction monitoring, AWS, "
            "SQL, product roadmap and UAT. "
            "10 years of experience."
        )
    }, taxonomy)

    assert result["primary_role"] == "technical_program_management"
    assert result["role_status"] == "matched"
    assert result["location_status"] == "preferred"
    assert result["seniority"] == "preferred"
    assert result["classification_status"] == "relevant"

    expected_role_score = round(
        taxonomy["ranking_weights"]["role_relevance"] * 0.8,
        2
    )

    assert (
        result["score_breakdown"]["role_relevance"]
        == expected_role_score
    )

    assert 0 <= result["relevance_score"] <= 100


def test_live_api_employer_coverage():

    root = Path(__file__).resolve().parents[1]

    config = json.loads(
        (root / "live_job_sources.json").read_text()
    )

    for board in config["boards"]:

        company = resolve_company(board["company"])

        assert company is not None, (
            f"Unmapped API employer: {board['company']}"
        )

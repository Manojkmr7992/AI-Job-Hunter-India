from unittest.mock import patch

from unified_job_discovery import (
    merge_discovery_results,
    discover_unified_jobs,
    discover_and_rank_unified,
)


def job(
    identifier="101",
    country="India",
    provider="greenhouse",
):

    return {
        "title": "Senior Product Manager",
        "company": "Example Bank",
        "url": (
            "https://careers.example.com/jobs/"
            + identifier
        ),
        "location": "Bengaluru",
        "country": country,
        "work_mode": "Hybrid",
        "description": (
            "Lead banking products, AML, AWS "
            "and data platforms. Requires 8 years "
            "of experience."
        ),
        "source_provider": provider,
        "source_board_id": "example_bank",
        "source_job_id": identifier,
        "original_location": "Bengaluru",
    }


def discovery(jobs, status="success"):

    return {
        "jobs": jobs,
        "india_jobs": [
            j for j in jobs
            if isinstance(j, dict)
            and j.get("country") == "India"
        ],
        "sources": [{
            "board_id": "example_bank",
            "company": "Example Bank",
            "provider": "greenhouse",
            "status": status,
            "listing_count": len(jobs),
            "job_count": len(jobs),
            "error": "",
        }],
        "summary": {},
    }


def test_empty_discovery():

    result = merge_discovery_results()

    assert result["jobs"] == []
    assert result["summary"]["total_jobs"] == 0
    assert result["summary"]["sources_attempted"] == 0


def test_merge_multiple_sources():

    result = merge_discovery_results(
        discovery([job("101")]),
        discovery([job("102", provider="json_ld")]),
    )

    assert result["summary"]["total_jobs"] == 2
    assert result["summary"]["sources_successful"] == 2


def test_exact_url_duplicate():

    result = merge_discovery_results(
        discovery([job("101")]),
        discovery([job("101", provider="json_ld")]),
    )

    assert result["summary"]["total_jobs"] == 1
    assert result["summary"]["duplicate_urls_removed"] == 1
    assert result["summary"]["raw_jobs_retrieved"] == 2


def test_first_source_preserved():

    result = merge_discovery_results(
        discovery([job(provider="greenhouse")]),
        discovery([job(provider="json_ld")]),
    )

    assert (
        result["jobs"][0]["source_provider"]
        == "greenhouse"
    )


def test_india_filter():

    result = merge_discovery_results(
        discovery([
            job("101", "India"),
            job("102", "United States"),
            job("103", ""),
        ])
    )

    assert result["summary"]["total_jobs"] == 3
    assert result["summary"]["india_jobs"] == 1
    assert result["summary"]["unknown_country_jobs"] == 1


def test_invalid_records():

    missing_url = job()
    missing_url.pop("url")

    result = merge_discovery_results(
        discovery([missing_url, None, job("102")])
    )

    assert result["summary"]["invalid_records_removed"] == 2
    assert result["summary"]["total_jobs"] == 1


def test_partial_and_failed_sources():

    result = merge_discovery_results(
        discovery([job()], status="partial"),
        discovery([], status="failed"),
    )

    assert result["summary"]["sources_partial"] == 1
    assert result["summary"]["sources_failed"] == 1
    assert result["summary"]["total_jobs"] == 1


def test_input_records_not_modified():

    original = job()
    original["url"] += " "

    result = merge_discovery_results(
        discovery([original])
    )

    assert original["url"].endswith(" ")
    assert not result["jobs"][0]["url"].endswith(" ")


def test_default_ats_only():

    with patch(
        "unified_job_discovery.discover_live_jobs",
        return_value=discovery([job()]),
    ) as ats, patch(
        "unified_job_discovery.discover_html_sources"
    ) as html:

        result = discover_unified_jobs()

        ats.assert_called_once()
        html.assert_not_called()

    assert result["summary"]["total_jobs"] == 1


def test_combined_discovery():

    with patch(
        "unified_job_discovery.discover_live_jobs",
        return_value=discovery([job("101")]),
    ), patch(
        "unified_job_discovery.discover_html_sources",
        return_value=discovery([
            job("102", provider="json_ld")
        ]),
    ):

        result = discover_unified_jobs(
            include_ats=True,
            include_html=True,
        )

    assert result["summary"]["total_jobs"] == 2


def test_all_channels_disabled():

    with patch(
        "unified_job_discovery.discover_live_jobs"
    ) as ats, patch(
        "unified_job_discovery.discover_html_sources"
    ) as html:

        result = discover_unified_jobs(
            include_ats=False,
            include_html=False,
        )

        ats.assert_not_called()
        html.assert_not_called()

    assert result["summary"]["total_jobs"] == 0


def test_end_to_end_ranking():

    from core import load_rules

    with patch(
        "unified_job_discovery.discover_live_jobs",
        return_value=discovery([job()]),
    ):

        result = discover_and_rank_unified(
            existing=[],
            rules=load_rules(),
        )

    assert result["summary"]["india_jobs"] == 1
    assert result["summary"]["ranked_jobs"] == 1
    assert len(result["ranked_results"]) == 1
    assert (
        result["ranked_results"][0]["source_provider"]
        == "greenhouse"
    )

import json

from dataclasses import replace
from unittest.mock import Mock

import pytest

from scrapers.source_governance import (
    SourcePolicy,
    SourceAccessError,
)

from scrapers.http_retrieval import RetrievalError

from scrapers.html_connector import (
    discover_detail_urls,
    discover_html_jobs,
)

from html_job_discovery import (
    discover_html_sources,
    discover_and_rank_html,
)


BASE = "https://careers.example.com"
CAREERS = BASE + "/careers"
JOB1 = BASE + "/jobs/101"
JOB2 = BASE + "/jobs/102"
JOB3 = BASE + "/jobs/103"


@pytest.fixture
def policy():

    return SourcePolicy(
        source_id="example_bank",
        allowed_domains=("careers.example.com",),
        access_method="json_ld",
        approved=True,
        evidence_url=BASE + "/policy",
        max_pages=5,
    )


def posting(
    url=JOB1,
    identifier="101",
    country="India",
    title="Senior Product Manager",
):

    data = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": title,
        "url": url,
        "identifier": {
            "value": identifier,
        },
        "hiringOrganization": {
            "name": "Example Bank",
        },
        "jobLocation": {
            "address": {
                "addressLocality": "Bengaluru",
                "addressCountry": country,
            },
        },
        "description": (
            "<p>Lead banking products, AML, "
            "AWS data platforms and APIs. "
            "Requires 8 years of experience.</p>"
        ),
    }

    return (
        '<script type="application/ld+json">'
        + json.dumps(data)
        + "</script>"
    )


def links(*urls):

    return "".join(
        f'<a href="{url}">Job</a>'
        for url in urls
    )


def factory_for(*responses):

    client = Mock()

    client.fetch_html.side_effect = list(responses)

    manager = Mock()
    manager.__enter__ = Mock(return_value=client)
    manager.__exit__ = Mock(return_value=False)

    return Mock(return_value=manager), client


def run_discovery(policy, *responses):

    factory, client = factory_for(*responses)

    result = discover_html_jobs(
        policy,
        CAREERS,
        "Example Bank",
        client_factory=factory,
    )

    return result, client


def test_relative_detail_urls(policy):

    result = discover_detail_urls(
        links("/jobs/101", "/jobs/102"),
        CAREERS,
        policy,
    )

    assert result == [JOB1, JOB2]


def test_duplicate_links(policy):

    result = discover_detail_urls(
        links(JOB1, JOB1 + "#details", JOB1),
        CAREERS,
        policy,
    )

    assert result == [JOB1]


def test_unapproved_links(policy):

    result = discover_detail_urls(
        links(
            "https://external.example.com/jobs/101",
            "http://careers.example.com/jobs/101",
            "https://user@careers.example.com/jobs/101",
            JOB1,
        ),
        CAREERS,
        policy,
    )

    assert result == [JOB1]


def test_non_job_links(policy):

    result = discover_detail_urls(
        links("/about", "/privacy", "/contact"),
        CAREERS,
        policy,
    )

    assert result == []


def test_listing_json_ld(policy):

    result, client = run_discovery(
        policy, posting()
    )

    assert result["job_count"] == 1
    assert result["status"] == "completed"
    assert result["jobs"][0]["country"] == "India"
    assert result["jobs"][0]["description"]

    client.fetch_html.assert_called_once_with(
        CAREERS
    )


def test_detail_page_discovery(policy):

    result, client = run_discovery(
        policy,
        links(JOB1, JOB2),
        posting(JOB1, "101"),
        posting(JOB2, "102"),
    )

    assert result["job_count"] == 2
    assert result["pages_retrieved"] == 3
    assert result["status"] == "completed"
    assert client.fetch_html.call_count == 3


def test_duplicate_job_identity(policy):

    result, _ = run_discovery(
        policy,
        posting() + links(JOB1),
        posting(),
    )

    assert result["job_count"] == 1


def test_unapproved_posting_url(policy):

    result, _ = run_discovery(
        policy,
        posting(
            "https://external.example.com/jobs/101"
        ),
    )

    assert result["job_count"] == 0
    assert result["status"] == "partial"


def test_page_budget(policy):

    result, client = run_discovery(
        replace(policy, max_pages=2),
        links(JOB1, JOB2, JOB3),
        posting(),
    )

    assert result["job_count"] == 1
    assert result["pages_attempted"] == 2
    assert result["details_not_attempted"] == 2
    assert result["status"] == "partial"
    assert client.fetch_html.call_count == 2


def test_listing_failure(policy):

    result, _ = run_discovery(
        policy,
        RetrievalError("HTTP 503"),
    )

    assert result["status"] == "failed"
    assert result["job_count"] == 0


def test_detail_failure_preserves_results(policy):

    result, client = run_discovery(
        policy,
        links(JOB1, JOB2, JOB3),
        posting(),
        RetrievalError("HTTP 429"),
    )

    assert result["job_count"] == 1
    assert result["status"] == "partial"
    assert result["details_not_attempted"] == 1
    assert client.fetch_html.call_count == 3


def test_robots_denial(policy):

    result, _ = run_discovery(
        policy,
        links(JOB1),
        SourceAccessError("Robots disallows URL"),
    )

    assert result["status"] == "partial"
    assert result["job_count"] == 0


def test_malformed_json_ld(policy):

    result, _ = run_discovery(
        policy,
        '<script type="application/ld+json">'
        '{invalid}'
        '</script>',
    )

    assert result["status"] == "partial"
    assert result["errors"]


def test_unapproved_source(policy):

    factory = Mock()

    with pytest.raises(SourceAccessError):

        discover_html_jobs(
            replace(policy, approved=False),
            CAREERS,
            "Example Bank",
            client_factory=factory,
        )

    factory.assert_not_called()


def test_unsupported_method(policy):

    factory = Mock()

    with pytest.raises(SourceAccessError):

        discover_html_jobs(
            replace(
                policy,
                access_method="playwright",
            ),
            CAREERS,
            "Example Bank",
            client_factory=factory,
        )

    factory.assert_not_called()


def test_empty_listing(policy):

    result, _ = run_discovery(
        policy,
        "<html>No structured jobs</html>",
    )

    assert result["job_count"] == 0
    assert result["pages_retrieved"] == 1


def source_config(policy, enabled=True):

    return {
        "policy": policy,
        "company": "Example Bank",
        "career_url": CAREERS,
        "enabled": enabled,
    }


def test_orchestration_india_filter(policy):

    result, _ = run_discovery(
        policy,
        posting() + posting(
            JOB2, "102", "United States"
        ),
    )

    discovery = discover_html_sources(
        [source_config(policy)],
        discoverer=Mock(return_value=result),
    )

    assert discovery["summary"]["total_jobs"] == 2
    assert discovery["summary"]["india_jobs"] == 1
    assert discovery["summary"]["sources_successful"] == 1


def test_disabled_source_skipped(policy):

    discoverer = Mock()

    result = discover_html_sources(
        [source_config(policy, enabled=False)],
        discoverer=discoverer,
    )

    assert result["summary"]["sources_attempted"] == 0

    discoverer.assert_not_called()


def test_orchestration_partial_status(policy):

    result, _ = run_discovery(
        policy,
        posting() + links(JOB2),
        RetrievalError("HTTP 503"),
    )

    discovery = discover_html_sources(
        [source_config(policy)],
        discoverer=Mock(return_value=result),
    )

    assert discovery["summary"]["sources_partial"] == 1
    assert discovery["summary"]["total_jobs"] == 1


def test_orchestration_failure(policy):

    discovery = discover_html_sources(
        [source_config(policy)],
        discoverer=Mock(
            side_effect=SourceAccessError(
                "Not approved"
            )
        ),
    )

    assert discovery["summary"]["sources_failed"] == 1
    assert discovery["jobs"] == []


def test_end_to_end_ranking(policy):

    from core import load_rules

    result, _ = run_discovery(
        policy,
        posting(),
    )

    ranked = discover_and_rank_html(
        [source_config(policy)],
        existing=[],
        rules=load_rules(),
        discoverer=Mock(return_value=result),
    )

    assert ranked["summary"]["india_jobs"] == 1
    assert ranked["summary"]["ranked_jobs"] == 1

    assert (
        ranked["ranked_results"][0]["source_provider"]
        == "json_ld"
    )

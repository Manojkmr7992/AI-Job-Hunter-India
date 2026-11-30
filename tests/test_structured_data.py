import json

import pytest

from scrapers.structured_data import extract_jobs


PAGE = "https://careers.example.com/jobs/123"


@pytest.fixture
def posting():

    return {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": "Senior Technical Product Manager",
        "hiringOrganization": {
            "name": "Example Bank"
        },
        "jobLocation": {
            "address": {
                "addressLocality": "Bengaluru",
                "addressRegion": "Karnataka",
                "addressCountry": "IN",
            }
        },
        "description": "<p>Lead banking products.</p>",
        "employmentType": "FULL_TIME",
        "datePosted": "2026-11-29",
        "identifier": {"value": "123"},
        "url": PAGE,
    }


def html_for(payload):

    return (
        '<script type="application/ld+json">'
        + json.dumps(payload)
        + "</script>"
    )


def test_basic_job(posting):

    result = extract_jobs(
        html_for(posting),
        PAGE,
        "example_bank"
    )

    assert result["job_count"] == 1

    job = result["jobs"][0]

    assert job["title"] == posting["title"]
    assert job["company"] == "Example Bank"
    assert job["country"] == "India"
    assert job["location"] == "Bengaluru, Karnataka, India"
    assert job["description"] == "Lead banking products."
    assert job["employment_type"] == "FULL_TIME"
    assert job["posted_at"] == "2026-11-29"
    assert job["source_job_id"] == "123"
    assert job["source_board_id"] == "example_bank"
    assert job["work_mode"] == ""


def test_graph(posting):

    result = extract_jobs(
        html_for({"@graph": [posting]}),
        PAGE
    )

    assert result["job_count"] == 1


def test_array(posting):

    second = dict(
        posting,
        title="Product Owner",
        url="https://careers.example.com/jobs/456"
    )

    result = extract_jobs(
        html_for([posting, second]),
        PAGE
    )

    assert result["job_count"] == 2


def test_duplicate(posting):

    result = extract_jobs(
        html_for([posting, posting]),
        PAGE
    )

    assert result["job_count"] == 1


def test_malformed_json(posting):

    html = (
        '<script type="application/ld+json">'
        + '{invalid}'
        + '</script>'
        + html_for(posting)
    )

    result = extract_jobs(html, PAGE)

    assert result["job_count"] == 1
    assert len(result["errors"]) == 1


def test_non_job():

    result = extract_jobs(
        html_for({"@type": "Organization"}),
        PAGE
    )

    assert result["job_count"] == 0


def test_missing_title(posting):

    posting.pop("title")

    assert extract_jobs(
        html_for(posting), PAGE
    )["job_count"] == 0


def test_relative_url(posting):

    posting["url"] = "/jobs/456"

    job = extract_jobs(
        html_for(posting), PAGE
    )["jobs"][0]

    assert job["url"] == (
        "https://careers.example.com/jobs/456"
    )


def test_page_url_fallback(posting):

    posting.pop("url")

    job = extract_jobs(
        html_for(posting), PAGE
    )["jobs"][0]

    assert job["url"] == PAGE


def test_default_company(posting):

    posting.pop("hiringOrganization")

    job = extract_jobs(
        html_for(posting),
        PAGE,
        default_company="Example Employer"
    )["jobs"][0]

    assert job["company"] == "Example Employer"


def test_remote_india(posting):

    posting.pop("jobLocation")

    posting["jobLocationType"] = "TELECOMMUTE"

    posting["applicantLocationRequirements"] = {
        "@type": "Country",
        "name": "India"
    }

    job = extract_jobs(
        html_for(posting), PAGE
    )["jobs"][0]

    assert job["work_mode"] == "remote"
    assert job["country"] == "India"
    assert job["location"] == "Remote - India"


def test_multiple_countries(posting):

    posting["jobLocation"] = [
        {"address": {"addressCountry": "IN"}},
        {"address": {"addressCountry": "US"}},
    ]

    job = extract_jobs(
        html_for(posting), PAGE
    )["jobs"][0]

    assert job["country"] == ""
    assert "India" in job["location"]
    assert "US" in job["location"]


def test_missing_country(posting):

    posting.pop("jobLocation")

    job = extract_jobs(
        html_for(posting), PAGE
    )["jobs"][0]

    assert job["country"] == ""


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "file:///etc/passwd",
        "http://example.com/jobs",
        "https://user:password@example.com/jobs",
    ]
)
def test_invalid_url(posting, url):

    posting["url"] = url

    assert extract_jobs(
        html_for(posting), PAGE
    )["job_count"] == 0


def test_no_structured_data():

    assert extract_jobs(
        "<html><body>No jobs</body></html>",
        PAGE
    )["job_count"] == 0


def test_multiple_types(posting):

    posting["@type"] = [
        "Thing",
        "JobPosting"
    ]

    assert extract_jobs(
        html_for(posting), PAGE
    )["job_count"] == 1


def test_multiple_employment_types(posting):

    posting["employmentType"] = [
        "FULL_TIME",
        "CONTRACTOR"
    ]

    job = extract_jobs(
        html_for(posting), PAGE
    )["jobs"][0]

    assert job["employment_type"] == (
        "FULL_TIME, CONTRACTOR"
    )

import pytest

from job_data_quality import (
    canonical_job_url,
    validate_job,
    quality_check,
    discover_csv_jobs,
)

from unified_job_discovery import (
    discover_unified_jobs,
    discover_and_rank_unified,
)


URL = "https://careers.example.com/jobs/101"


def job(**changes):

    record = {
        "title": "Senior Product Manager",
        "company": "Example Bank",
        "url": URL,
        "country": "India",
        "location": "Bengaluru",
        "work_mode": "Hybrid",
        "description": "Banking products",
    }

    record.update(changes)

    return record


CSV = (
    b"title,company,url,country,location,work_mode,description\n"
    b"Senior Product Manager,Example Bank,"
    b"https://careers.example.com/jobs/101,"
    b"India,Bengaluru,Hybrid,"
    b"Banking AML AWS APIs and 8 years experience\n"
)


def test_remove_tracking_parameters():

    assert canonical_job_url(
        URL + "?utm_source=linkedin#details"
    ) == URL


def test_preserve_job_identifier():

    assert canonical_job_url(
        URL + "?gh_jid=123&utm_source=email"
    ) == URL + "?gh_jid=123"


@pytest.mark.parametrize("url", [
    "",
    "http://example.com/jobs/1",
    "javascript:alert(1)",
    "https://user@example.com/jobs/1",
    "https://example.com:8080/jobs/1",
    "https://example.com/jobs/invalid path",
])
def test_invalid_urls(url):

    assert canonical_job_url(url) == ""


def test_required_title():

    result, error = validate_job(job(title=""))

    assert result is None
    assert "title" in error


def test_required_company():

    result, error = validate_job(job(company=""))

    assert result is None
    assert "company" in error


def test_country_normalization():

    result, error = validate_job(job(country="IN"))

    assert not error
    assert result["country"] == "India"


def test_missing_country_not_invented():

    result, _ = validate_job(job(country=""))

    assert result["country"] == ""


def test_work_mode_normalization():

    result, _ = validate_job(job(work_mode="hybrid"))

    assert result["work_mode"] == "Hybrid"


def test_canonical_deduplication():

    result = quality_check([
        job(),
        job(url=URL + "?utm_source=email"),
    ])

    assert len(result["jobs"]) == 1
    assert result["duplicate_count"] == 1


def test_richer_description_preserved():

    result = quality_check([
        job(description=""),
        job(description="Detailed banking product role"),
    ])

    assert result["jobs"][0]["description"] == (
        "Detailed banking product role"
    )


def test_missing_field_enrichment():

    result = quality_check([
        job(work_mode=""),
        job(work_mode="Hybrid"),
    ])

    assert result["jobs"][0]["work_mode"] == "Hybrid"


def test_conflicting_country_not_overwritten():

    result = quality_check([
        job(country="United States"),
        job(country="India"),
    ])

    assert result["jobs"][0]["country"] == "United States"


def test_invalid_record_reporting():

    result = quality_check([
        job(),
        job(title=""),
        None,
    ])

    assert result["invalid_count"] == 2
    assert len(result["jobs"]) == 1
    assert len(result["rejected"]) == 2


def test_csv_ingestion():

    result = discover_csv_jobs(CSV)

    assert len(result["jobs"]) == 1
    assert result["jobs"][0]["source_provider"] == "csv"


def test_csv_missing_headers():

    with pytest.raises(ValueError):

        discover_csv_jobs(b"title,company\nPM,Bank\n")


def test_csv_duplicate_headers():

    with pytest.raises(ValueError):

        discover_csv_jobs(
            b"title,company,url,url\n"
        )


def test_csv_size_limit():

    with pytest.raises(ValueError):

        discover_csv_jobs(b"x" * (5 * 1024 * 1024 + 1))


def test_unified_csv_only():

    result = discover_unified_jobs(
        include_ats=False,
        csv_data=CSV,
    )

    assert result["summary"]["total_jobs"] == 1
    assert result["summary"]["india_jobs"] == 1


def test_csv_end_to_end_ranking():

    from core import load_rules

    result = discover_and_rank_unified(
        include_ats=False,
        csv_data=CSV,
        existing=[],
        rules=load_rules(),
    )

    assert result["summary"]["ranked_jobs"] == 1

    assert (
        result["ranked_results"][0]["source_provider"]
        == "csv"
    )

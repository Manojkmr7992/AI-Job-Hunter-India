"""Bounded discovery of structured jobs from approved HTML sources."""

import re

from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from scrapers.http_retrieval import (
    GovernedHTTPClient,
    RetrievalError,
)

from scrapers.source_governance import (
    SourceAccessError,
    validate_source_policy,
    validate_target_url,
)

from scrapers.structured_data import extract_jobs


JOB_PATH_PATTERN = re.compile(
    r"/(?:jobs?|positions?|vacancies|"
    r"job-details?|jobdetail|requisitions?)/[^/]+",
    re.IGNORECASE,
)


def discover_detail_urls(html, page_url, policy):
    """Extract candidate detail URLs without network access."""

    soup = BeautifulSoup(html, "html.parser")

    urls = []
    seen = {page_url}

    for anchor in soup.find_all("a", href=True):

        href = anchor.get("href", "").strip()

        if not href or href.startswith("#"):
            continue

        try:
            url = urljoin(page_url, href)

            parsed = urlsplit(url)

            url = parsed._replace(
                fragment=""
            ).geturl()

            validate_target_url(url, policy)

        except (ValueError, SourceAccessError):
            continue

        if not JOB_PATH_PATTERN.search(parsed.path):
            continue

        if url in seen:
            continue

        seen.add(url)
        urls.append(url)

    return urls


def discover_html_jobs(
    policy,
    career_url,
    company,
    client_factory=None,
):
    """Retrieve bounded job records without persistence."""

    validate_source_policy(policy)
    validate_target_url(career_url, policy)

    if policy.access_method not in {
        "json_ld", "static_html"
    }:
        raise SourceAccessError(
            "Unsupported HTML discovery method"
        )

    if client_factory is None:
        client_factory = GovernedHTTPClient

    jobs = []
    errors = []
    seen_jobs = set()
    pages_attempted = 0
    pages_retrieved = 0
    detail_urls = []

    def collect_jobs(html, page_url):

        result = extract_jobs(
            html,
            page_url,
            source_id=policy.source_id,
            default_company=company,
        )

        for error in result["errors"]:
            errors.append({
                "url": page_url,
                "error": error,
            })

        for job in result["jobs"]:

            try:
                validate_target_url(
                    job["url"], policy
                )

            except SourceAccessError:
                errors.append({
                    "url": page_url,
                    "error": "Unapproved job URL",
                })
                continue

            identity = (
                job["source_job_id"]
                or job["url"]
            )

            if identity in seen_jobs:
                continue

            seen_jobs.add(identity)

            jobs.append(job)

    with client_factory(policy) as client:

        pages_attempted += 1

        try:
            html = client.fetch_html(career_url)

        except (RetrievalError, SourceAccessError) as exc:
            return {
                "jobs": [],
                "job_count": 0,
                "pages_attempted": 1,
                "pages_retrieved": 0,
                "detail_urls_found": 0,
                "details_not_attempted": 0,
                "errors": [{
                    "url": career_url,
                    "error": str(exc),
                }],
                "status": "failed",
            }

        pages_retrieved += 1

        collect_jobs(html, career_url)

        detail_urls = discover_detail_urls(
            html, career_url, policy
        )

        remaining = max(
            0, policy.max_pages - 1
        )

        selected = detail_urls[:remaining]

        for url in selected:

            pages_attempted += 1

            try:
                detail_html = client.fetch_html(url)

                pages_retrieved += 1

                collect_jobs(detail_html, url)

            except SourceAccessError as exc:

                errors.append({
                    "url": url,
                    "error": str(exc),
                })

            except RetrievalError as exc:

                errors.append({
                    "url": url,
                    "error": str(exc),
                })

                # Stop on retrieval failures rather than
                # continuing requests to a failing source.
                break

    details_not_attempted = max(
        0,
        len(detail_urls) - (pages_attempted - 1)
    )

    status = (
        "partial"
        if errors or details_not_attempted
        else "completed"
    )

    return {
        "jobs": jobs,
        "job_count": len(jobs),
        "pages_attempted": pages_attempted,
        "pages_retrieved": pages_retrieved,
        "detail_urls_found": len(detail_urls),
        "details_not_attempted": details_not_attempted,
        "errors": errors,
        "status": status,
    }

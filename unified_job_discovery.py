"""Unified ATS and governed HTML job discovery."""

from collections import Counter

from live_job_discovery import discover_live_jobs
from html_job_discovery import discover_html_sources
from live_job_ranking import rank_live_discovery


def merge_discovery_results(*discoveries):

    jobs = []
    sources = []
    seen_urls = set()

    duplicate_count = 0
    invalid_count = 0
    retrieved_count = 0

    for discovery in discoveries:

        sources.extend(discovery.get("sources", []))

        for raw in discovery.get("jobs", []):

            retrieved_count += 1

            if not isinstance(raw, dict):
                invalid_count += 1
                continue

            job = dict(raw)
            url = job.get("url")

            if not isinstance(url, str) or not url.strip():
                invalid_count += 1
                continue

            url = url.strip()
            job["url"] = url

            if url in seen_urls:
                duplicate_count += 1
                continue

            seen_urls.add(url)
            jobs.append(job)

    india_jobs = [
        job for job in jobs
        if job.get("country") == "India"
    ]

    statuses = Counter(
        source.get("status", "unknown")
        for source in sources
    )

    return {
        "jobs": jobs,
        "india_jobs": india_jobs,
        "sources": sources,
        "summary": {
            "sources_attempted": len(sources),
            "sources_successful": statuses["success"],
            "sources_failed": statuses["failed"],
            "sources_partial": statuses["partial"],
            "sources_unknown": sum(
                count for status, count in statuses.items()
                if status not in {
                    "success", "failed", "partial"
                }
            ),
            "listings_retrieved": sum(
                source.get("listing_count", 0) or 0
                for source in sources
            ),
            "raw_jobs_retrieved": retrieved_count,
            "duplicate_urls_removed": duplicate_count,
            "invalid_records_removed": invalid_count,
            "total_jobs": len(jobs),
            "india_jobs": len(india_jobs),
            "unknown_country_jobs": sum(
                not job.get("country")
                for job in jobs
            ),
            "india_missing_work_mode": sum(
                not job.get("work_mode")
                for job in india_jobs
            ),
        },
    }


def discover_unified_jobs(
    config=None,
    board_ids=None,
    html_sources=None,
    include_ats=True,
    include_html=False,
    ats_fetcher=None,
    html_discoverer=None,
):

    discoveries = []

    if include_ats:

        discoveries.append(
            discover_live_jobs(
                config=config,
                board_ids=board_ids,
                fetcher=ats_fetcher,
            )
        )

    if include_html:

        discoveries.append(
            discover_html_sources(
                html_sources or [],
                discoverer=html_discoverer,
            )
        )

    return merge_discovery_results(*discoveries)


def discover_and_rank_unified(
    config=None,
    board_ids=None,
    html_sources=None,
    include_ats=True,
    include_html=False,
    existing=None,
    rules=None,
    ats_fetcher=None,
    html_discoverer=None,
):

    discovery = discover_unified_jobs(
        config=config,
        board_ids=board_ids,
        html_sources=html_sources,
        include_ats=include_ats,
        include_html=include_html,
        ats_fetcher=ats_fetcher,
        html_discoverer=html_discoverer,
    )

    return rank_live_discovery(
        discovery,
        existing=existing,
        rules=rules,
    )

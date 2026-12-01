"""Unified ATS, governed HTML and CSV job discovery."""

from collections import Counter

from job_data_quality import (
    quality_check,
    discover_csv_jobs,
)

from live_job_discovery import discover_live_jobs
from html_job_discovery import discover_html_sources
from live_job_ranking import rank_live_discovery


def merge_discovery_results(*discoveries):
    """Validate, merge and deduplicate discovery records."""

    sources = []
    records = []

    for discovery in discoveries:

        sources.extend(discovery.get("sources", []))
        records.extend(discovery.get("jobs", []))

    quality = quality_check(records)

    jobs = quality["jobs"]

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
        "rejected_records": quality["rejected"],
        "summary": {
            "sources_attempted": len(sources),
            "sources_successful": statuses["success"],
            "sources_failed": statuses["failed"],
            "sources_partial": statuses["partial"],
            "sources_unknown": sum(
                count
                for status, count in statuses.items()
                if status not in {
                    "success", "failed", "partial"
                }
            ),
            "listings_retrieved": sum(
                source.get("listing_count", 0) or 0
                for source in sources
            ),
            "raw_jobs_retrieved": quality["raw_count"],
            "duplicate_urls_removed": quality["duplicate_count"],
            "invalid_records_removed": quality["invalid_count"],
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
    csv_data=None,
):
    """Run explicitly selected discovery channels."""

    discoveries = []

    # Validate CSV before initiating external requests.
    csv_discovery = (
        discover_csv_jobs(csv_data)
        if csv_data is not None
        else None
    )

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

    if csv_discovery is not None:

        discoveries.append(csv_discovery)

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
    csv_data=None,
):
    """Discover, validate and rank without importing jobs."""

    discovery = discover_unified_jobs(
        config=config,
        board_ids=board_ids,
        html_sources=html_sources,
        include_ats=include_ats,
        include_html=include_html,
        ats_fetcher=ats_fetcher,
        html_discoverer=html_discoverer,
        csv_data=csv_data,
    )

    result = rank_live_discovery(
        discovery,
        existing=existing,
        rules=rules,
    )

    result["rejected_records"] = discovery[
        "rejected_records"
    ]

    return result

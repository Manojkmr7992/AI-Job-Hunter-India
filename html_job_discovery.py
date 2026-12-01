"""Integrate governed HTML discovery with job ranking."""

from scrapers.html_connector import discover_html_jobs

from scrapers.source_governance import SourceAccessError

from scrapers.http_retrieval import RetrievalError

from live_job_discovery import (
    normalize_location,
    infer_work_mode,
)

from live_job_ranking import rank_live_discovery


def discover_html_sources(sources, discoverer=None):
    """Discover canonical jobs from configured HTML sources."""

    if discoverer is None:
        discoverer = discover_html_jobs

    jobs = []
    reports = []

    for source in sources:

        if source.get("enabled") is not True:
            continue

        policy = source["policy"]

        report = {
            "board_id": policy.source_id,
            "company": source["company"],
            "provider": "html",
            "status": "failed",
            "job_count": 0,
            "listing_count": 0,
            "error": "",
        }

        try:

            result = discoverer(
                policy,
                source["career_url"],
                source["company"],
            )

            normalized = []

            for raw in result["jobs"]:

                job = dict(raw)

                job["location"] = normalize_location(
                    job.get("location", "")
                )

                job["work_mode"] = infer_work_mode(
                    job.get("work_mode", "")
                )

                normalized.append(job)

            status = {
                "completed": "success",
                "partial": "partial",
                "failed": "failed",
            }[result["status"]]

            if status == "failed":
                normalized = []

            jobs.extend(normalized)

            report.update({
                "status": status,
                "job_count": len(normalized),
                "listing_count": len(normalized),
                "pages_attempted": result.get(
                    "pages_attempted", 0
                ),
                "pages_retrieved": result.get(
                    "pages_retrieved", 0
                ),
                "detail_urls_found": result.get(
                    "detail_urls_found", 0
                ),
                "details_not_attempted": result.get(
                    "details_not_attempted", 0
                ),
                "detail_errors": result.get(
                    "errors", []
                ),
                "error": (
                    "Incomplete source retrieval"
                    if status != "success" else ""
                ),
            })

        except (
            SourceAccessError,
            RetrievalError,
            ValueError,
            TypeError,
            KeyError,
        ) as exc:

            report["error"] = str(exc)

        reports.append(report)

    india_jobs = [
        job for job in jobs
        if job.get("country") == "India"
    ]

    return {
        "jobs": jobs,
        "india_jobs": india_jobs,
        "sources": reports,
        "summary": {
            "sources_attempted": len(reports),
            "sources_successful": sum(
                r["status"] == "success"
                for r in reports
            ),
            "sources_failed": sum(
                r["status"] == "failed"
                for r in reports
            ),
            "sources_partial": sum(
                r["status"] == "partial"
                for r in reports
            ),
            "listings_retrieved": len(jobs),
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


def discover_and_rank_html(
    sources,
    existing=None,
    rules=None,
    discoverer=None,
):
    """Discover and rank HTML jobs without persistence."""

    discovery = discover_html_sources(
        sources,
        discoverer=discoverer,
    )

    return rank_live_discovery(
        discovery,
        existing=existing,
        rules=rules,
    )

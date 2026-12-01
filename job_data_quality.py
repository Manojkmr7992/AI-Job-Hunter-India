"""Canonical job validation and authorized CSV ingestion."""

import csv
import io

from urllib.parse import (
    urlsplit,
    parse_qsl,
    urlencode,
)

from live_job_discovery import (
    normalize_location,
    infer_work_mode,
)


REQUIRED_FIELDS = ("title", "company", "url")

TRACKING_PARAMETERS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_content",
    "utm_term",
    "utm_id",
    "gclid",
    "fbclid",
}


def text(value):

    return value.strip() if isinstance(value, str) else ""


def canonical_job_url(value):
    """Validate HTTPS URLs and remove known tracking parameters."""

    value = text(value)

    if not value:
        return ""

    if any(c.isspace() or ord(c) < 32 for c in value):
        return ""

    if chr(92) in value:
        return ""

    try:

        parsed = urlsplit(value)

        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 443)
        ):
            return ""

        pairs = parse_qsl(
            parsed.query,
            keep_blank_values=True,
        )

        filtered = [
            (key, val)
            for key, val in pairs
            if key.casefold() not in TRACKING_PARAMETERS
        ]

        query = (
            parsed.query
            if len(filtered) == len(pairs)
            else urlencode(filtered)
        )

        return parsed._replace(
            netloc=parsed.netloc.lower(),
            fragment="",
            query=query,
        ).geturl()

    except ValueError:

        return ""


def validate_job(raw):
    """Normalize one record without inventing missing evidence."""

    if not isinstance(raw, dict):
        return None, "Invalid record type"

    job = dict(raw)

    for field in (
        "title", "company", "location",
        "country", "work_mode", "description",
        "url",
    ):
        job[field] = text(job.get(field))

    job["url"] = canonical_job_url(job["url"])

    missing = [
        field for field in REQUIRED_FIELDS
        if not job[field]
    ]

    if missing:
        return None, "Missing or invalid: " + ", ".join(missing)

    if job["country"].casefold() in {
        "india", "in", "ind"
    }:
        job["country"] = "India"

    job["original_location"] = (
        text(job.get("original_location"))
        or job["location"]
    )

    job["location"] = normalize_location(
        job["location"]
    )

    job["work_mode"] = infer_work_mode(
        job["work_mode"]
    )

    return job, ""


def merge_duplicate_job(first, second):
    """Enrich duplicates without overriding conflicting core fields."""

    merged = dict(first)

    identity_fields = (
        "title", "company", "country",
        "location", "work_mode",
    )

    conflicts = [
        field for field in identity_fields
        if first.get(field)
        and second.get(field)
        and first[field].casefold()
        != second[field].casefold()
    ]

    if conflicts:
        return merged

    for field in (
        "country", "location", "work_mode",
        "employment_type", "posted_at",
    ):

        if not merged.get(field) and second.get(field):
            merged[field] = second[field]

    if len(second.get("description", "")) > len(
        merged.get("description", "")
    ):

        merged["description"] = second["description"]

    return merged


def quality_check(records):
    """Validate and deduplicate records before ranking."""

    jobs = []
    positions = {}
    rejected = []
    duplicates = 0

    for row, raw in enumerate(records, start=1):

        job, error = validate_job(raw)

        if error:

            rejected.append({
                "row": row,
                "error": error,
            })

            continue

        url = job["url"]

        if url in positions:

            index = positions[url]

            jobs[index] = merge_duplicate_job(
                jobs[index], job
            )

            duplicates += 1
            continue

        positions[url] = len(jobs)
        jobs.append(job)

    return {
        "jobs": jobs,
        "rejected": rejected,
        "duplicate_count": duplicates,
        "invalid_count": len(rejected),
        "raw_count": len(records),
    }


def discover_csv_jobs(data):
    """Read user-supplied CSV bytes without network or database access."""

    if not isinstance(data, bytes):
        raise ValueError("CSV input must be bytes")

    if len(data) > 5 * 1024 * 1024:
        raise ValueError("CSV exceeds 5 MB limit")

    reader = csv.DictReader(
        io.StringIO(data.decode("utf-8-sig"))
    )

    if not reader.fieldnames:
        raise ValueError("CSV header is missing")

    headers = [
        name.strip().lower()
        for name in reader.fieldnames
    ]

    if len(headers) != len(set(headers)):
        raise ValueError("Duplicate CSV headers")

    missing = set(REQUIRED_FIELDS) - set(headers)

    if missing:
        raise ValueError(
            "Missing CSV columns: "
            + ", ".join(sorted(missing))
        )

    reader.fieldnames = headers

    records = []

    for index, raw in enumerate(reader, start=1):

        if index > 10000:
            raise ValueError("CSV exceeds 10000 records")

        if None in raw:
            raise ValueError(
                f"Unexpected extra columns in row {index}"
            )

        raw["source_provider"] = "csv"
        raw["source_board_id"] = "manual_csv"
        raw["source_job_id"] = str(index)

        records.append(raw)

    return {
        "jobs": records,
        "sources": [{
            "board_id": "manual_csv",
            "company": "User-provided opportunities",
            "provider": "csv",
            "status": "success",
            "listing_count": len(records),
            "job_count": len(records),
            "error": "",
        }],
    }

"""Extract Schema.org JobPosting records from HTML."""

import json
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup


def clean_text(value):

    if not isinstance(value, str):
        return ""

    return " ".join(value.split())


def as_list(value):

    if value is None:
        return []

    return value if isinstance(value, list) else [value]


def walk_json(value):

    if isinstance(value, dict):

        yield value

        for child in value.values():
            yield from walk_json(child)

    elif isinstance(value, list):

        for child in value:
            yield from walk_json(child)


def is_job_posting(node):

    types = as_list(node.get("@type"))

    return any(
        item in (
            "JobPosting",
            "https://schema.org/JobPosting",
            "http://schema.org/JobPosting",
        )
        for item in types
        if isinstance(item, str)
    )


def normalize_country(value):

    if isinstance(value, dict):
        value = value.get("name", "")

    country = clean_text(value)

    if country.casefold() in {"in", "ind", "india"}:
        return "India"

    return country


def extract_locations(posting):

    locations = []
    countries = []

    for location in as_list(posting.get("jobLocation")):

        if not isinstance(location, dict):
            continue

        address = location.get("address", {})

        if isinstance(address, str):

            text = clean_text(address)

            if text and text not in locations:
                locations.append(text)

            continue

        if not isinstance(address, dict):
            continue

        country = normalize_country(
            address.get("addressCountry")
        )

        parts = [
            clean_text(address.get("addressLocality")),
            clean_text(address.get("addressRegion")),
            country,
        ]

        text = ", ".join(
            dict.fromkeys(part for part in parts if part)
        )

        if text and text not in locations:
            locations.append(text)

        if country and country not in countries:
            countries.append(country)

    return " | ".join(locations), countries


def extract_remote_countries(posting):

    countries = []

    for requirement in as_list(
        posting.get("applicantLocationRequirements")
    ):

        if not isinstance(requirement, dict):
            continue

        kind = requirement.get("@type")

        if kind not in ("Country", "https://schema.org/Country"):
            continue

        country = normalize_country(
            requirement.get("name")
        )

        if country and country not in countries:
            countries.append(country)

    return countries


def normalize_url(value, page_url):

    if not isinstance(value, str) or not value.strip():
        return ""

    try:

        url = urljoin(page_url, value.strip())
        parsed = urlsplit(url)

        if parsed.scheme != "https":
            return ""

        if not parsed.hostname:
            return ""

        if parsed.username or parsed.password:
            return ""

        if parsed.port not in (None, 443):
            return ""

        return parsed._replace(fragment="").geturl()

    except ValueError:
        return ""


def normalize_posting(
    posting,
    page_url,
    source_id="",
    default_company=""
):

    title = clean_text(posting.get("title"))

    organization = posting.get("hiringOrganization", {})

    company = ""

    if isinstance(organization, dict):
        company = clean_text(organization.get("name"))

    elif isinstance(organization, str):
        company = clean_text(organization)

    company = company or clean_text(default_company)

    url = normalize_url(
        posting.get("url") or page_url,
        page_url
    )

    if not title or not url:
        return None

    location, countries = extract_locations(posting)

    remote = any(
        isinstance(value, str)
        and value.upper() == "TELECOMMUTE"
        for value in as_list(posting.get("jobLocationType"))
    )

    if remote:

        remote_countries = extract_remote_countries(posting)

        if remote_countries:
            countries = remote_countries

        if not location:
            location = (
                "Remote - " + ", ".join(countries)
                if countries else "Remote"
            )

    country = countries[0] if len(countries) == 1 else ""

    raw_description = posting.get("description", "")

    description = ""

    if isinstance(raw_description, str):

        description = clean_text(
            BeautifulSoup(
                raw_description,
                "html.parser"
            ).get_text(" ", strip=True)
        )

    identifier = posting.get("identifier", "")

    if isinstance(identifier, dict):
        identifier = identifier.get("value", "")

    if not isinstance(identifier, (str, int)):
        identifier = ""

    employment_type = ", ".join(
        clean_text(value)
        for value in as_list(posting.get("employmentType"))
        if isinstance(value, str)
    )

    return {
        "title": title,
        "company": company,
        "url": url,
        "location": location,
        "country": country,
        "work_mode": "remote" if remote else "",
        "description": description,
        "employment_type": employment_type,
        "posted_at": clean_text(posting.get("datePosted")),
        "valid_through": clean_text(posting.get("validThrough")),
        "source_provider": "json_ld",
        "source_board_id": source_id,
        "source_job_id": str(identifier),
        "original_location": location,
    }


def extract_jobs(
    html,
    page_url,
    source_id="",
    default_company=""
):

    soup = BeautifulSoup(html, "html.parser")

    jobs = []
    seen = set()
    errors = []

    scripts = soup.find_all(
        "script",
        attrs={"type": "application/ld+json"}
    )

    for index, script in enumerate(scripts):

        raw = script.string or script.get_text()

        try:

            payload = json.loads(raw)

            for node in walk_json(payload):

                if not is_job_posting(node):
                    continue

                job = normalize_posting(
                    node,
                    page_url,
                    source_id,
                    default_company
                )

                if job is None:
                    continue

                key = (
                    job["url"],
                    job["source_job_id"],
                    job["title"].casefold()
                )

                if key in seen:
                    continue

                seen.add(key)
                jobs.append(job)

        except (ValueError, TypeError, RecursionError):

            errors.append(
                f"Invalid JSON-LD script at index {index}"
            )

    return {
        "jobs": jobs,
        "job_count": len(jobs),
        "scripts_found": len(scripts),
        "errors": errors,
    }

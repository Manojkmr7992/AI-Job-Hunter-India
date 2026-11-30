"""Bounded public SmartRecruiters job discovery."""

import json
import re
import time

from urllib.parse import urlsplit

import certifi
import requests

from job_classifier import classify_role


BASE_URL = "https://api.smartrecruiters.com/v1/companies"

TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]+")

MAX_RESPONSE_BYTES = 5 * 1024 * 1024


class SmartRecruitersError(ValueError):
    """SmartRecruiters retrieval or validation failure."""


def validate_token(token):

    if not isinstance(token, str):
        raise SmartRecruitersError("Invalid token")

    if not TOKEN_PATTERN.fullmatch(token):
        raise SmartRecruitersError("Invalid token")

    return token


def build_smartrecruiters_url(token):

    return f"{BASE_URL}/{validate_token(token)}/postings"


def validate_posting_url(url):

    if not isinstance(url, str):
        return ""

    try:
        parsed = urlsplit(url)

        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            return ""

    except ValueError:
        return ""

    return url


class SmartRecruitersClient:

    def __init__(
        self,
        timeout=20,
        page_size=100,
        max_pages=10,
        request_interval=10,
        max_details=50,
        session=None,
    ):

        if not 0 < timeout <= 60:
            raise SmartRecruitersError("Invalid timeout")

        if not isinstance(page_size, int) or not 1 <= page_size <= 100:
            raise SmartRecruitersError("Invalid page size")

        if not isinstance(max_pages, int) or not 1 <= max_pages <= 100:
            raise SmartRecruitersError("Invalid page limit")

        if not 10 <= request_interval <= 60:
            raise SmartRecruitersError("Invalid request interval")

        if not isinstance(max_details, int) or not 1 <= max_details <= 100:
            raise SmartRecruitersError("Invalid detail limit")

        self.timeout = timeout
        self.page_size = page_size
        self.max_pages = max_pages
        self.request_interval = request_interval
        self.max_details = max_details

        self.session = (
            session if session is not None
            else requests.Session()
        )

        self.session.trust_env = False

        self.session.headers.update({
            "User-Agent": "AI-Job-Hunter-India/1.0",
            "Accept": "application/json",
        })

        self.last_request = None
        self.request_count = 0

    def _get_json(self, url, params=None):

        if self.last_request is not None:

            elapsed = time.monotonic() - self.last_request

            time.sleep(
                max(0, self.request_interval - elapsed)
            )

        self.last_request = time.monotonic()
        self.request_count += 1

        try:

            with self.session.get(
                url,
                params=params,
                timeout=self.timeout,
                verify=certifi.where(),
                allow_redirects=False,
                stream=True,
            ) as response:

                if response.status_code != 200:

                    raise SmartRecruitersError(
                        f"HTTP {response.status_code}"
                    )

                content_type = response.headers.get(
                    "Content-Type", ""
                ).split(";")[0].strip().lower()

                if not (
                    content_type == "application/json"
                    or content_type.endswith("+json")
                ):
                    raise SmartRecruitersError(
                        "Invalid response content type"
                    )

                body = bytearray()

                started = time.monotonic()

                for chunk in response.iter_content(8192):

                    if time.monotonic() - started > self.timeout:
                        raise SmartRecruitersError(
                            "Download time limit exceeded"
                        )

                    body.extend(chunk)

                    if len(body) > MAX_RESPONSE_BYTES:
                        raise SmartRecruitersError(
                            "Response size limit exceeded"
                        )

                payload = json.loads(body)

        except (
            requests.RequestException,
            json.JSONDecodeError,
            UnicodeDecodeError,
        ) as exc:

            raise SmartRecruitersError(
                f"API retrieval failed: {type(exc).__name__}"
            ) from exc

        if not isinstance(payload, dict):
            raise SmartRecruitersError("Invalid API payload")

        return payload

    def list_india_postings(self, token):

        endpoint = build_smartrecruiters_url(token)

        offset = 0
        seen = set()
        jobs = []

        duplicates = 0
        invalid = 0
        non_india = 0
        pages = 0
        total = None
        status = "page_limit"

        for _ in range(self.max_pages):

            payload = self._get_json(
                endpoint,
                {
                    "country": "in",
                    "limit": self.page_size,
                    "offset": offset,
                    "destination": "PUBLIC",
                }
            )

            content = payload.get("content")
            total = payload.get("totalFound")

            if not isinstance(content, list):
                raise SmartRecruitersError(
                    "Invalid postings collection"
                )

            if type(total) is not int or total < 0:
                raise SmartRecruitersError(
                    "Invalid reported total"
                )

            if len(content) > self.page_size:
                raise SmartRecruitersError(
                    "Unexpected page size"
                )

            pages += 1

            if not content:

                status = (
                    "completed"
                    if offset >= total
                    else "incomplete_empty_page"
                )

                break

            new_ids = 0

            for raw in content:

                if not isinstance(raw, dict):
                    invalid += 1
                    continue

                posting_id = raw.get("id")

                if type(posting_id) is int:
                    posting_id = str(posting_id)

                title = raw.get("name")
                location = raw.get("location")

                if (
                    not isinstance(posting_id, str)
                    or not TOKEN_PATTERN.fullmatch(posting_id)
                    or not isinstance(title, str)
                    or not title.strip()
                    or not isinstance(location, dict)
                ):
                    invalid += 1
                    continue

                if posting_id in seen:
                    duplicates += 1
                    continue

                seen.add(posting_id)
                new_ids += 1

                country = str(
                    location.get("country") or ""
                ).casefold()

                if country not in {"in", "ind", "india"}:
                    non_india += 1
                    continue

                job = dict(raw)
                job["id"] = posting_id

                jobs.append(job)

            offset += len(content)

            if new_ids == 0:
                status = "repeated_or_invalid_page"
                break

            if offset >= total:
                status = "completed"
                break

        return {
            "jobs": jobs,
            "reported_total": total,
            "pages": pages,
            "duplicates": duplicates,
            "invalid_records": invalid,
            "non_india_records": non_india,
            "status": status,
        }

    def fetch_details(self, token, posting_id):

        endpoint = build_smartrecruiters_url(token)

        posting_id = validate_token(posting_id)

        return self._get_json(
            f"{endpoint}/{posting_id}"
        )

    def discover(self, token):

        inventory = self.list_india_postings(token)

        candidates = [
            raw for raw in inventory["jobs"]
            if classify_role(
                raw["name"]
            ).get("primary_role")
        ]

        enriched = []
        detail_errors = []

        for raw in candidates[:self.max_details]:

            try:

                details = self.fetch_details(
                    token,
                    raw["id"],
                )

                returned_id = details.get("id")

                if (
                    returned_id is not None
                    and str(returned_id) != raw["id"]
                ):
                    raise SmartRecruitersError(
                        "Posting ID mismatch"
                    )

                url = validate_posting_url(
                    details.get("postingUrl")
                ) or validate_posting_url(
                    details.get("applyUrl")
                )

                if not url:
                    raise SmartRecruitersError(
                        "Missing valid vacancy URL"
                    )

                job_ad = details.get("jobAd") or {}

                if not isinstance(job_ad, dict):
                    raise SmartRecruitersError(
                        "Invalid job advertisement"
                    )

                sections = job_ad.get("sections") or {}

                if not isinstance(sections, dict):
                    raise SmartRecruitersError(
                        "Invalid description sections"
                    )

                descriptions = []

                for section in sections.values():

                    if not isinstance(section, dict):
                        continue

                    text = section.get("text")

                    if isinstance(text, str) and text.strip():
                        descriptions.append(text)

                if not descriptions:
                    raise SmartRecruitersError(
                        "Missing job description"
                    )

                job = dict(raw)

                job["postingUrl"] = url

                job["descriptionHtml"] = "\n".join(
                    descriptions
                )

                enriched.append(job)

            except SmartRecruitersError as exc:

                detail_errors.append({
                    "id": raw["id"],
                    "error": str(exc),
                })

                # Stop detail requests when the source
                # denies access or requests throttling.
                if str(exc) in {
                    "HTTP 401",
                    "HTTP 403",
                    "HTTP 429",
                    "HTTP 503",
                }:
                    break

        return {
            "jobs": enriched,
            "listing_count": len(inventory["jobs"]),
            "reported_total": inventory["reported_total"],
            "pages": inventory["pages"],
            "matched_roles": len(candidates),
            "details_retrieved": len(enriched),
            "detail_errors": detail_errors,
            "details_not_attempted": (
                len(candidates)
                - len(enriched)
                - len(detail_errors)
            ),
            "duplicates": inventory["duplicates"],
            "invalid_records": inventory["invalid_records"],
            "non_india_records": inventory["non_india_records"],
            "status": (
                "completed"
                if (
                    inventory["status"] == "completed"
                    and len(enriched) == len(candidates)
                    and not inventory["invalid_records"]
                    and not inventory["duplicates"]
                    and not inventory["non_india_records"]
                )
                else "partial"
            ),
            "inventory_status": inventory["status"],
        }

    def close(self):
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

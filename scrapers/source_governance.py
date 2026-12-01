"""Source-level authorization and URL validation."""

from dataclasses import dataclass
from urllib.parse import urlsplit


class SourceAccessError(ValueError):
    """Raised when automated source access is not permitted."""


SUPPORTED_METHODS = {
    "public_api",
    "json_ld",
    "static_html",
    "scrapy",
    "playwright",
}


@dataclass(frozen=True)
class SourcePolicy:

    source_id: str
    allowed_domains: tuple[str, ...]
    access_method: str
    approved: bool = False
    requests_per_minute: int = 6
    max_pages: int = 10
    timeout_seconds: int = 20
    respect_robots_txt: bool = True
    evidence_url: str = ""


def validate_source_policy(policy: SourcePolicy) -> None:

    if not policy.source_id.strip():
        raise SourceAccessError("Missing source identifier")

    if policy.approved is not True:
        raise SourceAccessError("Source access is not approved")

    if policy.access_method not in SUPPORTED_METHODS:
        raise SourceAccessError("Unsupported access method")

    if not policy.allowed_domains:
        raise SourceAccessError("No allowed domains configured")

    if not policy.respect_robots_txt:
        raise SourceAccessError("Robots compliance is required")

    if not 1 <= policy.requests_per_minute <= 60:
        raise SourceAccessError("Invalid request limit")

    if not 1 <= policy.max_pages <= 100:
        raise SourceAccessError("Invalid page limit")

    if not 1 <= policy.timeout_seconds <= 60:
        raise SourceAccessError("Invalid timeout")

    evidence = urlsplit(policy.evidence_url)

    if evidence.scheme != "https" or not evidence.hostname:
        raise SourceAccessError("Missing HTTPS approval evidence")


def validate_target_url(
    url: str,
    policy: SourcePolicy
) -> str:

    validate_source_policy(policy)

    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise SourceAccessError("Invalid target URL") from exc

    if parsed.scheme != "https":
        raise SourceAccessError("HTTPS is required")

    if parsed.username or parsed.password:
        raise SourceAccessError("URL credentials are prohibited")

    if port not in (None, 443):
        raise SourceAccessError("Unsupported target port")

    hostname = (parsed.hostname or "").lower()

    allowed = {
        domain.lower().strip()
        for domain in policy.allowed_domains
    }

    if hostname not in allowed:
        raise SourceAccessError("Target domain is not approved")

    return url

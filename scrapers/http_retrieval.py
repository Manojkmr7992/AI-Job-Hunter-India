"""Governed HTTP retrieval for approved career sources."""

import ipaddress
import socket
import time

from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import certifi
import requests

from scrapers.source_governance import (
    SourceAccessError,
    validate_source_policy,
    validate_target_url,
)


USER_AGENT = "AI-Job-Hunter-India/1.0"

MAX_HTML_BYTES = 5 * 1024 * 1024

MAX_ROBOTS_BYTES = 512 * 1024


class RetrievalError(RuntimeError):
    """Raised when a page cannot be safely retrieved."""


def validate_public_host(url):

    hostname = urlsplit(url).hostname

    if not hostname:
        raise SourceAccessError("Missing hostname")

    try:

        addresses = socket.getaddrinfo(
            hostname,
            443,
            type=socket.SOCK_STREAM
        )

    except OSError as exc:

        raise RetrievalError(
            "DNS resolution failed"
        ) from exc

    if not addresses:
        raise RetrievalError("No DNS addresses found")

    for address in addresses:

        ip = ipaddress.ip_address(
            address[4][0].split("%")[0]
        )

        if not ip.is_global or ip.is_multicast:

            raise SourceAccessError(
                "Non-public network destination rejected"
            )


class GovernedHTTPClient:

    def __init__(self, policy, session=None):

        validate_source_policy(policy)

        if policy.access_method not in {
            "json_ld",
            "static_html"
        }:
            raise SourceAccessError(
                "Unsupported HTTP retrieval method"
            )

        self.policy = policy

        self.session = (
            session if session is not None
            else requests.Session()
        )

        self.session.trust_env = False

        self.last_request = None

        self.pages_retrieved = 0

        self.robots_cache = {}

        self.minimum_interval = (
            60 / policy.requests_per_minute
        )

    def close(self):

        self.session.close()

    def __enter__(self):

        return self

    def __exit__(self, *args):

        self.close()

    def _throttle(self, interval=None):

        interval = max(
            self.minimum_interval,
            interval or 0
        )

        if self.last_request is not None:

            elapsed = (
                time.monotonic() - self.last_request
            )

            if elapsed < interval:
                time.sleep(interval - elapsed)

        self.last_request = time.monotonic()

    def _request(
        self,
        url,
        max_bytes,
        interval=None,
        robots=False
    ):

        validate_target_url(url, self.policy)

        validate_public_host(url)

        self._throttle(interval)

        try:

            with self.session.get(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": (
                        "text/plain" if robots
                        else "text/html,application/xhtml+xml"
                    ),
                },
                timeout=self.policy.timeout_seconds,
                verify=certifi.where(),
                allow_redirects=False,
                stream=True,
            ) as response:

                if robots and response.status_code == 404:
                    return ""

                if response.status_code != 200:

                    raise RetrievalError(
                        f"HTTP {response.status_code}"
                    )

                content_type = response.headers.get(
                    "Content-Type", ""
                ).lower().split(";")[0].strip()

                allowed_types = (
                    {"text/plain"} if robots
                    else {
                        "text/html",
                        "application/xhtml+xml"
                    }
                )

                if content_type not in allowed_types:

                    raise RetrievalError(
                        "Unexpected content type"
                    )

                chunks = bytearray()

                started = time.monotonic()

                for chunk in response.iter_content(
                    chunk_size=8192
                ):

                    if (
                        time.monotonic() - started
                        > self.policy.timeout_seconds
                    ):
                        raise RetrievalError(
                            "Response download deadline exceeded"
                        )

                    chunks.extend(chunk)

                    if len(chunks) > max_bytes:

                        raise RetrievalError(
                            "Response size limit exceeded"
                        )

                encoding = response.encoding or "utf-8"

                try:

                    return chunks.decode(
                        encoding,
                        errors="replace"
                    )

                except LookupError:

                    return chunks.decode(
                        "utf-8",
                        errors="replace"
                    )

        except requests.RequestException as exc:

            raise RetrievalError(
                "HTTP request failed"
            ) from exc

    def _robots_policy(self, url):

        parsed = urlsplit(url)

        origin = f"{parsed.scheme}://{parsed.netloc}"

        if origin not in self.robots_cache:

            robots_url = origin + "/robots.txt"

            content = self._request(
                robots_url,
                MAX_ROBOTS_BYTES,
                robots=True
            )

            parser = RobotFileParser()

            parser.set_url(robots_url)

            parser.parse(content.splitlines())

            self.robots_cache[origin] = parser

        return self.robots_cache[origin]

    def fetch_html(self, url):

        validate_target_url(url, self.policy)

        if self.pages_retrieved >= self.policy.max_pages:

            raise RetrievalError(
                "Page retrieval limit reached"
            )

        robots = self._robots_policy(url)

        if not robots.can_fetch(USER_AGENT, url):

            raise SourceAccessError(
                "Robots.txt disallows target URL"
            )

        delay = robots.crawl_delay(USER_AGENT) or 0

        rate = robots.request_rate(USER_AGENT)

        if rate and rate.requests > 0:

            delay = max(
                delay,
                rate.seconds / rate.requests
            )

        self.pages_retrieved += 1

        return self._request(
            url,
            MAX_HTML_BYTES,
            interval=delay
        )

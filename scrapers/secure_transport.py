"""DNS-pinned HTTPS transport for approved sources."""

import ssl

from contextlib import contextmanager
from urllib.parse import urlsplit

import certifi
from urllib3 import HTTPSConnectionPool
from urllib3.exceptions import HTTPError

from scrapers.secure_dns import (
    DNSValidationError,
    resolve_public_addresses,
)


class SecureTransportError(RuntimeError):
    """Raised when secure HTTPS retrieval fails."""


@contextmanager
def pinned_get(
    url,
    *,
    timeout=20,
    user_agent="AI-Job-Hunter-India/1.0",
    accept="text/html,application/xhtml+xml",
):
    """Retrieve an HTTPS resource using a validated IP."""

    try:
        parsed = urlsplit(url)

        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 443)
            or parsed.fragment
        ):
            raise SecureTransportError(
                "Invalid HTTPS destination"
            )

    except (ValueError, TypeError) as exc:
        raise SecureTransportError(
            "Invalid HTTPS URL"
        ) from exc

    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not 0 < timeout <= 60
    ):
        raise SecureTransportError(
            "Invalid request timeout"
        )

    hostname = parsed.hostname

    try:
        addresses = resolve_public_addresses(
            hostname
        )

    except DNSValidationError as exc:
        raise SecureTransportError(
            "Secure DNS validation failed"
        ) from exc

    pinned_ip = addresses[0]

    target = parsed.path or "/"

    if parsed.query:
        target += "?" + parsed.query

    context = ssl.create_default_context(
        cafile=certifi.where()
    )

    pool = HTTPSConnectionPool(
        host=pinned_ip,
        port=443,
        server_hostname=hostname,
        assert_hostname=hostname,
        ssl_context=context,
        cert_reqs=ssl.CERT_REQUIRED,
        timeout=timeout,
        retries=False,
        maxsize=1,
        block=True,
    )

    response = None

    try:
        host_header = (
            f"[{hostname}]"
            if ":" in hostname
            else hostname
        )

        response = pool.urlopen(
            method="GET",
            url=target,
            headers={
                "Host": host_header,
                "User-Agent": user_agent,
                "Accept": accept,
            },
            redirect=False,
            retries=False,
            preload_content=False,
            assert_same_host=True,
            timeout=timeout,
        )

        yield response

    except (HTTPError, OSError) as exc:
        raise SecureTransportError(
            "Pinned HTTPS request failed"
        ) from exc

    finally:
        try:
            if response is not None:
                response.close()
        finally:
            pool.close()

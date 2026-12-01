"""Compatibility adapter for DNS-pinned HTTP retrieval."""

from contextlib import contextmanager
from email.message import Message

import requests

from scrapers.secure_transport import (
    SecureTransportError,
    pinned_get,
)


class PinnedResponse:
    """Expose the response interface used by retrieval."""

    def __init__(self, response):

        self._response = response

        self.status_code = response.status

        self.headers = response.headers

        message = Message()

        message["Content-Type"] = (
            response.headers.get(
                "Content-Type", ""
            )
        )

        self.encoding = (
            message.get_content_charset()
            or "utf-8"
        )

    def iter_content(self, chunk_size=8192):

        yield from self._response.stream(
            amt=chunk_size,
            decode_content=True,
        )


class PinnedSession:
    """Minimal governed session using pinned HTTPS."""

    def __init__(self):

        self.trust_env = False

        self.closed = False

    @contextmanager
    def get(
        self,
        url,
        *,
        headers,
        timeout,
        verify,
        allow_redirects=False,
        stream=True,
    ):

        if self.closed:
            raise requests.RequestException(
                "Session is closed"
            )

        if not verify:
            raise requests.RequestException(
                "TLS verification is required"
            )

        if allow_redirects is not False:
            raise requests.RequestException(
                "Redirects are not permitted"
            )

        if stream is not True:
            raise requests.RequestException(
                "Streaming is required"
            )

        if self.trust_env is not False:
            raise requests.RequestException(
                "Environment proxies are not permitted"
            )

        try:

            with pinned_get(
                url,
                timeout=timeout,
                user_agent=headers.get(
                    "User-Agent",
                    "AI-Job-Hunter-India/1.0",
                ),
                accept=headers.get(
                    "Accept",
                    "text/html",
                ),
            ) as response:

                yield PinnedResponse(response)

        except SecureTransportError as exc:

            raise requests.RequestException(
                "Secure HTTPS retrieval failed"
            ) from exc

    def close(self):

        self.closed = True

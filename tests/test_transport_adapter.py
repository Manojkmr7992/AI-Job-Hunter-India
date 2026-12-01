from contextlib import contextmanager
from unittest.mock import Mock

import pytest
import requests

from scrapers.secure_transport import (
    SecureTransportError,
)

from scrapers.transport_adapter import (
    PinnedSession,
)


URL = "https://careers.example.com/jobs"

OPTIONS = {
    "headers": {
        "User-Agent": "AI-Job-Hunter-India/1.0",
        "Accept": "text/html",
    },
    "timeout": 20,
    "verify": True,
    "allow_redirects": False,
    "stream": True,
}


@pytest.fixture
def transport(monkeypatch):

    response = Mock()

    response.status = 200

    response.headers = {
        "Content-Type": "text/html; charset=utf-8"
    }

    response.stream.return_value = [
        b"<html>",
        b"Job",
        b"</html>",
    ]

    @contextmanager
    def fake_get(*args, **kwargs):
        yield response

    getter = Mock(side_effect=fake_get)

    monkeypatch.setattr(
        "scrapers.transport_adapter.pinned_get",
        getter,
    )

    return getter, response


def test_response_compatibility(transport):

    getter, response = transport

    session = PinnedSession()

    with session.get(URL, **OPTIONS) as result:

        assert result.status_code == 200

        assert result.headers == response.headers

        assert result.encoding == "utf-8"

        assert b"".join(
            result.iter_content()
        ) == b"<html>Job</html>"

    getter.assert_called_once()


def test_request_configuration(transport):

    getter, _ = transport

    with PinnedSession().get(URL, **OPTIONS):
        pass

    getter.assert_called_once_with(
        URL,
        timeout=20,
        user_agent="AI-Job-Hunter-India/1.0",
        accept="text/html",
    )


@pytest.mark.parametrize(
    "content_type,expected",
    [
        ("text/html", "utf-8"),
        ("text/plain; charset=utf-8", "utf-8"),
        ("text/html; charset=iso-8859-1", "iso-8859-1"),
    ],
)
def test_response_encoding(
    transport, content_type, expected
):

    _, response = transport

    response.headers = {
        "Content-Type": content_type
    }

    with PinnedSession().get(
        URL, **OPTIONS
    ) as result:

        assert result.encoding == expected


def test_stream_configuration(transport):

    _, response = transport

    with PinnedSession().get(
        URL, **OPTIONS
    ) as result:

        list(result.iter_content(4096))

    response.stream.assert_called_once_with(
        amt=4096,
        decode_content=True,
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"verify": False},
        {"allow_redirects": True},
        {"stream": False},
    ],
)
def test_unsafe_options_blocked(
    transport, overrides
):

    getter, _ = transport

    options = {**OPTIONS, **overrides}

    with pytest.raises(requests.RequestException):

        with PinnedSession().get(URL, **options):
            pass

    getter.assert_not_called()


def test_environment_proxy_blocked(transport):

    getter, _ = transport

    session = PinnedSession()

    session.trust_env = True

    with pytest.raises(requests.RequestException):

        with session.get(URL, **OPTIONS):
            pass

    getter.assert_not_called()


def test_closed_session_blocked(transport):

    getter, _ = transport

    session = PinnedSession()

    session.close()

    with pytest.raises(requests.RequestException):

        with session.get(URL, **OPTIONS):
            pass

    getter.assert_not_called()


def test_transport_error_translation(transport):

    getter, _ = transport

    getter.side_effect = SecureTransportError(
        "Connection failed"
    )

    with pytest.raises(requests.RequestException):

        with PinnedSession().get(URL, **OPTIONS):
            pass

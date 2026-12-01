from dataclasses import replace
from unittest.mock import Mock

import pytest
import requests

from scrapers.source_governance import (
    SourcePolicy,
    SourceAccessError,
)

from scrapers.http_retrieval import (
    GovernedHTTPClient,
    RetrievalError,
    validate_public_host,
    MAX_HTML_BYTES,
)


URL = "https://careers.example.com/jobs/123"


@pytest.fixture
def policy():

    return SourcePolicy(
        source_id="example_bank",
        allowed_domains=("careers.example.com",),
        access_method="json_ld",
        approved=True,
        evidence_url="https://example.com/policy",
    )


def response(
    body,
    status=200,
    content_type="text/html"
):

    result = Mock()

    result.status_code = status

    result.headers = {
        "Content-Type": content_type
    }

    result.encoding = "utf-8"

    result.iter_content.return_value = [body]

    result.__enter__ = Mock(return_value=result)

    result.__exit__ = Mock(return_value=False)

    return result


@pytest.fixture
def client(policy, monkeypatch):

    monkeypatch.setattr(
        "scrapers.http_retrieval.validate_public_host",
        lambda url: None
    )

    monkeypatch.setattr(
        "scrapers.http_retrieval.time.sleep",
        lambda seconds: None
    )

    session = Mock()

    return GovernedHTTPClient(
        policy,
        session=session
    )


def robots_response(body=b"User-agent: *\nAllow: /"):

    return response(
        body,
        content_type="text/plain"
    )


def test_successful_retrieval(client):

    client.session.get.side_effect = [
        robots_response(),
        response(b"<html>Job posting</html>"),
    ]

    html = client.fetch_html(URL)

    assert html == "<html>Job posting</html>"

    assert client.pages_retrieved == 1

    assert client.session.get.call_count == 2


def test_robots_disallowed(client):

    client.session.get.return_value = robots_response(
        b"User-agent: *\nDisallow: /jobs"
    )

    with pytest.raises(SourceAccessError):
        client.fetch_html(URL)

    assert client.session.get.call_count == 1


def test_missing_robots(client):

    client.session.get.side_effect = [
        response(b"", status=404),
        response(b"<html>Job</html>"),
    ]

    assert client.fetch_html(URL) == "<html>Job</html>"


def test_robots_server_error(client):

    client.session.get.return_value = response(
        b"", status=503
    )

    with pytest.raises(RetrievalError):
        client.fetch_html(URL)


def test_unapproved_domain(client):

    with pytest.raises(SourceAccessError):

        client.fetch_html(
            "https://unknown.example.com/jobs"
        )

    client.session.get.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [301, 302, 403, 404, 429, 500, 503]
)
def test_http_errors(client, status):

    client.session.get.side_effect = [
        robots_response(),
        response(b"", status=status),
    ]

    with pytest.raises(RetrievalError):
        client.fetch_html(URL)


def test_invalid_content_type(client):

    client.session.get.side_effect = [
        robots_response(),
        response(
            b'{"jobs":[]}',
            content_type="application/json"
        ),
    ]

    with pytest.raises(RetrievalError):
        client.fetch_html(URL)


def test_response_size_limit(client):

    client.session.get.side_effect = [
        robots_response(),
        response(b"x" * (MAX_HTML_BYTES + 1)),
    ]

    with pytest.raises(RetrievalError):
        client.fetch_html(URL)


def test_page_limit(client):

    client.policy = replace(
        client.policy,
        max_pages=1
    )

    client.session.get.side_effect = [
        robots_response(),
        response(b"<html>Job</html>"),
    ]

    client.fetch_html(URL)

    with pytest.raises(RetrievalError):
        client.fetch_html(URL)

    assert client.session.get.call_count == 2


def test_robots_cache(client):

    client.session.get.side_effect = [
        robots_response(),
        response(b"<html>Job 1</html>"),
        response(b"<html>Job 2</html>"),
    ]

    client.fetch_html(URL)
    client.fetch_html(URL)

    assert client.session.get.call_count == 3


def test_ssl_and_redirect_settings(client):

    client.session.get.side_effect = [
        robots_response(),
        response(b"<html>Job</html>"),
    ]

    client.fetch_html(URL)

    for call in client.session.get.call_args_list:

        assert call.kwargs["verify"]

        assert call.kwargs["allow_redirects"] is False

        assert call.kwargs["stream"] is True


def test_request_timeout(client):

    client.session.get.side_effect = requests.Timeout()

    with pytest.raises(RetrievalError):
        client.fetch_html(URL)


def test_unapproved_source(policy):

    with pytest.raises(SourceAccessError):

        GovernedHTTPClient(
            replace(policy, approved=False)
        )


def test_unsupported_method(policy):

    with pytest.raises(SourceAccessError):

        GovernedHTTPClient(
            replace(policy, access_method="playwright")
        )


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "192.168.1.1",
        "::1",
    ]
)
def test_private_dns_destination(monkeypatch, address):

    monkeypatch.setattr(
        "scrapers.http_retrieval.socket.getaddrinfo",
        lambda *args, **kwargs: [
            (None, None, None, None, (address, 443))
        ]
    )

    with pytest.raises(SourceAccessError):
        validate_public_host(URL)


def test_public_dns_destination(monkeypatch):

    monkeypatch.setattr(
        "scrapers.http_retrieval.socket.getaddrinfo",
        lambda *args, **kwargs: [
            (None, None, None, None, ("8.8.8.8", 443))
        ]
    )

    validate_public_host(URL)


def test_dns_failure(monkeypatch):

    def fail(*args, **kwargs):
        raise OSError("DNS failed")

    monkeypatch.setattr(
        "scrapers.http_retrieval.socket.getaddrinfo",
        fail
    )

    with pytest.raises(RetrievalError):
        validate_public_host(URL)


def test_throttling(client, monkeypatch):

    sleep = Mock()

    monkeypatch.setattr(
        "scrapers.http_retrieval.time.sleep",
        sleep
    )

    monkeypatch.setattr(
        "scrapers.http_retrieval.time.monotonic",
        lambda: 100
    )

    client.last_request = 98

    client._throttle()

    sleep.assert_called_once_with(8)


def test_robots_crawl_delay(client, monkeypatch):

    throttle = Mock()

    monkeypatch.setattr(
        client,
        "_throttle",
        throttle
    )

    client.session.get.side_effect = [
        robots_response(
            b"User-agent: *\nCrawl-delay: 30"
        ),
        response(b"<html>Job</html>"),
    ]

    client.fetch_html(URL)

    assert throttle.call_args.args == (30,)


def test_context_manager(client):

    with client:
        pass

    client.session.close.assert_called_once()


@pytest.mark.parametrize(
    "path,allowed",
    [
        ("/careers", True),
        ("/private/jobs", False),
        ("/jobs/internal/123", False),
        ("/jobs/public/123", True),
        ("/documents/job.pdf", False),
        ("/documents/job.pdf.html", True),
    ],
)
def test_protego_rule_integration(
    client, path, allowed
):
    rules = (
        b"User-agent: *\n"
        b"Disallow: /private/\n"
        b"Disallow: /jobs/*\n"
        b"Allow: /jobs/public/\n"
        b"Disallow: /*.pdf$\n"
    )

    client.session.get.side_effect = [
        robots_response(rules),
        response(b"<html>Job</html>"),
    ]

    url = "https://careers.example.com" + path

    if allowed:
        assert client.fetch_html(url) == (
            "<html>Job</html>"
        )
        assert client.session.get.call_count == 2
    else:
        with pytest.raises(SourceAccessError):
            client.fetch_html(url)

        assert client.session.get.call_count == 1
        assert client.pages_retrieved == 0


def test_protego_request_rate(
    client, monkeypatch
):
    throttle = Mock()
    monkeypatch.setattr(
        client, "_throttle", throttle
    )

    client.session.get.side_effect = [
        robots_response(
            b"User-agent: *\n"
            b"Request-rate: 2/60"
        ),
        response(b"<html>Job</html>"),
    ]

    client.fetch_html(URL)

    assert throttle.call_args.args == (30,)


def test_protego_stricter_delay_preserved(
    client, monkeypatch
):
    throttle = Mock()
    monkeypatch.setattr(
        client, "_throttle", throttle
    )

    client.session.get.side_effect = [
        robots_response(
            b"User-agent: *\n"
            b"Crawl-delay: 45\n"
            b"Request-rate: 2/60"
        ),
        response(b"<html>Job</html>"),
    ]

    client.fetch_html(URL)

    assert throttle.call_args.args == (45,)


def test_protego_specific_user_agent(client):
    client.session.get.side_effect = [
        robots_response(
            b"User-agent: *\n"
            b"Allow: /\n"
            b"User-agent: AI-Job-Hunter-India\n"
            b"Disallow: /jobs/"
        ),
    ]

    with pytest.raises(SourceAccessError):
        client.fetch_html(URL)

    assert client.session.get.call_count == 1


def test_default_transport_is_pinned(policy):

    from scrapers.transport_adapter import PinnedSession

    with GovernedHTTPClient(policy) as client:

        assert isinstance(client.session, PinnedSession)

        assert client.session.trust_env is False


def test_pinned_transport_integration(policy, monkeypatch):

    from contextlib import contextmanager

    monkeypatch.setattr(
        "scrapers.http_retrieval.validate_public_host",
        lambda url: None,
    )

    monkeypatch.setattr(
        "scrapers.http_retrieval.time.sleep",
        lambda seconds: None,
    )

    calls = []

    @contextmanager
    def fake_pinned_get(url, **kwargs):

        calls.append((url, kwargs))

        result = Mock()
        result.status = 200

        if url.endswith("/robots.txt"):

            result.headers = {
                "Content-Type": "text/plain"
            }

            result.stream.return_value = [
                b"User-agent: *\nAllow: /"
            ]

        else:

            result.headers = {
                "Content-Type": "text/html"
            }

            result.stream.return_value = [
                b"<html>Job posting</html>"
            ]

        yield result

    monkeypatch.setattr(
        "scrapers.transport_adapter.pinned_get",
        fake_pinned_get,
    )

    with GovernedHTTPClient(policy) as client:

        html = client.fetch_html(URL)

        assert html == "<html>Job posting</html>"

        assert client.pages_retrieved == 1

    assert len(calls) == 2

    assert calls[0][0] == (
        "https://careers.example.com/robots.txt"
    )

    assert calls[0][1]["accept"] == "text/plain"

    assert calls[1][0] == URL

    assert calls[1][1]["accept"] == (
        "text/html,application/xhtml+xml"
    )


def test_pinned_transport_respects_robots(
    policy, monkeypatch
):

    from contextlib import contextmanager

    monkeypatch.setattr(
        "scrapers.http_retrieval.validate_public_host",
        lambda url: None,
    )

    calls = []

    @contextmanager
    def fake_pinned_get(url, **kwargs):

        calls.append(url)

        result = Mock()
        result.status = 200

        result.headers = {
            "Content-Type": "text/plain"
        }

        result.stream.return_value = [
            b"User-agent: *\nDisallow: /jobs/"
        ]

        yield result

    monkeypatch.setattr(
        "scrapers.transport_adapter.pinned_get",
        fake_pinned_get,
    )

    with GovernedHTTPClient(policy) as client:

        with pytest.raises(SourceAccessError):

            client.fetch_html(URL)

        assert client.pages_retrieved == 0

    assert calls == [
        "https://careers.example.com/robots.txt"
    ]


def test_pinned_transport_failure(
    policy, monkeypatch
):

    from scrapers.secure_transport import (
        SecureTransportError,
    )

    monkeypatch.setattr(
        "scrapers.http_retrieval.validate_public_host",
        lambda url: None,
    )

    getter = Mock(
        side_effect=SecureTransportError(
            "Unsafe destination"
        )
    )

    monkeypatch.setattr(
        "scrapers.transport_adapter.pinned_get",
        getter,
    )

    with GovernedHTTPClient(policy) as client:

        with pytest.raises(RetrievalError):

            client.fetch_html(URL)

        assert client.pages_retrieved == 0

    getter.assert_called_once()


def test_default_pinned_session_cleanup(policy):

    with GovernedHTTPClient(policy) as client:

        session = client.session

        assert session.closed is False

    assert session.closed is True

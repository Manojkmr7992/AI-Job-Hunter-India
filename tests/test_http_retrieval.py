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

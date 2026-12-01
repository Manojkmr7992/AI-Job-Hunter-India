import ssl

from unittest.mock import Mock

import pytest

from urllib3.exceptions import HTTPError

from scrapers.secure_dns import DNSValidationError

from scrapers.secure_transport import (
    SecureTransportError,
    pinned_get,
)


URL = "https://careers.example.com/jobs?country=IN"


@pytest.fixture
def transport(monkeypatch):

    resolver = Mock(
        return_value=("8.8.8.8", "1.1.1.1")
    )

    response = Mock()
    pool = Mock()
    pool.urlopen.return_value = response

    factory = Mock(return_value=pool)

    monkeypatch.setattr(
        "scrapers.secure_transport.resolve_public_addresses",
        resolver,
    )

    monkeypatch.setattr(
        "scrapers.secure_transport.HTTPSConnectionPool",
        factory,
    )

    return resolver, factory, pool, response


def test_pinned_destination(transport):

    resolver, factory, pool, response = transport

    with pinned_get(URL) as result:
        assert result is response

    resolver.assert_called_once_with(
        "careers.example.com"
    )

    assert factory.call_args.kwargs["host"] == (
        "8.8.8.8"
    )


def test_tls_hostname_preserved(transport):

    _, factory, _, _ = transport

    with pinned_get(URL):
        pass

    settings = factory.call_args.kwargs

    assert settings["server_hostname"] == (
        "careers.example.com"
    )

    assert settings["assert_hostname"] == (
        "careers.example.com"
    )

    assert settings["cert_reqs"] == (
        ssl.CERT_REQUIRED
    )

    assert settings["ssl_context"].verify_mode == (
        ssl.CERT_REQUIRED
    )


def test_http_host_header(transport):

    _, _, pool, _ = transport

    with pinned_get(URL):
        pass

    headers = pool.urlopen.call_args.kwargs["headers"]

    assert headers["Host"] == (
        "careers.example.com"
    )


def test_request_target(transport):

    _, _, pool, _ = transport

    with pinned_get(URL):
        pass

    settings = pool.urlopen.call_args.kwargs

    assert settings["method"] == "GET"

    assert settings["url"] == "/jobs?country=IN"


def test_redirects_and_retries_disabled(transport):

    _, factory, pool, _ = transport

    with pinned_get(URL):
        pass

    settings = pool.urlopen.call_args.kwargs

    assert settings["redirect"] is False
    assert settings["retries"] is False
    assert settings["preload_content"] is False
    assert settings["assert_same_host"] is True

    assert factory.call_args.kwargs["retries"] is False


def test_timeout_preserved(transport):

    _, factory, pool, _ = transport

    with pinned_get(URL, timeout=15):
        pass

    assert factory.call_args.kwargs["timeout"] == 15

    assert pool.urlopen.call_args.kwargs["timeout"] == 15


@pytest.mark.parametrize(
    "url",
    [
        "http://careers.example.com/jobs",
        "https://user@careers.example.com/jobs",
        "https://user:pass@careers.example.com/jobs",
        "https://careers.example.com:8080/jobs",
        "https://careers.example.com:invalid/jobs",
        "https:///jobs",
        "https://careers.example.com/jobs#fragment",
        "invalid-url",
    ],
)
def test_invalid_url_blocked(transport, url):

    resolver, factory, _, _ = transport

    with pytest.raises(SecureTransportError):
        with pinned_get(url):
            pass

    resolver.assert_not_called()
    factory.assert_not_called()


@pytest.mark.parametrize(
    "timeout",
    [0, -1, 61, True, None, "20"],
)
def test_invalid_timeout(transport, timeout):

    resolver, factory, _, _ = transport

    with pytest.raises(SecureTransportError):
        with pinned_get(URL, timeout=timeout):
            pass

    resolver.assert_not_called()
    factory.assert_not_called()


def test_unsafe_dns_blocked(transport):

    resolver, factory, _, _ = transport

    resolver.side_effect = DNSValidationError(
        "Unsafe destination"
    )

    with pytest.raises(SecureTransportError):
        with pinned_get(URL):
            pass

    factory.assert_not_called()


def test_resource_cleanup(transport):

    _, _, pool, response = transport

    with pinned_get(URL):
        pass

    response.close.assert_called_once()
    pool.close.assert_called_once()


def test_http_failure_cleanup(transport):

    _, _, pool, _ = transport

    pool.urlopen.side_effect = HTTPError(
        "Connection failed"
    )

    with pytest.raises(SecureTransportError):
        with pinned_get(URL):
            pass

    pool.close.assert_called_once()


def test_consumer_failure_cleanup(transport):

    _, _, pool, response = transport

    with pytest.raises(ValueError):
        with pinned_get(URL):
            raise ValueError("Consumer failed")

    response.close.assert_called_once()
    pool.close.assert_called_once()


def test_socket_destination_pinning(monkeypatch):

    import socket

    from urllib3.connection import HTTPSConnection
    from scrapers.secure_dns import resolve_public_addresses

    hostname = "careers.example.com"
    public_ip = "8.8.8.8"

    dns_calls = []

    def controlled_dns(host, port, *args, **kwargs):

        dns_calls.append(host)

        assert host in (hostname, public_ip)

        assert dns_calls.count(hostname) <= 1

        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                (public_ip, port),
            )
        ]

    fake_socket = Mock()

    monkeypatch.setattr(
        socket, "getaddrinfo", controlled_dns
    )

    monkeypatch.setattr(
        socket, "socket",
        Mock(return_value=fake_socket),
    )

    addresses = resolve_public_addresses(hostname)

    connection = HTTPSConnection(
        host=addresses[0],
        port=443,
        server_hostname=hostname,
        assert_hostname=hostname,
        timeout=20,
    )

    try:
        assert connection._new_conn() is fake_socket

        fake_socket.connect.assert_called_once_with(
            (public_ip, 443)
        )

        assert dns_calls.count(hostname) == 1

        assert connection.server_hostname == hostname

        assert connection.assert_hostname == hostname

    finally:
        fake_socket.close()
        connection.close()


def test_tls_failure_is_not_ignored(transport):

    from urllib3.exceptions import SSLError

    _, _, pool, _ = transport

    pool.urlopen.side_effect = SSLError(
        "Certificate verification failed"
    )

    with pytest.raises(SecureTransportError):
        with pinned_get(URL):
            pytest.fail("TLS failure was ignored")

    pool.urlopen.assert_called_once()

    pool.close.assert_called_once()

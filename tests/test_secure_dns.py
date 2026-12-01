import pytest

from scrapers.secure_dns import (
    DNSValidationError,
    validate_public_ip,
    resolve_public_addresses,
)


@pytest.mark.parametrize(
    "address",
    [
        "8.8.8.8",
        "1.1.1.1",
        "2606:4700:4700::1111",
    ],
)
def test_public_ip(address):
    assert validate_public_ip(address) == address


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "0.0.0.0",
        "100.64.0.1",
        "224.0.0.1",
        "240.0.0.1",
        "192.0.2.1",
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "ff02::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "fe80::1%en0",
        "invalid-ip",
        "",
        None,
    ],
)
def test_unsafe_ip_rejected(address):
    with pytest.raises(DNSValidationError):
        validate_public_ip(address)


def test_public_ipv4_mapped_address():
    assert validate_public_ip(
        "::ffff:8.8.8.8"
    ) == "8.8.8.8"


def mock_records(monkeypatch, addresses):

    monkeypatch.setattr(
        "scrapers.secure_dns.socket.getaddrinfo",
        lambda *args, **kwargs: [
            (None, None, None, None, (ip, 443))
            for ip in addresses
        ],
    )


def test_resolve_public_addresses(monkeypatch):

    mock_records(
        monkeypatch,
        ["8.8.8.8", "1.1.1.1"],
    )

    assert resolve_public_addresses(
        "careers.example.com"
    ) == ("8.8.8.8", "1.1.1.1")


def test_duplicate_addresses(monkeypatch):

    mock_records(
        monkeypatch,
        ["8.8.8.8", "8.8.8.8"],
    )

    assert resolve_public_addresses(
        "careers.example.com"
    ) == ("8.8.8.8",)


def test_mixed_public_private_dns(monkeypatch):

    mock_records(
        monkeypatch,
        ["8.8.8.8", "127.0.0.1"],
    )

    with pytest.raises(DNSValidationError):
        resolve_public_addresses(
            "careers.example.com"
        )


def test_empty_dns_response(monkeypatch):

    mock_records(monkeypatch, [])

    with pytest.raises(DNSValidationError):
        resolve_public_addresses(
            "careers.example.com"
        )


def test_dns_resolution_failure(monkeypatch):

    def fail(*args, **kwargs):
        raise OSError("DNS unavailable")

    monkeypatch.setattr(
        "scrapers.secure_dns.socket.getaddrinfo",
        fail,
    )

    with pytest.raises(DNSValidationError):
        resolve_public_addresses(
            "careers.example.com"
        )


@pytest.mark.parametrize(
    "hostname",
    ["", None, " example.com"],
)
def test_invalid_hostname(hostname):

    with pytest.raises(DNSValidationError):
        resolve_public_addresses(hostname)

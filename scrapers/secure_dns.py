"""Secure DNS resolution for governed HTTP retrieval."""

import ipaddress
import socket


class DNSValidationError(ValueError):
    """Raised when a DNS destination is unsafe."""


def validate_public_ip(address):
    """Return a validated public IP address."""

    if not isinstance(address, str):
        raise DNSValidationError(
            "Invalid IP address type"
        )

    if "%" in address:
        raise DNSValidationError(
            "Scoped IP addresses are not permitted"
        )

    try:
        ip = ipaddress.ip_address(address)

    except ValueError as exc:
        raise DNSValidationError(
            "Invalid IP address"
        ) from exc

    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped

    if (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        raise DNSValidationError(
            "Non-public network destination rejected"
        )

    return str(ip)


def resolve_public_addresses(hostname):
    """Resolve and validate every returned address."""

    if (
        not isinstance(hostname, str)
        or not hostname
        or hostname != hostname.strip()
    ):
        raise DNSValidationError(
            "Invalid hostname"
        )

    try:
        records = socket.getaddrinfo(
            hostname,
            443,
            type=socket.SOCK_STREAM,
        )

    except OSError as exc:
        raise DNSValidationError(
            "DNS resolution failed"
        ) from exc

    if not records:
        raise DNSValidationError(
            "No DNS addresses found"
        )

    addresses = []

    for record in records:

        address = validate_public_ip(
            record[4][0]
        )

        if address not in addresses:
            addresses.append(address)

    return tuple(addresses)

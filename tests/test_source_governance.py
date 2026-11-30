from dataclasses import replace

import pytest

from scrapers.source_governance import (
    SourcePolicy,
    SourceAccessError,
    validate_source_policy,
    validate_target_url,
)


@pytest.fixture
def policy():

    return SourcePolicy(
        source_id="example_bank",
        allowed_domains=("careers.example.com",),
        access_method="json_ld",
        approved=True,
        evidence_url="https://example.com/access-policy",
    )


def test_valid_source(policy):
    validate_source_policy(policy)


def test_approved_url(policy):

    url = "https://careers.example.com/jobs/123"

    assert validate_target_url(url, policy) == url


@pytest.mark.parametrize(
    "changes",
    [
        {"approved": False},
        {"source_id": ""},
        {"allowed_domains": ()},
        {"access_method": "unsupported"},
        {"requests_per_minute": 0},
        {"requests_per_minute": 61},
        {"max_pages": 0},
        {"max_pages": 101},
        {"timeout_seconds": 0},
        {"timeout_seconds": 61},
        {"respect_robots_txt": False},
        {"evidence_url": ""},
        {"evidence_url": "http://example.com/policy"},
    ],
)
def test_invalid_source_policy(policy, changes):

    with pytest.raises(SourceAccessError):
        validate_source_policy(
            replace(policy, **changes)
        )


@pytest.mark.parametrize(
    "url",
    [
        "http://careers.example.com/jobs",
        "https://unknown.example.com/jobs",
        "https://careers.example.com.evil.test/jobs",
        "https://user:password@careers.example.com/jobs",
        "https://careers.example.com:8080/jobs",
        "https://careers.example.com:invalid/jobs",
        "file:///etc/passwd",
        "https://localhost/jobs",
        "https://127.0.0.1/jobs",
    ],
)
def test_reject_unsafe_target(policy, url):

    with pytest.raises(SourceAccessError):
        validate_target_url(url, policy)

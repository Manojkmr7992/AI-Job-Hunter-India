"""SmartRecruiters application integration acceptance tests."""

from unittest.mock import MagicMock

import pytest
import requests

import live_job_connectors as connectors

from live_job_connectors import (
    build_api_url,
    fetch_board,
    load_live_sources,
    LiveSourceError,
)

from live_job_discovery import (
    normalize_posting,
    discover_live_jobs,
)

from scrapers.smartrecruiters import SmartRecruitersError


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    """Prevent accidental external requests."""

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected external network request")

    monkeypatch.setattr(
        requests.sessions.Session,
        "request",
        forbidden,
    )

    monkeypatch.setattr(
        connectors,
        "urlopen",
        forbidden,
    )


@pytest.fixture
def board():
    return {
        "board_id": "smartrecruiters_freshworks",
        "company": "Freshworks",
        "provider": "smartrecruiters",
        "board_token": "Freshworks",
        "api_url": build_api_url(
            "smartrecruiters", "Freshworks"
        ),
        "enabled": True,
        "access_approved": True,
    }


@pytest.fixture
def settings():
    return {
        "verify_ssl": True,
        "request_timeout_seconds": 20,
        "max_retries": 2,
        "retry_backoff_seconds": 2,
        "auto_import": False,
    }


@pytest.fixture
def raw_job():
    return {
        "id": "123456789",
        "name": "Senior Product Manager",
        "postingUrl": (
            "https://example.com/jobs/123456789"
        ),
        "location": {
            "city": "Benagaluru",
            "region": "Karnataka",
            "country": "in",
        },
        "workplaceType": "hybrid",
        "descriptionHtml": (
            "<p>Lead enterprise SaaS products.</p>"
            "<p>Product strategy and roadmaps.</p>"
            "<script>hidden content</script>"
        ),
    }


@pytest.fixture
def response(raw_job):
    return {
        "jobs": [raw_job],
        "listing_count": 30,
        "reported_total": 30,
        "pages": 1,
        "matched_roles": 1,
        "details_retrieved": 1,
        "details_not_attempted": 0,
        "detail_errors": [],
        "duplicates": 0,
        "invalid_records": 0,
        "non_india_records": 0,
        "status": "completed",
        "inventory_status": "completed",
    }


@pytest.fixture
def mock_client(monkeypatch, response):
    factory = MagicMock()
    client = factory.return_value.__enter__.return_value
    client.discover.return_value = response

    monkeypatch.setattr(
        connectors,
        "SmartRecruitersClient",
        factory,
    )

    return factory, client


def test_endpoint_construction():
    assert build_api_url(
        "smartrecruiters", "Freshworks"
    ) == (
        "https://api.smartrecruiters.com"
        "/v1/companies/Freshworks/postings"
    )


def test_registered_boards_remain_disabled():
    config = load_live_sources()

    boards = [
        board for board in config["boards"]
        if board["provider"] == "smartrecruiters"
    ]

    assert len(boards) >= 2

    assert {"Bosch", "Freshworks"} <= {
        board["company"] for board in boards
    }

    assert all(
        not board["enabled"]
        for board in boards
        if not board.get("access_approved")
    )


def test_unapproved_source_blocked(
    board, settings, mock_client
):
    board["access_approved"] = False

    with pytest.raises(LiveSourceError):
        fetch_board(board, settings)

    mock_client[0].assert_not_called()


def test_disabled_source_blocked(
    board, settings, mock_client
):
    board["enabled"] = False

    with pytest.raises(LiveSourceError):
        fetch_board(board, settings)

    mock_client[0].assert_not_called()


def test_invalid_endpoint_blocked(
    board, settings, mock_client
):
    board["api_url"] = "https://example.com/jobs"

    with pytest.raises(ValueError):
        fetch_board(board, settings)

    mock_client[0].assert_not_called()


def test_ssl_verification_required(
    board, settings, mock_client
):
    settings["verify_ssl"] = False

    with pytest.raises(ValueError):
        fetch_board(board, settings)

    mock_client[0].assert_not_called()


def test_provider_routing(
    board, settings, mock_client
):
    factory, client = mock_client

    result = fetch_board(board, settings)

    factory.assert_called_once()
    client.discover.assert_called_once_with(
        "Freshworks"
    )

    assert result["provider"] == "smartrecruiters"
    assert result["company"] == "Freshworks"
    assert result["job_count"] == 1
    assert result["listing_count"] == 30
    assert result["status"] == "completed"


def test_provider_error_translation(
    board, settings, mock_client
):
    mock_client[1].discover.side_effect = (
        SmartRecruitersError("Simulated API failure")
    )

    with pytest.raises(
        LiveSourceError,
        match="Simulated API failure",
    ):
        fetch_board(board, settings)


def test_canonical_normalization(board, raw_job):
    job = normalize_posting(
        "smartrecruiters", raw_job, board
    )

    assert job["title"] == "Senior Product Manager"
    assert job["company"] == "Freshworks"
    assert job["country"] == "India"
    assert job["location"] == "Bengaluru"
    assert job["work_mode"] == "Hybrid"

    assert job["source_provider"] == "smartrecruiters"
    assert job["source_board_id"] == board["board_id"]
    assert job["source_job_id"] == "123456789"
    assert job["url"] == raw_job["postingUrl"]

    assert "Product strategy" in job["description"]
    assert "hidden content" not in job["description"]


@pytest.mark.parametrize(
    "country_code",
    ["in", "IN", "ind", "India"],
)
def test_indian_country_codes(
    board, raw_job, country_code
):
    raw_job["location"]["country"] = country_code

    job = normalize_posting(
        "smartrecruiters", raw_job, board
    )

    assert job["country"] == "India"


def test_foreign_country_not_inferred_as_india(
    board, raw_job
):
    raw_job["location"]["country"] = "us"

    job = normalize_posting(
        "smartrecruiters", raw_job, board
    )

    assert job["country"] != "India"


def test_remote_work_mode(board, raw_job):
    raw_job.pop("workplaceType")
    raw_job["location"]["remote"] = True

    job = normalize_posting(
        "smartrecruiters", raw_job, board
    )

    assert job["work_mode"] == "Remote"


def test_unknown_work_mode(board, raw_job):
    raw_job.pop("workplaceType")

    job = normalize_posting(
        "smartrecruiters", raw_job, board
    )

    assert job["work_mode"] == ""


def test_complete_discovery(
    board, settings, mock_client
):
    report = discover_live_jobs(
        config={
            "boards": [board],
            "settings": settings,
        }
    )

    summary = report["summary"]

    assert summary["sources_attempted"] == 1
    assert summary["sources_successful"] == 1
    assert summary["sources_partial"] == 0
    assert summary["sources_failed"] == 0

    assert summary["listings_retrieved"] == 30
    assert summary["total_jobs"] == 1
    assert summary["india_jobs"] == 1

    assert report["sources"][0]["status"] == "success"


def test_partial_discovery(
    board, settings, mock_client, response
):
    response.update({
        "status": "partial",
        "matched_roles": 3,
        "details_retrieved": 1,
        "details_not_attempted": 1,
        "detail_errors": [
            {
                "id": "999",
                "error": "Simulated timeout",
            }
        ],
    })

    report = discover_live_jobs(
        config={
            "boards": [board],
            "settings": settings,
        }
    )

    summary = report["summary"]
    source = report["sources"][0]

    assert summary["sources_partial"] == 1
    assert summary["sources_successful"] == 0
    assert summary["sources_failed"] == 0
    assert summary["listings_retrieved"] == 30
    assert summary["india_jobs"] == 1

    assert source["status"] == "partial"
    assert source["matched_roles"] == 3
    assert source["details_retrieved"] == 1
    assert source["details_not_attempted"] == 1
    assert len(source["detail_errors"]) == 1


def test_failed_discovery(
    board, settings, mock_client
):
    mock_client[1].discover.side_effect = (
        SmartRecruitersError("Simulated API failure")
    )

    report = discover_live_jobs(
        config={
            "boards": [board],
            "settings": settings,
        }
    )

    assert report["summary"]["sources_failed"] == 1
    assert report["summary"]["total_jobs"] == 0
    assert report["sources"][0]["status"] == "failed"


def test_disabled_board_skipped(
    board, settings, mock_client
):
    board["enabled"] = False

    report = discover_live_jobs(
        config={
            "boards": [board],
            "settings": settings,
        }
    )

    assert report["summary"]["sources_attempted"] == 0
    mock_client[0].assert_not_called()

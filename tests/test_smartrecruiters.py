"""Offline SmartRecruiters connector regression tests."""

import json

from unittest.mock import MagicMock

import pytest

from scrapers.smartrecruiters import (
    SmartRecruitersClient,
    SmartRecruitersError,
    build_smartrecruiters_url,
    validate_posting_url,
)


def posting(
    posting_id="1",
    title="Senior Product Manager",
    country="in",
):

    return {
        "id": posting_id,
        "name": title,
        "location": {
            "city": "Bengaluru",
            "country": country,
        },
    }


def page(jobs, total):

    return {
        "content": jobs,
        "totalFound": total,
    }


def detail():

    return {
        "postingUrl": (
            "https://jobs.smartrecruiters.com/demo/1"
        ),
        "jobAd": {
            "sections": {
                "jobDescription": {
                    "text": "<p>Banking products</p>",
                },
                "qualifications": {
                    "text": "<p>10 years experience</p>",
                },
            },
        },
    }


@pytest.fixture
def client(monkeypatch):

    monkeypatch.setattr(
        "scrapers.smartrecruiters.time.sleep",
        lambda seconds: None,
    )

    return SmartRecruitersClient(
        session=MagicMock()
    )


def test_api_url():

    assert build_smartrecruiters_url("BoschGroup") == (
        "https://api.smartrecruiters.com/v1/"
        "companies/BoschGroup/postings"
    )


@pytest.mark.parametrize(
    "token",
    ["../demo", "demo/path", "demo?x=1", "", None],
)
def test_invalid_token(token):

    with pytest.raises(SmartRecruitersError):
        build_smartrecruiters_url(token)


def test_pagination(client):

    client._get_json = MagicMock(side_effect=[
        page([posting("1")], 2),
        page([posting("2")], 2),
    ])

    result = client.list_india_postings("demo")

    assert len(result["jobs"]) == 2
    assert result["pages"] == 2
    assert result["status"] == "completed"

    second_call = client._get_json.call_args_list[1]

    assert second_call.args[1]["offset"] == 1


def test_empty_board(client):

    client._get_json = MagicMock(
        return_value=page([], 0)
    )

    result = client.list_india_postings("demo")

    assert result["jobs"] == []
    assert result["status"] == "completed"


def test_duplicate_ids(client):

    client._get_json = MagicMock(
        return_value=page(
            [posting("1"), posting("1")],
            2,
        )
    )

    result = client.list_india_postings("demo")

    assert len(result["jobs"]) == 1
    assert result["duplicates"] == 1


def test_country_filter(client):

    client._get_json = MagicMock(
        return_value=page([
            posting("1", country="in"),
            posting("2", country="us"),
        ], 2)
    )

    result = client.list_india_postings("demo")

    assert len(result["jobs"]) == 1
    assert result["non_india_records"] == 1


def test_invalid_record(client):

    client._get_json = MagicMock(
        return_value=page(
            [posting("1"), {"id": "2"}],
            2,
        )
    )

    result = client.list_india_postings("demo")

    assert result["invalid_records"] == 1


def test_page_limit(client):

    client.max_pages = 1

    client._get_json = MagicMock(
        return_value=page([posting("1")], 2)
    )

    result = client.list_india_postings("demo")

    assert result["status"] == "page_limit"


def test_repeated_page(client):

    client._get_json = MagicMock(
        return_value=page([posting("1")], 5)
    )

    result = client.list_india_postings("demo")

    assert result["status"] == (
        "repeated_or_invalid_page"
    )


def test_unexpected_empty_page(client):

    client._get_json = MagicMock(
        return_value=page([], 5)
    )

    result = client.list_india_postings("demo")

    assert result["status"] == (
        "incomplete_empty_page"
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"content": "invalid", "totalFound": 1},
        {"content": [], "totalFound": -1},
        {"content": [], "totalFound": "1"},
        {"content": []},
    ],
)
def test_invalid_payload(client, payload):

    client._get_json = MagicMock(
        return_value=payload
    )

    with pytest.raises(SmartRecruitersError):
        client.list_india_postings("demo")


def test_role_screening(client):

    client._get_json = MagicMock(side_effect=[
        page([
            posting("1"),
            posting("2", "Production Engineer"),
        ], 2),
        detail(),
    ])

    result = client.discover("demo")

    assert result["listing_count"] == 2
    assert result["matched_roles"] == 1
    assert result["details_retrieved"] == 1

    assert "Banking products" in (
        result["jobs"][0]["descriptionHtml"]
    )

    assert client._get_json.call_count == 2


def test_detail_failure(client):

    client._get_json = MagicMock(side_effect=[
        page([posting("1")], 1),
        SmartRecruitersError("HTTP 404"),
    ])

    result = client.discover("demo")

    assert result["status"] == "partial"
    assert result["details_retrieved"] == 0
    assert len(result["detail_errors"]) == 1


def test_detail_limit(client):

    client.max_details = 1

    client._get_json = MagicMock(side_effect=[
        page([posting("1"), posting("2")], 2),
        detail(),
    ])

    result = client.discover("demo")

    assert result["matched_roles"] == 2
    assert result["details_retrieved"] == 1
    assert result["details_not_attempted"] == 1
    assert result["status"] == "partial"


def test_rate_limit_stops_details(client):

    client._get_json = MagicMock(side_effect=[
        page([posting("1"), posting("2")], 2),
        SmartRecruitersError("HTTP 429"),
    ])

    result = client.discover("demo")

    assert result["details_not_attempted"] == 1
    assert client._get_json.call_count == 2


def test_detail_id_mismatch(client):

    payload = detail()
    payload["id"] = "different"

    client._get_json = MagicMock(side_effect=[
        page([posting("1")], 1),
        payload,
    ])

    result = client.discover("demo")

    assert result["status"] == "partial"
    assert result["details_retrieved"] == 0


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "javascript:alert(1)",
        "https://user:password@example.com",
        "https://example.com:8080",
        "",
    ],
)
def test_invalid_posting_url(url):

    assert validate_posting_url(url) == ""


def mock_response(client, status=200, payload=None):

    response = MagicMock()

    response.status_code = status

    response.headers = {
        "Content-Type": "application/json"
    }

    response.iter_content.return_value = [
        json.dumps(
            payload if payload is not None else {}
        ).encode()
    ]

    client.session.get.return_value.__enter__.return_value = (
        response
    )

    return response


def test_http_settings(client):

    mock_response(client)

    client._get_json(
        build_smartrecruiters_url("demo")
    )

    kwargs = client.session.get.call_args.kwargs

    assert kwargs["allow_redirects"] is False
    assert kwargs["verify"]
    assert kwargs["timeout"] == 20
    assert kwargs["stream"] is True
    assert client.session.trust_env is False


@pytest.mark.parametrize(
    "status",
    [301, 403, 404, 429, 500, 503],
)
def test_http_errors(client, status):

    mock_response(client, status=status)

    with pytest.raises(SmartRecruitersError):
        client._get_json(
            build_smartrecruiters_url("demo")
        )


def test_content_type(client):

    response = mock_response(client)

    response.headers = {
        "Content-Type": "text/html"
    }

    with pytest.raises(SmartRecruitersError):
        client._get_json(
            build_smartrecruiters_url("demo")
        )


def test_response_size(client):

    response = mock_response(client)

    response.iter_content.return_value = [
        b"x" * (5 * 1024 * 1024 + 1)
    ]

    with pytest.raises(SmartRecruitersError):
        client._get_json(
            build_smartrecruiters_url("demo")
        )


def test_context_manager(client):

    with client:
        pass

    client.session.close.assert_called_once()

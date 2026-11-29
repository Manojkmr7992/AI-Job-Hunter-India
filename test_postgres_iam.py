from unittest.mock import Mock, patch

import pytest
import postgres_store


@pytest.fixture(autouse=True)
def clear_engine_cache():
    postgres_store.engine.cache_clear()
    yield
    postgres_store.engine.cache_clear()


def test_iam_authentication(monkeypatch):
    config = {
        "POSTGRES_AUTH_MODE": "iam",
        "AWS_REGION": "ap-southeast-2",
        "AURORA_HOST": "example.cluster.rds.amazonaws.com",
        "AURORA_PORT": "5432",
        "AURORA_USER": "test_user",
        "AURORA_DATABASE": "job_hunter",
        "AURORA_SSL_CERT": "/tmp/test-ca.pem",
    }

    for key, value in config.items():
        monkeypatch.setenv(key, value)

    with patch("boto3.Session") as session, \
         patch("psycopg.connect") as connect, \
         patch("postgres_store.create_engine") as create:

        rds = session.return_value.client.return_value
        rds.generate_db_auth_token.side_effect = [
            "temporary-token-1",
            "temporary-token-2",
        ]

        connect.return_value = Mock()

        postgres_store.engine()

        creator = create.call_args.kwargs["creator"]

        creator()
        creator()

        assert rds.generate_db_auth_token.call_count == 2
        assert connect.call_count == 2

        assert connect.call_args_list[0].kwargs["password"] == \
            "temporary-token-1"

        assert connect.call_args_list[1].kwargs["password"] == \
            "temporary-token-2"

        assert connect.call_args.kwargs["sslmode"] == \
            "verify-full"

        assert connect.call_args.kwargs["dbname"] == \
            "job_hunter"

        assert create.call_args.kwargs["poolclass"].__name__ == \
            "NullPool"


def test_password_authentication(monkeypatch):
    monkeypatch.setenv("POSTGRES_AUTH_MODE", "password")

    url = "postgresql+psycopg://test:test@localhost/testdb"

    monkeypatch.setenv("DATABASE_URL", url)

    with patch("postgres_store.create_engine") as create:
        postgres_store.engine()

        create.assert_called_once_with(
            url,
            pool_pre_ping=True
        )


def test_unsupported_authentication(monkeypatch):
    monkeypatch.setenv("POSTGRES_AUTH_MODE", "invalid")

    with pytest.raises(RuntimeError):
        postgres_store.engine()

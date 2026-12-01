import sqlite3

from unittest.mock import MagicMock, patch

from core import (
    init_db,
    add_job,
    list_jobs,
    update_status,
    load_rules,
)

from controlled_import import import_approved

from postgres_store import pg_init_db, pg_add_job

from job_persistence_fields import METADATA_FIELDS


def job(**changes):

    record = {
        "url": "https://example.com/jobs/101",
        "title": "Senior Technical Product Owner",
        "company": "Barclays",
        "location": "Hyderabad",
        "country": "India",
        "work_mode": "Hybrid",
        "description": "AML, banking, AWS and data products",
        "source_provider": "greenhouse",
        "source_board_id": "example_board",
        "source_job_id": "101",
        "original_location": "Hyderabad, India",
        "employment_type": "FULL_TIME",
        "posted_at": "2026-12-01",
        "valid_through": "2027-01-01",
    }

    record.update(changes)

    return record


def test_sqlite_metadata_roundtrip(tmp_path):

    path = tmp_path / "jobs.db"

    init_db(path)

    add_job(job(), path)

    stored = list_jobs(path)[0]

    for field in METADATA_FIELDS:

        assert stored[field] == job()[field]


def test_sqlite_existing_schema_migration(tmp_path):

    path = tmp_path / "legacy.db"

    with sqlite3.connect(path) as db:

        db.execute("""CREATE TABLE jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            company TEXT NOT NULL,
            location TEXT NOT NULL,
            country TEXT NOT NULL,
            work_mode TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'discovered'
        )""")

        db.execute("""INSERT INTO jobs(
            url,title,company,location,
            country,work_mode,status
        ) VALUES(?,?,?,?,?,?,?)""", (
            job()["url"],
            job()["title"],
            job()["company"],
            "Hyderabad",
            "India",
            "Hybrid",
            "applied",
        ))

    init_db(path)

    stored = list_jobs(path)[0]

    assert stored["id"] == 1
    assert stored["status"] == "applied"
    assert stored["description"] == ""

    init_db(path)

    assert len(list_jobs(path)) == 1


def test_sqlite_upsert_preserves_status(tmp_path):

    path = tmp_path / "jobs.db"

    init_db(path)

    add_job(job(), path)

    record = list_jobs(path)[0]

    update_status(record["id"], "interview", path)

    add_job(
        job(description="Updated description"),
        path,
    )

    records = list_jobs(path)

    assert len(records) == 1
    assert records[0]["id"] == record["id"]
    assert records[0]["status"] == "interview"
    assert records[0]["description"] == (
        "Updated description"
    )


def test_sqlite_blank_metadata_does_not_erase(tmp_path):

    path = tmp_path / "jobs.db"

    init_db(path)

    add_job(job(), path)

    add_job(job(description=""), path)

    assert list_jobs(path)[0]["description"] == (
        job()["description"]
    )


def test_sqlite_insert_only_does_not_overwrite(tmp_path):

    path = tmp_path / "jobs.db"

    init_db(path)

    assert add_job(job(), path, insert_only=True)

    assert not add_job(
        job(description="Do not overwrite"),
        path,
        insert_only=True,
    )

    assert len(list_jobs(path)) == 1

    assert list_jobs(path)[0]["description"] == (
        job()["description"]
    )


def test_controlled_import_preserves_metadata():

    saved = []

    report = import_approved(
        [job()],
        [1],
        load_rules(),
        existing=[],
        save=lambda record: saved.append(record),
    )

    assert report["imported"] == 1

    for field in METADATA_FIELDS:

        assert saved[0][field] == job()[field]


def test_controlled_import_concurrent_duplicate():

    report = import_approved(
        [job()],
        [1],
        load_rules(),
        existing=[],
        save=lambda record: False,
    )

    assert report["imported"] == 0
    assert report["duplicate_url"] == 1


def test_controlled_import_sanitizes_database_error():

    def failing_save(record):

        raise RuntimeError("secret-connection-string")

    report = import_approved(
        [job()],
        [1],
        load_rules(),
        existing=[],
        save=failing_save,
    )

    assert report["imported"] == 0
    assert len(report["errors"]) == 1
    assert "secret-connection-string" not in (
        report["errors"][0]
    )


def test_postgres_additive_migration():

    with patch("postgres_store.engine") as engine:

        conn = engine.return_value.begin.return_value
        conn = conn.__enter__.return_value

        pg_init_db()

        statements = [
            str(call.args[0])
            for call in conn.execute.call_args_list
        ]

        assert len(statements) == 9

        for field in METADATA_FIELDS:

            assert any(
                f"ADD COLUMN IF NOT EXISTS {field}" in sql
                for sql in statements
            )


def test_postgres_metadata_parameters():

    with patch("postgres_store.engine") as engine:

        conn = engine.return_value.begin.return_value
        conn = conn.__enter__.return_value

        conn.execute.return_value.rowcount = 1

        assert pg_add_job(job())

        statement, params = conn.execute.call_args.args

        for field in METADATA_FIELDS:

            assert params[field] == job()[field]

        assert "status=" not in str(statement)


def test_postgres_insert_only_conflict():

    with patch("postgres_store.engine") as engine:

        conn = engine.return_value.begin.return_value
        conn = conn.__enter__.return_value

        conn.execute.return_value.rowcount = 0

        assert not pg_add_job(job(), insert_only=True)

        statement = conn.execute.call_args.args[0]

        assert "ON CONFLICT(url) DO NOTHING" in (
            str(statement)
        )

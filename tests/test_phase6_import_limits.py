"""Regression tests for Phase 6 controlled import limits."""

from unittest.mock import Mock, patch

import pytest

from controlled_import import (
    import_approved,
    MAX_APPROVED_ROWS,
)

from core import load_rules


def make_jobs(count):

    return [
        {
            "title": "Senior Technical Product Owner",
            "company": "Barclays",
            "url": f"https://example.com/qa/jobs/{i}",
            "country": "India",
            "location": "Hyderabad",
            "work_mode": "Hybrid",
            "description": "AML banking AWS SQL product roadmap",
            "source_provider": "csv",
        }
        for i in range(1, count + 1)
    ]


def test_large_inventory_small_approved_selection():

    jobs = make_jobs(10000)
    save = Mock(return_value=True)

    report = import_approved(
        jobs,
        [10000],
        load_rules(),
        existing=[],
        save=save,
    )

    assert report["imported"] == 1
    assert report["skipped_unselected"] == 9999
    assert report["imported_rows"] == [10000]
    assert report["errors"] == []

    save.assert_called_once()

    saved_job = save.call_args.args[0]

    assert saved_job["url"] == (
        "https://example.com/qa/jobs/10000"
    )


def test_approved_selection_above_limit():

    jobs = make_jobs(MAX_APPROVED_ROWS + 1)
    save = Mock()

    with pytest.raises(
        ValueError,
        match="Maximum 1000 approved rows",
    ):

        import_approved(
            jobs,
            list(range(1, MAX_APPROVED_ROWS + 2)),
            load_rules(),
            existing=[],
            save=save,
        )

    save.assert_not_called()


def test_exact_approved_selection_limit():

    jobs = make_jobs(MAX_APPROVED_ROWS)
    save = Mock()

    # Isolate batch-limit validation from ranking.
    # Excluded records must never be persisted.

    with patch(
        "controlled_import.preview_jobs",
        return_value=[{"decision": "Excluded"}],
    ) as preview:

        report = import_approved(
            jobs,
            list(range(1, MAX_APPROVED_ROWS + 1)),
            load_rules(),
            existing=[],
            save=save,
        )

    assert preview.call_count == MAX_APPROVED_ROWS
    assert report["excluded"] == MAX_APPROVED_ROWS
    assert report["imported"] == 0
    assert report["errors"] == []

    save.assert_not_called()


def test_large_inventory_without_approval():

    jobs = make_jobs(10000)
    save = Mock()

    report = import_approved(
        jobs,
        [],
        load_rules(),
        existing=[],
        save=save,
    )

    assert report["imported"] == 0
    assert report["skipped_unselected"] == 10000
    assert report["imported_rows"] == []
    assert report["errors"] == []

    save.assert_not_called()


def test_approved_row_outside_inventory():

    jobs = make_jobs(10)
    save = Mock()

    with pytest.raises(
        ValueError,
        match="Approved row number out of range",
    ):

        import_approved(
            jobs,
            [11],
            load_rules(),
            existing=[],
            save=save,
        )

    save.assert_not_called()


def test_duplicate_approved_rows():

    jobs = make_jobs(10)
    save = Mock()

    with pytest.raises(
        ValueError,
        match="Duplicate row selections",
    ):

        import_approved(
            jobs,
            [1, 1],
            load_rules(),
            existing=[],
            save=save,
        )

    save.assert_not_called()

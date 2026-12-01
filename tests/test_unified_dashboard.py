from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "pages" / "5_Live_Job_Discovery.py"

assert PAGE.is_file(), f"Dashboard not found: {PAGE}"


def test_dashboard_initial_render():

    with patch("core.list_jobs", return_value=[]):

        app = AppTest.from_file(
            str(PAGE),
            default_timeout=15,
        ).run()

    assert not app.exception

    assert any(
        "Unified Discovery" in title.value
        for title in app.title
    )


def test_dashboard_discovery_controls():

    app = AppTest.from_file(
        str(PAGE),
        default_timeout=15,
    ).run()

    assert not app.exception

    assert any(
        button.label == "Discover and Rank Jobs"
        for button in app.button
    )

    assert any(
        checkbox.label
        == "Discover jobs from enabled ATS boards"
        for checkbox in app.checkbox
    )


def test_dashboard_disabled_without_sources():

    app = AppTest.from_file(
        str(PAGE),
        default_timeout=15,
    ).run()

    app.checkbox(
        key="unified_include_ats"
    ).set_value(False).run()

    assert not app.exception

    button = next(
        button for button in app.button
        if button.label == "Discover and Rank Jobs"
    )

    assert button.disabled


def test_dashboard_does_not_discover_on_initial_load():

    with patch(
        "unified_job_discovery.discover_and_rank_unified"
    ) as discover:

        app = AppTest.from_file(
            str(PAGE),
            default_timeout=15,
        ).run()

        assert not app.exception

        discover.assert_not_called()


def test_dashboard_mocked_discovery():

    from unified_job_discovery import (
        discover_and_rank_unified,
    )

    from core import load_rules

    csv_data = (
        b"title,company,url,country,location,"
        b"work_mode,description\n"
        b"Senior Technical Product Owner,Barclays,"
        b"https://example.com/jobs/101,"
        b"India,Hyderabad,Hybrid,"
        b"Banking AML AWS data products and "
        b"8 years experience\n"
    )

    report = discover_and_rank_unified(
        include_ats=False,
        csv_data=csv_data,
        existing=[],
        rules=load_rules(),
    )

    with patch(
        "unified_job_discovery.discover_and_rank_unified",
        return_value=report,
    ) as discover:

        app = AppTest.from_file(
            str(PAGE),
            default_timeout=15,
        ).run()

        button = next(
            button for button in app.button
            if button.label == "Discover and Rank Jobs"
        )

        button.click().run(timeout=60)

        assert not app.exception

        discover.assert_called_once()

        metrics = {
            metric.label: metric.value
            for metric in app.metric
        }

        assert metrics["Total postings"] == "1"
        assert metrics["India matches"] == "1"
        assert metrics["Raw records"] == "1"
        assert metrics["Duplicates removed"] == "0"


def test_dashboard_discovery_error_is_sanitized():

    with patch(
        "unified_job_discovery.discover_and_rank_unified",
        side_effect=RuntimeError(
            "secret-database-connection-string"
        ),
    ):

        app = AppTest.from_file(
            str(PAGE),
            default_timeout=15,
        ).run()

        button = next(
            button for button in app.button
            if button.label == "Discover and Rank Jobs"
        )

        button.click().run()

        assert not app.exception
        assert app.error

        assert all(
            "secret-database-connection-string"
            not in error.value
            for error in app.error
        )

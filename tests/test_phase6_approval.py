"""Phase 6 approval and provider-state regression tests."""

from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from core import load_rules
from unified_job_discovery import discover_and_rank_unified


PAGE = (
    Path(__file__).resolve().parents[1]
    / "pages"
    / "5_Live_Job_Discovery.py"
)


def make_report():

    csv_data = (
        b"title,company,url,country,location,"
        b"work_mode,description\n"
        b"Senior Technical Product Owner,Barclays,"
        b"https://example.com/qa/101,"
        b"India,Hyderabad,Hybrid,"
        b"AML banking AWS SQL product roadmap\n"
        b"Senior Product Manager,HSBC,"
        b"https://example.com/qa/102,"
        b"India,Bangalore,Hybrid,"
        b"Credit cards payments APIs product strategy\n"
    )

    report = discover_and_rank_unified(
        include_ats=False,
        csv_data=csv_data,
        existing=[],
        rules=load_rules(),
    )

    assert report["summary"]["eligible"] == 2

    return report


def start_dashboard(report):

    app = AppTest.from_file(
        str(PAGE),
        default_timeout=30,
    ).run()

    with patch(
        "unified_job_discovery.discover_and_rank_unified",
        return_value=report,
    ):

        next(
            button for button in app.button
            if button.label == "Discover and Rank Jobs"
        ).click().run(timeout=60)

    assert not app.exception

    return app


def import_button(app):

    return next(
        button for button in app.button
        if button.label == "Import approved opportunities"
    )


def selection(app):

    return app.multiselect(key="live_selected_rows")


def approval(app):

    return app.checkbox(key="live_confirm_import")


def test_approval_disabled_without_selection():

    app = start_dashboard(make_report())

    assert approval(app).disabled
    assert import_button(app).disabled


def test_explicit_approval_required():

    app = start_dashboard(make_report())

    selection(app).set_value([1]).run()

    assert not app.exception
    assert not approval(app).disabled
    assert import_button(app).disabled

    approval(app).set_value(True).run()

    assert not app.exception
    assert not import_button(app).disabled


def test_selection_change_invalidates_approval():

    app = start_dashboard(make_report())

    selection(app).set_value([1]).run()
    approval(app).set_value(True).run()

    assert approval(app).value is True

    selection(app).set_value([1, 2]).run()

    assert not app.exception
    assert approval(app).value is False
    assert import_button(app).disabled


def test_provider_filter_invalidates_hidden_selection():

    report = make_report()

    for job in report["results"]:

        if job["row"] == 2:
            job["source_provider"] = "lever"

    for job in report["ranked_results"]:

        if job["row"] == 2:
            job["source_provider"] = "lever"

    app = start_dashboard(report)

    selection(app).set_value([1, 2]).run()
    approval(app).set_value(True).run()

    app.multiselect(
        key="unified_provider_filter"
    ).set_value(["csv"]).run()

    assert not app.exception
    assert selection(app).value == [1]
    assert approval(app).value is False
    assert import_button(app).disabled


def test_provider_options_reset_on_new_discovery():

    first = make_report()
    second = make_report()

    for collection in ("results", "ranked_results"):

        for job in first[collection]:
            job["source_provider"] = "lever"

    app = start_dashboard(first)

    assert app.multiselect(
        key="unified_provider_filter"
    ).value == ["lever"]

    with patch(
        "unified_job_discovery.discover_and_rank_unified",
        return_value=second,
    ):

        next(
            button for button in app.button
            if button.label == "Discover and Rank Jobs"
        ).click().run(timeout=60)

    assert not app.exception

    assert app.multiselect(
        key="unified_provider_filter"
    ).value == ["csv"]

    assert selection(app).value == []
    assert approval(app).value is False

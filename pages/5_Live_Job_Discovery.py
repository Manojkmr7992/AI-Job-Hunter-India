"""Live ATS discovery, ranking and controlled import."""

import streamlit as st

from core import load_rules, list_jobs
from controlled_import import (
    import_approved,
    MAX_APPROVED_ROWS,
)

from live_job_connectors import (
    load_live_sources,
    get_enabled_boards,
)

from live_job_ranking import (
    rank_live_discovery,
)

from smart_discovery import canonical_url
from unified_job_discovery import discover_and_rank_unified


st.set_page_config(
    page_title="Live Job Discovery | AI Job Hunter India",
    layout="wide",
)

st.title("AI Job Hunter — Unified Discovery")

st.caption(
    "Discover jobs from enabled ATS APIs and CSV uploads, "
    "rank opportunities and approve selected imports. "
    "No automatic applications or database imports."
)


# ----------------------------------------
# SOURCE CONFIGURATION
# ----------------------------------------

try:
    config = load_live_sources()
    boards = get_enabled_boards(config)

except (ValueError, OSError, KeyError) as exc:
    st.error(f"Source configuration error: {exc}")
    st.stop()


board_lookup = {
    board["board_id"]: board
    for board in boards
}

st.subheader("1. Configure discovery sources")

include_ats = st.checkbox(
    "Discover jobs from enabled ATS boards",
    value=True,
    key="unified_include_ats",
)

csv_file = st.file_uploader(
    "Upload authorized job opportunities CSV",
    type=["csv"],
    max_upload_size=5,
    key="unified_csv_file",
)

csv_data = (
    csv_file.getvalue()
    if csv_file is not None
    else None
)

with st.expander("CSV template and source coverage"):

    st.caption(
        "Required fields: title, company and HTTPS URL. "
        "Maximum upload: 5 MiB and 10,000 records."
    )

    st.download_button(
        "Download CSV template",
        data=(
            "title,company,url,country,location,"
            "work_mode,description\n"
        ),
        file_name="job_opportunities_template.csv",
        mime="text/csv",
    )

    st.caption(
        "Active ATS providers: Greenhouse, Lever and Ashby. "
        "SmartRecruiters and HTML retrieval remain disabled "
        "pending source access approval."
    )


selected_boards = st.multiselect(
    "Enabled employer boards",
    options=list(board_lookup),
    default=list(board_lookup),
    format_func=lambda board_id: (
        f"{board_lookup[board_id]['company']} "
        f"({board_lookup[board_id]['provider'].title()})"
    ),
    key="live_selected_boards",
    disabled=not include_ats,
)

st.caption(
    f"{len(selected_boards)} of "
    f"{len(boards)} enabled boards selected."
)


# ----------------------------------------
# LIVE DISCOVERY
# ----------------------------------------

if st.button(
    "Discover and Rank Jobs",
    type="primary",
    disabled=not (
        (include_ats and selected_boards)
        or csv_data is not None
    ),
):

    for key in (
        "live_report",
        "live_selected_rows",
        "live_confirm_import",
        "live_detail_row",
        "live_import_report",
        "unified_provider_filter",
    ):
        st.session_state.pop(key, None)

    try:
        with st.spinner(
            "Retrieving and ranking live job postings..."
        ):

            report = discover_and_rank_unified(
                config=config,
                board_ids=selected_boards,
                include_ats=bool(
                    include_ats and selected_boards
                ),
                csv_data=csv_data,
            )

            st.session_state["live_report"] = report

    except Exception as exc:
        st.error(
            f"Discovery failed ({type(exc).__name__}). "
            "Check CSV format, source configuration "
            "and database availability."
        )


report = st.session_state.get("live_report")

if report is None:
    st.info(
        "Select employer boards and click "
        "Discover and Rank Jobs to begin, or upload a CSV."
    )
    st.stop()


# ----------------------------------------
# DISCOVERY METRICS
# ----------------------------------------

import_report = st.session_state.get(
    "live_import_report"
)

if import_report:

    st.info("Latest import execution report")

    st.json(import_report)

summary = report["summary"]

st.subheader("2. Discovery execution summary")

columns = st.columns(5)

metrics = [
    ("Successful sources", summary["sources_successful"]),
    ("Failed sources", summary["sources_failed"]),
    ("Total postings", summary["total_jobs"]),
    ("India matches", summary["india_jobs"]),
    ("Role matches", summary["target_role_matches"]),
]

for column, (label, value) in zip(columns, metrics):
    column.metric(label, value)

st.caption(
    "Role matches include excluded, duplicate and "
    "review-required records. They are not necessarily "
    "eligible opportunities."
)

quality_columns = st.columns(5)

quality_metrics = [
    ("Raw records", summary.get("raw_jobs_retrieved", 0)),
    ("Duplicates removed", summary.get("duplicate_urls_removed", 0)),
    ("Invalid records", summary.get("invalid_records_removed", 0)),
    ("Partial sources", summary.get("sources_partial", 0)),
    ("Eligible jobs", summary.get("eligible", 0)),
]

for column, (label, value) in zip(
    quality_columns, quality_metrics
):
    column.metric(label, value)

with st.expander("Rejected record diagnostics"):

    rejected = report.get("rejected_records", [])

    if rejected:
        st.dataframe(
            rejected,
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("No rejected records.")

if summary.get("sources_partial", 0):
    st.warning(
        "Some sources returned incomplete results. "
        "Available records have been retained."
    )

if summary["sources_failed"]:
    st.warning(
        "Some employer sources failed. "
        "Successful source results are retained."
    )

with st.expander("Source execution details"):

    st.dataframe(
        report["sources"],
        hide_index=True,
        width="stretch",
    )

st.caption(
    f"Unknown country: "
    f"{summary['unknown_country_jobs']} | "
    f"India jobs with unknown work mode: "
    f"{summary['india_missing_work_mode']}"
)


# ----------------------------------------
# ELIGIBILITY METRICS
# ----------------------------------------

st.subheader("3. Role-first screening")

screening_columns = st.columns(4)

screening_metrics = [
    (
        "India candidates",
        summary["india_candidates_screened"],
    ),
    (
        "Unrelated roles suppressed",
        summary["suppressed_unrelated_roles"],
    ),
    (
        "Junior roles suppressed",
        summary["suppressed_junior_roles"],
    ),
    (
        "Retained for ranking",
        summary["screening_retained"],
    ),
]

for column, (label, value) in zip(
    screening_columns, screening_metrics
):
    column.metric(label, value)

st.caption(
    "Only recognized target roles that are not "
    "classified as junior or entry-level proceed "
    "to detailed ranking."
)

with st.expander("Suppressed job records"):

    suppressed = [
        {
            "Title": job["title"],
            "Company": job["company"],
            "Location": job["location"],
            "Reason": reason,
        }
        for records, reason in [
            (
                report["suppressed_roles"],
                "Unrelated role",
            ),
            (
                report["suppressed_seniority"],
                "Junior or entry-level",
            ),
        ]
        for job in records
    ]

    if suppressed:
        st.dataframe(
            suppressed,
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("No suppressed records.")

st.subheader("4. Eligibility and ranking")

columns = st.columns(5)

decisions = [
    ("Eligible", summary["eligible"]),
    ("Excluded", summary["excluded"]),
    ("Duplicate URL", summary["duplicate_url"]),
    ("Possible duplicate", summary["possible_duplicate"]),
    ("Review", summary["review"]),
]

for column, (label, value) in zip(columns, decisions):
    column.metric(label, value)

results = report["results"]

if not results:
    st.info("No target opportunities survived screening.")
    st.stop()


# ----------------------------------------
# RANKED JOB TABLE
# ----------------------------------------

role_only = st.checkbox(
    "Show target role matches only",
    value=True,
    key="live_role_only",
)

decision_filter = st.multiselect(
    "Filter by eligibility decision",
    options=[
        "Eligible",
        "Review",
        "Excluded",
        "Duplicate URL",
        "Possible duplicate",
    ],
    default=["Eligible", "Review"],
    key="live_decision_filter",
)

minimum_score = st.slider(
    "Minimum relevance score",
    min_value=0,
    max_value=100,
    value=0,
    key="live_minimum_score",
)

available_providers = sorted({
    job.get("source_provider") or "Unknown"
    for job in report["ranked_results"]
})

provider_filter = st.multiselect(
    "Filter by discovery provider",
    options=available_providers,
    default=available_providers,
    key="unified_provider_filter",
)

visible = [
    job
    for job in report["ranked_results"]
    if (
        not role_only
        or job.get("primary_role")
    )
    and job["decision"] in decision_filter
    and job["relevance_score"] >= minimum_score
    and (
        job.get("source_provider") or "Unknown"
    ) in provider_filter
]

table_rows = [
    {
        "Row": job["row"],
        "Decision": job["decision"],
        "Score": job["relevance_score"],
        "Recommendation": job["recommendation"],
        "Job Title": job["title"],
        "Company": job["company"],
        "Location": job["location"],
        "Work Mode": job["work_mode"] or "Unknown",
        "Source": job["source_provider"],
        "Role Family": job.get("primary_role") or "",
        "Seniority": job.get("seniority", ""),
        "BFSI Domains": ", ".join(
            job.get("bfsi_domains", [])
        ),
        "Eligibility Reason": job["reason"],
        "Job URL": job["url"],
    }
    for job in visible
]

st.caption(
    f"Displaying {len(visible)} of "
    f"{len(results)} ranked records."
)

if table_rows:

    st.dataframe(
        table_rows,
        hide_index=True,
        width="stretch",
        column_config={
            "Score": st.column_config.ProgressColumn(
                "Relevance Score",
                min_value=0,
                max_value=100,
                format="%.1f",
            ),
            "Job URL": st.column_config.LinkColumn(
                "Job URL",
                display_text="Open posting",
            ),
        },
    )

else:
    st.info(
        "No jobs match the current filters. "
        "Adjust the filters to inspect other records."
    )


# ----------------------------------------
# JOB INSPECTION
# ----------------------------------------

st.subheader("5. Inspect job opportunity")

jobs_by_row = {
    job["row"]: job
    for job in results
}

inspection_rows = [
    job["row"]
    for job in visible
]

if not inspection_rows:
    st.info("No visible jobs to inspect.")
    st.stop()

if st.session_state.get("live_detail_row") not in inspection_rows:
    st.session_state["live_detail_row"] = inspection_rows[0]

detail_row = st.selectbox(
    "Select a job to inspect",
    options=inspection_rows,
    format_func=lambda row: (
        f"Row {row} — "
        f"{jobs_by_row[row]['title']} | "
        f"{jobs_by_row[row]['company']}"
    ),
    key="live_detail_row",
)

job = jobs_by_row[detail_row]

columns = st.columns(3)

columns[0].metric(
    "Relevance score",
    f"{job['relevance_score']:.1f}/100",
)

columns[1].metric(
    "Recommendation",
    job["recommendation"],
)

columns[2].metric(
    "Eligibility",
    job["decision"],
)

st.write("**Eligibility reason:**", job["reason"])
st.write("**Original location:**", job["original_location"])
st.write("**Source board:**", job["source_board_id"])

url = canonical_url(job["url"])

if url:
    st.link_button("Open original job posting", url)

score_tab, evidence_tab, description_tab = st.tabs([
    "Score Breakdown",
    "Classification Evidence",
    "Job Description",
])

with score_tab:

    for dimension, points in job.get(
        "score_breakdown", {}
    ).items():

        maximum = job.get(
            "ranking_weights", {}
        ).get(dimension, 0)

        st.write(
            f"**{dimension.replace('_', ' ').title()}**"
            f" — {points}/{maximum}"
        )

        if maximum:
            st.progress(
                min(max(points / maximum, 0.0), 1.0)
            )

with evidence_tab:

    st.write(
        "**Role family:**",
        job.get("primary_role") or "Unknown",
    )

    st.write(
        "**Seniority:**",
        job.get("seniority", "Unknown"),
    )

    st.write(
        "**Employer category:**",
        job.get("company_category") or "Unknown",
    )

    st.write(
        "**Location status:**",
        job.get("location_status", "Unknown"),
    )

    st.write("**Matched role evidence**")
    st.json(job.get("matched_roles", {}))

    st.write("**BFSI evidence**")
    st.json(job.get("bfsi_evidence", {}))

    st.write("**Technical skill evidence**")
    st.json(job.get("skill_evidence", {}))

with description_tab:

    if job.get("description"):
        st.text(job["description"])

    else:
        st.info(
            "Job description unavailable from source."
        )


# ----------------------------------------
# CONTROLLED IMPORT
# ----------------------------------------

st.subheader("6. Review and approve imports")

eligible = [
    job["row"]
    for job in visible
    if job["decision"] == "Eligible"
]

# Remove selections that are no longer visible or eligible.
previous_selection = st.session_state.get(
    "live_selected_rows", []
)

valid_selection = [
    row for row in previous_selection
    if row in eligible
]

if valid_selection != previous_selection:
    st.session_state["live_selected_rows"] = valid_selection
    st.session_state["live_confirm_import"] = False


def invalidate_import_approval():
    st.session_state["live_confirm_import"] = False


st.caption(
    "Only visible eligible jobs may be selected. "
    f"Maximum {MAX_APPROVED_ROWS:,} approved jobs per import. "
    "The import engine revalidates each selected record "
    "against current database contents and business rules."
)

selected_rows = st.multiselect(
    "Select eligible jobs to save",
    options=eligible,
    format_func=lambda row: (
        f"Row {row} — "
        f"{jobs_by_row[row]['title']} | "
        f"{jobs_by_row[row]['company']}"
    ),
    key="live_selected_rows",
    max_selections=MAX_APPROVED_ROWS,
    on_change=invalidate_import_approval,
)

confirmed = st.checkbox(
    "I reviewed and approve saving these selected jobs.",
    key="live_confirm_import",
    disabled=not selected_rows,
)

if st.button(
    "Import approved opportunities",
    type="primary",
    disabled=not selected_rows or not confirmed,
):

    try:

        import_report = import_approved(
            report["incoming"],
            selected_rows,
            load_rules(),
        )

        st.session_state[
            "live_import_report"
        ] = import_report

        # Reclassify against the current database.
        # No additional network requests are made.
        discovery = {
            "india_jobs": report["india_candidates"],
            "sources": report["sources"],
            "summary": report["summary"],
        }

        st.session_state["live_report"] = (
            rank_live_discovery(
                discovery,
                existing=list_jobs(),
                rules=load_rules(),
            )
        )

        st.session_state["live_report"][
            "rejected_records"
        ] = report.get("rejected_records", [])

        for key in (
            "live_selected_rows",
            "live_confirm_import",
        ):
            st.session_state.pop(key, None)

        st.rerun()

    except Exception as exc:
        st.error(
            f"Import or refresh failed ({type(exc).__name__})."
        )
        st.warning(
            "Check saved jobs before retrying."
        )

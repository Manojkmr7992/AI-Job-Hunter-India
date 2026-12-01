"""Shared job persistence fields."""

BASE_FIELDS = (
    "url", "title", "company",
    "location", "country", "work_mode",
)

METADATA_FIELDS = (
    "description",
    "source_provider",
    "source_board_id",
    "source_job_id",
    "original_location",
    "employment_type",
    "posted_at",
    "valid_through",
)

ALL_FIELDS = BASE_FIELDS + METADATA_FIELDS


def job_metadata(job):

    return {
        field: str(job.get(field) or "").strip()
        for field in METADATA_FIELDS
    }


def persistence_values(job):

    return {
        **{
            field: job[field].strip()
            for field in BASE_FIELDS
        },
        **job_metadata(job),
    }

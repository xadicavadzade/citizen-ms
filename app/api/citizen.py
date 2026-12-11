"""
Citizen-MS API endpoints.

Handles DB citizen validation, Citizen-MS processing,
and batch progress tracking.
"""

import asyncio
import logging
import uuid

from math import ceil

from fastapi import (
    APIRouter,
    HTTPException,
)

from app.schemas.citizen import (
    CitizenProcessStartResponse,
    CitizenProcessStatusResponse,
    CitizenValidationResponse,
)

from urllib.parse import urlparse

from app.services.citizen_fetcher import (
    BATCH_SIZE,
    CITIZEN_SERVICE_URL,
    MAX_WORKERS,
    fetch_citizens_data,
    validate_citizen_ms_config,
)

from app.services.db_source import (
    CitizenDBError,
    check_db_connection,
    get_source_info,
    load_citizens_from_db,
)


logger = logging.getLogger(
    __name__
)


router = APIRouter(
    prefix="/citizen",
    tags=["citizen"],
)


MAX_RECORDS = 5000


# ---------------------------------------------------------------------------
# Temporary Processing Job Store
# ---------------------------------------------------------------------------

JOB_STORE: dict[
    str,
    dict,
] = {}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _load_citizens():
    """Read and validate citizens from the database."""

    try:
        return (
            await asyncio.to_thread(
                load_citizens_from_db,
            )
        )

    except CitizenDBError as e:
        logger.error(
            "Citizen DB error: %s",
            e,
        )

        raise HTTPException(
            status_code=503,
            detail=str(e),
        )


def _validate_record_count(
    citizen_data: dict,
    invalid_rows: list[dict],
) -> int:
    """Validate record count."""

    total = (
        len(citizen_data)
        + len(invalid_rows)
    )

    if total == 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "No citizen records were found."
            ),
        )

    if total > MAX_RECORDS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Maximum {MAX_RECORDS} "
                "records are allowed."
            ),
        )

    return total


def _update_job_progress(
    job_id: str,
    progress: dict,
) -> None:
    """Update in-memory job progress."""

    job = JOB_STORE.get(
        job_id
    )

    if not job:
        return

    job.update(
        progress
    )

    job["message"] = (
        f"Processing batch "
        f"{progress['current_batch']} "
        f"of "
        f"{progress['total_batches']}"
    )


async def _run_processing_job(
    job_id: str,
    citizen_data: dict,
) -> None:
    """Run Citizen-MS processing in background."""

    try:
        JOB_STORE[
            job_id
        ][
            "status"
        ] = "PROCESSING"

        await asyncio.to_thread(
            fetch_citizens_data,
            citizen_data,
            lambda progress: (
                _update_job_progress(
                    job_id,
                    progress,
                )
            ),
        )

        job = (
            JOB_STORE[
                job_id
            ]
        )

        logger.info(
            "Processing job %s completed (%s records)",
            job_id,
            job["total"],
        )

        job[
            "status"
        ] = "COMPLETED"

        job[
            "processed"
        ] = job[
            "total"
        ]

        job[
            "remaining"
        ] = 0

        job[
            "progress_percent"
        ] = 100

        job[
            "message"
        ] = (
            "Processing completed."
        )

    except Exception:
        logger.exception(
            "Processing job %s failed",
            job_id,
        )

        job = JOB_STORE.get(
            job_id
        )

        if job:
            job[
                "status"
            ] = "FAILED"

            job[
                "message"
            ] = (
                "Processing failed."
            )


# ---------------------------------------------------------------------------
# Validate DB Records
# ---------------------------------------------------------------------------

@router.post(
    "/validate",
    response_model=CitizenValidationResponse,
)
async def validate_citizen_records():
    """Validate FIN and DOB without Citizen-MS call."""

    (
        citizen_data,
        invalid_rows,
    ) = (
        await _load_citizens()
    )

    total = (
        _validate_record_count(
            citizen_data,
            invalid_rows,
        )
    )

    logger.info(
        "Validation: %s total, %s valid, %s invalid",
        total,
        len(citizen_data),
        len(invalid_rows),
    )

    fin_errors = sum(
        1
        for item in invalid_rows
        if item["field"] == "FIN"
    )

    dob_errors = sum(
        1
        for item in invalid_rows
        if item["field"] == "DOB"
    )

    fin_dob_errors = sum(
        1
        for item in invalid_rows
        if item["field"] == "FIN_DOB"
    )

    return {
        "total": total,
        "valid": len(
            citizen_data
        ),
        "invalid": len(
            invalid_rows
        ),
        "fin_errors": fin_errors,
        "dob_errors": dob_errors,
        "fin_dob_errors": (
            fin_dob_errors
        ),
        "invalid_records": (
            invalid_rows
        ),
    }


# ---------------------------------------------------------------------------
# Start Processing
# ---------------------------------------------------------------------------

@router.post(
    "/process",
    response_model=CitizenProcessStartResponse,
)
async def process_citizen_records():
    """Start Citizen-MS processing job."""

    (
        citizen_data,
        invalid_rows,
    ) = (
        await _load_citizens()
    )

    _validate_record_count(
        citizen_data,
        invalid_rows,
    )

    if not citizen_data:
        raise HTTPException(
            status_code=400,
            detail=(
                "There are no valid records to process."
            ),
        )

    try:
        validate_citizen_ms_config()

    except RuntimeError as e:
        logger.error(
            "Citizen-MS configuration error: %s",
            e,
        )

        raise HTTPException(
            status_code=503,
            detail=(
                "Citizen-MS service is not configured correctly."
            ),
        )

    job_id = str(
        uuid.uuid4()
    )

    total = len(
        citizen_data
    )

    total_batches = ceil(
        total
        / BATCH_SIZE
    )

    JOB_STORE[
        job_id
    ] = {
        "job_id": job_id,
        "status": "PENDING",

        "total": total,
        "processed": 0,
        "remaining": total,

        "current_batch": 0,
        "total_batches": (
            total_batches
        ),

        "batch_start": 0,
        "batch_end": 0,

        "progress_percent": 0,

        "message": (
            "Waiting to start."
        ),
    }

    logger.info(
        "Processing job %s started: %s records in %s batches",
        job_id,
        total,
        total_batches,
    )

    asyncio.create_task(
        _run_processing_job(
            job_id=job_id,
            citizen_data=citizen_data,
        )
    )

    return {
        "job_id": job_id,
        "status": "PENDING",
        "total": total,
        "batch_size": (
            BATCH_SIZE
        ),
        "total_batches": (
            total_batches
        ),
    }


# ---------------------------------------------------------------------------
# Job Status
# ---------------------------------------------------------------------------

@router.get(
    "/status/{job_id}",
    response_model=CitizenProcessStatusResponse,
)
async def get_process_status(
    job_id: str,
):
    """Return batch processing progress."""

    job = JOB_STORE.get(
        job_id
    )

    if not job:
        raise HTTPException(
            status_code=404,
            detail=(
                "Processing job was not found."
            ),
        )

    return job


# ---------------------------------------------------------------------------
# Data Source Info
# ---------------------------------------------------------------------------

@router.get(
    "/source",
)
async def get_data_source():
    """Describe where records come from (no secrets)."""

    return {
        "database": get_source_info(),
        "citizen_ms_host": (
            urlparse(
                CITIZEN_SERVICE_URL
            ).hostname
            if CITIZEN_SERVICE_URL
            else None
        ),
        "batch_size": BATCH_SIZE,
        "parallel_requests": MAX_WORKERS,
        "max_records": MAX_RECORDS,
    }


# ---------------------------------------------------------------------------
# Database Connection Check
# ---------------------------------------------------------------------------

@router.get(
    "/db-check",
)
async def check_database():
    """Check the Oracle connection without loading records."""

    try:
        return (
            await asyncio.to_thread(
                check_db_connection,
            )
        )

    except CitizenDBError as e:
        raise HTTPException(
            status_code=503,
            detail=str(e),
        )

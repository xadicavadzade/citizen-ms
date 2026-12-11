"""
Citizen-MS data fetching service.

Fetches citizen personal information from Citizen-MS
using FIN and birth date.
"""

import logging
import os

from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed,
)

from datetime import (
    date,
    datetime,
)

from math import ceil
from pathlib import Path
from typing import Callable

import requests

from dotenv import load_dotenv
from requests.auth import HTTPBasicAuth


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE_DIR = (
    Path(__file__)
    .resolve()
    .parent
    .parent
    .parent
)

load_dotenv(
    BASE_DIR / ".env"
)

logger = logging.getLogger(__name__)


CITIZEN_SERVICE_URL = os.getenv(
    "CITIZEN_SERVICE_URL"
)

CITIZEN_AUTH_USERNAME = os.getenv(
    "CITIZEN_AUTH_USERNAME"
)

CITIZEN_AUTH_PASSWORD = os.getenv(
    "CITIZEN_AUTH_PASSWORD"
)


REQUEST_TIMEOUT = 10
DEFAULT_MAX_DATA_AGE_HOURS = 72

BATCH_SIZE = 100
MAX_WORKERS = 5


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class CitizenMSRequestError(RuntimeError):
    """Citizen-MS request error with status code."""

    def __init__(
        self,
        message: str,
        status_code: int,
    ):
        super().__init__(message)

        self.status_code = status_code


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def validate_citizen_ms_config() -> None:
    """Validate required Citizen-MS configuration."""

    missing = []

    if not CITIZEN_SERVICE_URL:
        missing.append(
            "CITIZEN_SERVICE_URL"
        )

    if not CITIZEN_AUTH_USERNAME:
        missing.append(
            "CITIZEN_AUTH_USERNAME"
        )

    if not CITIZEN_AUTH_PASSWORD:
        missing.append(
            "CITIZEN_AUTH_PASSWORD"
        )

    if missing:
        raise RuntimeError(
            (
                "Missing Citizen-MS configuration: "
                + ", ".join(missing)
            )
        )


def _extract_error_message(
    response: requests.Response,
) -> str:
    """Extract readable error message."""

    try:
        data = response.json()

        if isinstance(data, dict):
            return (
                data.get("message")
                or data.get("errorCode")
                or data.get("detail")
                or "Citizen-MS request failed"
            )

    except ValueError:
        pass

    return (
        response.text.strip()
        or "Citizen-MS request failed"
    )


def _current_insert_date() -> str:
    """Return current processing time."""

    return datetime.now().strftime(
        "%d.%m.%Y %H:%M:%S"
    )


# ---------------------------------------------------------------------------
# Citizen-MS Request
# ---------------------------------------------------------------------------

def fetch_citizen_info(
    pin: str,
    dob: date,
    max_data_age_hours: int = DEFAULT_MAX_DATA_AGE_HOURS,
) -> tuple[dict, int]:
    """Fetch Citizen-MS data for one citizen."""

    validate_citizen_ms_config()

    url = (
        f"{CITIZEN_SERVICE_URL.rstrip('/')}"
        "/personal-info"
    )

    params = {
        "pin": pin,
        "birthDate": dob.strftime(
            "%d.%m.%Y"
        ),
    }

    headers = {
        "Accept": "*/*",
        "Max-Data-Age-Hours": str(
            max_data_age_hours
        ),
    }

    try:
        response = requests.get(
            url,
            params=params,
            headers=headers,
            auth=HTTPBasicAuth(
                CITIZEN_AUTH_USERNAME,
                CITIZEN_AUTH_PASSWORD,
            ),
            timeout=REQUEST_TIMEOUT,
        )

    except requests.Timeout as e:
        logger.warning(
            "Citizen-MS request timed out"
        )

        raise CitizenMSRequestError(
            message="Citizen-MS request timed out",
            status_code=504,
        ) from e

    except requests.RequestException as e:
        logger.exception(
            "Citizen-MS connection failed: %s",
            e,
        )

        raise CitizenMSRequestError(
            message="Citizen-MS connection failed",
            status_code=503,
        ) from e

    if not response.ok:
        error_message = (
            _extract_error_message(
                response
            )
        )

        logger.warning(
            "Citizen-MS returned status %s: %s",
            response.status_code,
            error_message,
        )

        raise CitizenMSRequestError(
            message=error_message,
            status_code=response.status_code,
        )

    try:
        data = response.json()

    except ValueError as e:
        raise CitizenMSRequestError(
            message=(
                "Citizen-MS returned "
                "invalid JSON response"
            ),
            status_code=502,
        ) from e

    if not isinstance(data, dict):
        raise CitizenMSRequestError(
            message=(
                "Citizen-MS returned "
                "unexpected response format"
            ),
            status_code=502,
        )

    return (
        data,
        response.status_code,
    )


# ---------------------------------------------------------------------------
# Single Citizen Processing
# ---------------------------------------------------------------------------

def _process_citizen(
    pin: str,
    dob: date,
) -> dict:
    """Process one citizen."""

    try:
        _, status_code = (
            fetch_citizen_info(
                pin=pin,
                dob=dob,
            )
        )

        return {
            "fin": pin,
            "dob": dob.strftime(
                "%d.%m.%Y"
            ),
            "status": "SUCCESS",
            "status_code": status_code,
            "reason": "",
            "insert_date": (
                _current_insert_date()
            ),
        }

    except CitizenMSRequestError as e:
        return {
            "fin": pin,
            "dob": dob.strftime(
                "%d.%m.%Y"
            ),
            "status": "FAILED",
            "status_code": e.status_code,
            "reason": str(e),
            "insert_date": (
                _current_insert_date()
            ),
        }


# ---------------------------------------------------------------------------
# Batch Processing
# ---------------------------------------------------------------------------

def fetch_citizens_data(
    citizen_data: dict[str, date],
    progress_callback: Callable[[dict], None] | None = None,
) -> list[dict]:
    """
    Process citizens in batches.

    Calls progress_callback after every completed batch.
    """

    validate_citizen_ms_config()

    items = list(
        citizen_data.items()
    )

    total = len(items)

    total_batches = ceil(
        total / BATCH_SIZE
    )

    all_results = []

    for (
        batch_index,
        batch_start,
    ) in enumerate(
        range(
            0,
            total,
            BATCH_SIZE,
        ),
        start=1,
    ):
        batch = items[
            batch_start:
            batch_start + BATCH_SIZE
        ]

        batch_end = (
            batch_start
            + len(batch)
        )

        logger.info(
            (
                "Processing batch %s/%s, "
                "records %s-%s"
            ),
            batch_index,
            total_batches,
            batch_start + 1,
            batch_end,
        )

        ordered_results = [
            None
        ] * len(batch)

        with ThreadPoolExecutor(
            max_workers=MAX_WORKERS,
        ) as executor:

            future_to_index = {}

            for (
                index,
                (pin, dob),
            ) in enumerate(
                batch
            ):
                future = executor.submit(
                    _process_citizen,
                    pin,
                    dob,
                )

                future_to_index[
                    future
                ] = index

            for future in as_completed(
                future_to_index
            ):
                index = (
                    future_to_index[
                        future
                    ]
                )

                pin, dob = batch[index]

                try:
                    ordered_results[
                        index
                    ] = future.result()

                except Exception:
                    logger.exception(
                        "Unexpected citizen processing error"
                    )

                    ordered_results[
                        index
                    ] = {
                        "fin": pin,
                        "dob": dob.strftime(
                            "%d.%m.%Y"
                        ),
                        "status": "FAILED",
                        "status_code": 500,
                        "reason": (
                            "Unexpected processing error"
                        ),
                        "insert_date": (
                            _current_insert_date()
                        ),
                    }

        batch_results = [
            result
            for result
            in ordered_results
            if result is not None
        ]

        # ---------------------------------------------------------------
        # DB WRITE WILL GO HERE
        # ---------------------------------------------------------------
        #
        # save_batch_results(...)
        #
        # save_non_success_results(...)
        #

        all_results.extend(
            batch_results
        )

        processed = batch_end

        remaining = max(
            total - processed,
            0,
        )

        progress_percent = round(
            (
                processed
                / total
            )
            * 100
        )

        if progress_callback:
            progress_callback(
                {
                    "processed": processed,
                    "remaining": remaining,
                    "current_batch": batch_index,
                    "total_batches": total_batches,
                    "batch_start": batch_start + 1,
                    "batch_end": batch_end,
                    "progress_percent": progress_percent,
                }
            )

    return all_results
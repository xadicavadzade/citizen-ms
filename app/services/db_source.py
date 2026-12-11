"""
Oracle citizen source.

Reads citizen FIN and birth date values from an Oracle table
and validates them with the same rules as the Excel parser.
"""

import logging
import os
import re

from datetime import date
from pathlib import Path

import oracledb

from dotenv import load_dotenv

from app.services.excel_parser import (
    DOB_COLUMN_NAMES,
    PASS_NO_COLUMN_NAMES,
    validate_citizen_rows,
)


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


ORACLE_USER = os.getenv("ORACLE_USER")
ORACLE_PASSWORD = os.getenv("ORACLE_PASSWORD")
ORACLE_HOST = os.getenv("ORACLE_HOST")
ORACLE_PORT = os.getenv("ORACLE_PORT", "1521")
ORACLE_SERVICE_NAME = os.getenv("ORACLE_SERVICE_NAME")

# Table to read, e.g. SCHEMA.TABLE_NAME.
CITIZEN_DB_TABLE = os.getenv("CITIZEN_DB_TABLE")

# Optional custom query. Overrides CITIZEN_DB_TABLE when set.
CITIZEN_DB_QUERY = os.getenv("CITIZEN_DB_QUERY")

DB_CONNECT_TIMEOUT = 10

TABLE_NAME_PATTERN = re.compile(
    r"^[A-Za-z][A-Za-z0-9_$#]*(\.[A-Za-z][A-Za-z0-9_$#]*)?$"
)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class CitizenDBError(RuntimeError):
    """Database is not configured or could not be read."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def validate_db_config() -> None:
    """Validate required database configuration."""

    missing = [
        name
        for name, value in (
            ("ORACLE_USER", ORACLE_USER),
            ("ORACLE_PASSWORD", ORACLE_PASSWORD),
            ("ORACLE_HOST", ORACLE_HOST),
            ("ORACLE_SERVICE_NAME", ORACLE_SERVICE_NAME),
        )
        if not value
    ]

    if not CITIZEN_DB_QUERY and not CITIZEN_DB_TABLE:
        missing.append(
            "CITIZEN_DB_TABLE"
        )

    if missing:
        raise CitizenDBError(
            "Missing database configuration: "
            + ", ".join(missing)
        )

    if (
        not CITIZEN_DB_QUERY
        and not TABLE_NAME_PATTERN.match(
            CITIZEN_DB_TABLE
        )
    ):
        raise CitizenDBError(
            "CITIZEN_DB_TABLE is not a valid "
            "table name (expected SCHEMA.TABLE)."
        )


def _build_query() -> str:
    """Return the SELECT that reads citizen rows."""

    if CITIZEN_DB_QUERY:
        return CITIZEN_DB_QUERY

    return (
        f"SELECT * FROM {CITIZEN_DB_TABLE}"
    )


def _find_column(
    column_names: list[str],
    accepted: set[str],
) -> int | None:
    """Return index of the first column whose name is accepted."""

    for index, name in enumerate(
        column_names
    ):
        if name.strip().lower() in accepted:
            return index

    return None


def _fetch_raw_rows() -> list[tuple]:
    """Run the query and return (FIN, DOB) rows."""

    validate_db_config()

    try:
        with oracledb.connect(
            user=ORACLE_USER,
            password=ORACLE_PASSWORD,
            host=ORACLE_HOST,
            port=int(ORACLE_PORT),
            service_name=ORACLE_SERVICE_NAME,
            tcp_connect_timeout=DB_CONNECT_TIMEOUT,
        ) as conn:

            with conn.cursor() as cur:
                cur.execute(
                    _build_query()
                )

                column_names = [
                    column[0]
                    for column in cur.description
                ]

                fin_index = _find_column(
                    column_names,
                    PASS_NO_COLUMN_NAMES,
                )

                dob_index = _find_column(
                    column_names,
                    DOB_COLUMN_NAMES,
                )

                if (
                    fin_index is None
                    or dob_index is None
                ):
                    raise CitizenDBError(
                        "Could not find FIN and birth date "
                        "columns in the table. Found: "
                        + ", ".join(column_names)
                    )

                return [
                    (
                        row[fin_index],
                        row[dob_index],
                    )
                    for row in cur.fetchall()
                ]

    except oracledb.Error as e:
        logger.exception(
            "Citizen DB read failed: %s",
            e,
        )

        raise CitizenDBError(
            _describe_oracle_error(e)
        ) from e


def _describe_oracle_error(
    error: oracledb.Error,
) -> str:
    """Turn an Oracle error into a message the user can act on."""

    code = getattr(
        error.args[0] if error.args else None,
        "full_code",
        "",
    ) or ""

    if code.startswith("DPY-6"):
        return (
            "Cannot reach the Oracle server "
            f"({ORACLE_HOST}:{ORACLE_PORT}). "
            "Connect to the bank VPN or ask for "
            "network access to this server."
        )

    if code == "ORA-01017":
        return (
            "Oracle login failed: wrong username "
            "or password (ORACLE_USER / ORACLE_PASSWORD)."
        )

    if code == "ORA-28000":
        return "Oracle account is locked."

    if code == "ORA-00942":
        return (
            "Table not found or no access: "
            f"{CITIZEN_DB_TABLE or 'CITIZEN_DB_QUERY'}."
        )

    if code.startswith("ORA-12514"):
        return (
            "Oracle service name not found: "
            f"{ORACLE_SERVICE_NAME}."
        )

    return (
        "Could not read citizens from the database"
        + (f" ({code})." if code else ".")
    )


# ---------------------------------------------------------------------------
# Public Function
# ---------------------------------------------------------------------------

def get_source_info() -> dict:
    """Describe the configured data source (no secrets)."""

    return {
        "host": ORACLE_HOST,
        "port": ORACLE_PORT,
        "service_name": ORACLE_SERVICE_NAME,
        "table": (
            None
            if CITIZEN_DB_QUERY
            else CITIZEN_DB_TABLE
        ),
        "custom_query": bool(
            CITIZEN_DB_QUERY
        ),
    }


def check_db_connection() -> dict:
    """Connect to Oracle and count the source rows."""

    validate_db_config()

    try:
        with oracledb.connect(
            user=ORACLE_USER,
            password=ORACLE_PASSWORD,
            host=ORACLE_HOST,
            port=int(ORACLE_PORT),
            service_name=ORACLE_SERVICE_NAME,
            tcp_connect_timeout=DB_CONNECT_TIMEOUT,
        ) as conn:

            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM ("
                    + _build_query()
                    + ")"
                )

                (row_count,) = cur.fetchone()

                return {
                    "ok": True,
                    "server_version": conn.version,
                    "row_count": row_count,
                }

    except oracledb.Error as e:
        logger.warning(
            "Citizen DB connection check failed: %s",
            e,
        )

        raise CitizenDBError(
            _describe_oracle_error(e)
        ) from e


def load_citizens_from_db() -> tuple[
    dict[str, date],
    list[dict],
]:
    """Read citizens from DB and return valid and invalid records.

    Row numbers are 1-based positions in the query result.
    """

    rows = _fetch_raw_rows()

    logger.info(
        "Read %s rows from %s",
        len(rows),
        CITIZEN_DB_TABLE or "CITIZEN_DB_QUERY",
    )

    return validate_citizen_rows(
        (
            index,
            fin,
            dob,
        )
        for index, (fin, dob) in enumerate(
            rows,
            start=1,
        )
    )

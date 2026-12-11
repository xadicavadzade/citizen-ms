"""
Excel parsing and validation service.

Reads citizen FIN and birth date values from Excel,
validates them, and separates valid and invalid records.
"""

from datetime import date
from io import BytesIO
from typing import Iterable, Union

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

PASS_NO_COLUMN_NAMES = {
    "pin_no",
    "pin no",
    "pin",
    "pin_code",
    "pin code",
    "fin",
    "fin code",
    "fin_code",
}

DOB_COLUMN_NAMES = {
    "dob",
    "birth date",
    "birth_date",
    "date of birth",
}

PASS_NO_LENGTH = 7


# ---------------------------------------------------------------------------
# FIN Validation
# ---------------------------------------------------------------------------

def _clean_pass_no(
    value: str,
) -> str | None:
    """Normalize and validate citizen FIN."""

    pass_no = value.strip().upper()

    if not pass_no:
        return None

    if " " in pass_no:
        return None

    if len(pass_no) != PASS_NO_LENGTH:
        return None

    if not pass_no.isalnum():
        return None

    return pass_no


# ---------------------------------------------------------------------------
# DOB Validation
# ---------------------------------------------------------------------------

def _clean_dob(
    value,
) -> date | None:
    """Normalize and validate birth date."""

    if pd.isna(value):
        return None

    try:
        parsed_date = pd.to_datetime(
            value,
            errors="raise",
        ).date()

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):
        return None

    today = date.today()

    if parsed_date > today:
        return None

    if parsed_date.year < 1900:
        return None

    return parsed_date


def _format_dob_for_display(
    value,
) -> str | None:
    """Format DOB for frontend display."""

    if value is None:
        return None

    if pd.isna(value):
        return None

    if isinstance(
        value,
        date,
    ):
        return value.strftime(
            "%m.%d.%Y"
        )

    try:
        parsed_date = pd.to_datetime(
            value,
            errors="raise",
        ).date()

        return parsed_date.strftime(
            "%m.%d.%Y"
        )

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):
        return str(value)


# ---------------------------------------------------------------------------
# Invalid Record
# ---------------------------------------------------------------------------

def _build_invalid_record(
    row_number: int,
    raw_fin,
    raw_dob,
    field: str,
    reason: str,
) -> dict:
    """Create frontend-friendly invalid record."""

    return {
        "id": (
            f"{field}-{row_number}"
        ),
        "row": row_number,
        "fin": (
            None
            if pd.isna(raw_fin)
            else str(raw_fin)
        ),
        "dob": (
            _format_dob_for_display(
                raw_dob
            )
        ),
        "field": field,
        "reason": reason,
    }


# ---------------------------------------------------------------------------
# Row Validation (shared by Excel and DB sources)
# ---------------------------------------------------------------------------

def validate_citizen_rows(
    rows: Iterable[tuple[int, object, object]],
) -> tuple[
    dict[str, date],
    list[dict],
]:
    """Validate (row_number, raw_fin, raw_dob) rows.

    Returns valid FIN -> DOB records and a list of invalid rows.
    """

    citizen_data: dict[
        str,
        date,
    ] = {}

    invalid_rows: list[
        dict
    ] = []

    for (
        row_number,
        raw_fin,
        raw_dob,
    ) in rows:

        # Ignore completely empty rows.
        if (
            pd.isna(raw_fin)
            and pd.isna(raw_dob)
        ):
            continue

        # -----------------------------------------------------------
        # Validate FIN
        # -----------------------------------------------------------

        fin_error = None
        pass_no = None

        if pd.isna(
            raw_fin
        ):
            fin_error = (
                "FIN is required "
                "and cannot be empty."
            )

        else:
            pass_no = (
                _clean_pass_no(
                    str(
                        raw_fin
                    )
                )
            )

            if pass_no is None:
                fin_error = (
                    "FIN must contain exactly "
                    "7 alphanumeric characters "
                    "without spaces."
                )

        # -----------------------------------------------------------
        # Validate DOB
        # -----------------------------------------------------------

        dob_error = None
        dob = None

        if pd.isna(
            raw_dob
        ):
            dob_error = (
                "Birth date is required "
                "and cannot be empty."
            )

        else:
            dob = _clean_dob(
                raw_dob
            )

            if dob is None:
                dob_error = (
                    "Birth date has an invalid "
                    "format or contains "
                    "an invalid date."
                )

        # -----------------------------------------------------------
        # FIN + DOB invalid
        # -----------------------------------------------------------

        if (
            fin_error
            and dob_error
        ):
            invalid_rows.append(
                _build_invalid_record(
                    row_number=row_number,
                    raw_fin=raw_fin,
                    raw_dob=raw_dob,
                    field="FIN_DOB",
                    reason=(
                        f"FIN: {fin_error} "
                        f"DOB: {dob_error}"
                    ),
                )
            )

            continue

        # -----------------------------------------------------------
        # FIN invalid
        # -----------------------------------------------------------

        if fin_error:
            invalid_rows.append(
                _build_invalid_record(
                    row_number=row_number,
                    raw_fin=raw_fin,
                    raw_dob=raw_dob,
                    field="FIN",
                    reason=fin_error,
                )
            )

            continue

        # -----------------------------------------------------------
        # DOB invalid
        # -----------------------------------------------------------

        if dob_error:
            invalid_rows.append(
                _build_invalid_record(
                    row_number=row_number,
                    raw_fin=raw_fin,
                    raw_dob=raw_dob,
                    field="DOB",
                    reason=dob_error,
                )
            )

            continue

        # -----------------------------------------------------------
        # Duplicate FIN
        # -----------------------------------------------------------

        if (
            pass_no
            in citizen_data
        ):
            invalid_rows.append(
                {
                    "id": (
                        f"FIN-{row_number}"
                    ),
                    "row": row_number,
                    "fin": pass_no,
                    "dob": (
                        dob.strftime(
                            "%m.%d.%Y"
                        )
                    ),
                    "field": "FIN",
                    "reason": (
                        "This FIN appears "
                        "more than once "
                        "in the source data."
                    ),
                }
            )

            continue

        citizen_data[
            pass_no
        ] = dob

    return (
        citizen_data,
        invalid_rows,
    )


# ---------------------------------------------------------------------------
# Excel Extraction
# ---------------------------------------------------------------------------

def _extract_citizen_data(
    df: pd.DataFrame,
) -> tuple[
    dict[str, date],
    list[dict],
]:
    """Find FIN/DOB columns in the sheet and validate their rows."""

    pass_mask = df.map(
        lambda x: (
            str(x)
            .strip()
            .lower()
            in PASS_NO_COLUMN_NAMES
        )
        if pd.notna(x)
        else False
    )

    pass_positions = list(
        zip(
            *np.where(
                pass_mask
            )
        )
    )

    rows: list[tuple[int, object, object]] = []

    for (
        header_row,
        pass_col,
    ) in pass_positions:

        dob_col = None

        for col_idx in range(
            len(
                df.columns
            )
        ):
            cell_value = df.iloc[
                header_row,
                col_idx,
            ]

            if pd.isna(
                cell_value
            ):
                continue

            if (
                str(
                    cell_value
                )
                .strip()
                .lower()
                in DOB_COLUMN_NAMES
            ):
                dob_col = (
                    col_idx
                )

                break

        if dob_col is None:
            continue

        for row_idx in range(
            header_row + 1,
            len(df),
        ):
            rows.append(
                (
                    row_idx + 1,
                    df.iloc[row_idx, pass_col],
                    df.iloc[row_idx, dob_col],
                )
            )

    return validate_citizen_rows(
        rows
    )


# ---------------------------------------------------------------------------
# Public Function
# ---------------------------------------------------------------------------

def parse_citizen_excel(
    file_path_or_file: Union[
        str,
        BytesIO,
    ],
) -> tuple[
    dict[str, date],
    list[dict],
]:
    """Read Excel and return valid and invalid citizen records."""

    df = pd.read_excel(
        file_path_or_file,
        sheet_name=0,
        header=None,
    )

    return (
        _extract_citizen_data(
            df
        )
    )
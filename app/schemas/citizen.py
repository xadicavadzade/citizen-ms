from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

class InvalidCitizenRow(BaseModel):
    id: str
    row: int
    fin: str | None
    dob: str | None
    field: str
    reason: str


class CitizenValidationResponse(BaseModel):
    total: int
    valid: int
    invalid: int

    fin_errors: int
    dob_errors: int
    fin_dob_errors: int

    invalid_records: list[InvalidCitizenRow]


# ---------------------------------------------------------------------------
# Processing
# ---------------------------------------------------------------------------

class CitizenProcessStartResponse(BaseModel):
    job_id: str
    status: str

    total: int
    batch_size: int
    total_batches: int


class CitizenProcessStatusResponse(BaseModel):
    job_id: str
    status: str

    total: int
    processed: int
    remaining: int

    current_batch: int
    total_batches: int

    batch_start: int
    batch_end: int

    progress_percent: int
    message: str
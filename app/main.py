import logging

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.citizen import router as citizen_router


# Built React site (frontend/dist). Present in the Docker image;
# in local development the site is served by Vite instead.
FRONTEND_DIST = (
    Path(__file__)
    .resolve()
    .parent
    .parent
    / "frontend"
    / "dist"
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


app = FastAPI(
    title="Citizen-MS Integration",
    version="1.0.0",
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "Content-Disposition",
        "X-Process-Status",
        "X-Records-Total",
        "X-Records-Valid",
        "X-Records-Successful",
        "X-Records-Failed",
        "X-Records-Invalid",
    ],
)


@app.get(
    "/health",
    include_in_schema=False,
)
def health():
    """Liveness/readiness probe."""

    return {"status": "ok"}


app.include_router(
    citizen_router
)


# Must be mounted last so API routes take precedence.
if FRONTEND_DIST.is_dir():
    app.mount(
        "/",
        StaticFiles(
            directory=FRONTEND_DIST,
            html=True,
        ),
        name="frontend",
    )

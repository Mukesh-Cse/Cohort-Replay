"""Local researcher interface backed by a read-only snapshot."""

from pathlib import Path

import duckdb
from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .fixtures import demonstrate_bad_inputs, replay
from .queries import OFFICIAL, OFFICIAL_QUESTION, CohortDefinition, count_patients, receipt
from .release import release_count

WEB = Path(__file__).with_name("web")


def create_app(database: Path, *, demo_mode=False):
    app = FastAPI(title="Cohort Replay")
    app.mount("/assets", StaticFiles(directory=WEB), name="assets")

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, error: RequestValidationError):
        # The default validator includes submitted values in errors. Omit those values.
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "Invalid cohort definition. See the supported filters in /docs."}, 422)
        return await request_validation_exception_handler(request, error)

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(WEB / "index.html")

    @app.get("/health")
    def health():
        if not database.is_file():
            return JSONResponse({"status": "unavailable"}, 503)
        try:
            with duckdb.connect(str(database), read_only=True) as db:
                db.execute("SELECT rules_version FROM dataset_run").fetchone()
        except duckdb.Error:
            return JSONResponse({"status": "unavailable"}, 503)
        return {"status": "ready", "dataset": "fixture" if demo_mode else "imported"}

    @app.get("/api/preset")
    def preset():
        return {"question": OFFICIAL_QUESTION, "definition": OFFICIAL.model_dump(mode="json")}

    @app.post("/api/cohorts/count")
    def count(definition: CohortDefinition):
        if not database.is_file():
            return JSONResponse({"detail": "Import a dataset before running a cohort query."}, 503)
        try:
            with duckdb.connect(str(database), read_only=True) as db:
                result = release_count(count_patients(db, definition))
                return {
                    **result,
                    "dataset": "fixture" if demo_mode else "imported",
                    "receipt": receipt(db, definition),
                }
        except duckdb.Error:
            return JSONResponse({"detail": "The dataset snapshot is unavailable."}, 503)

    @app.post("/api/replay/same-day-lab")
    def same_day():
        return replay()

    @app.post("/api/replay/bad-inputs")
    def bad_inputs():
        return demonstrate_bad_inputs()

    return app

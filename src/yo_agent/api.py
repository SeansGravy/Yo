"""Local-only FastAPI surface and browser demo."""

from __future__ import annotations

import tempfile
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from .application import Application
from .models import ResearchResult
from .vector_store import validate_library

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


@lru_cache(maxsize=1)
def get_application() -> Application:
    return Application.build()


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    library: str


def create_api(application: Application | None = None) -> FastAPI:
    api = FastAPI(title="Yo Local Agent", version="1.0.0")

    def current() -> Application:
        return application or get_application()

    @api.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request=request, name="index.html")

    @api.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "yo-local-agent"}

    @api.get("/api/libraries")
    def libraries() -> dict[str, list[dict[str, object]]]:
        runtime = current()
        return {
            "libraries": [
                {"name": name, "documents": runtime.state.document_count(name)}
                for name in runtime.state.list_libraries()
            ]
        }

    @api.post("/api/ingest")
    async def ingest(
        library: str = Form(...),
        files: list[UploadFile] = File(...),  # noqa: B008
    ) -> dict[str, object]:
        try:
            library = validate_library(library)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if not files:
            raise HTTPException(422, "at least one file is required")
        records = []
        with tempfile.TemporaryDirectory(prefix="yo-upload-") as directory:
            for upload in files:
                content = await upload.read(MAX_UPLOAD_BYTES + 1)
                if len(content) > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, f"file exceeds 25 MB: {upload.filename}")
                safe_name = Path(upload.filename or "upload.txt").name
                path = Path(directory) / safe_name
                path.write_bytes(content)
                try:
                    record = current().ingestion.ingest_file(path, library, source_label=safe_name)
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                if record:
                    records.append(record.model_dump(mode="json"))
        return {"ingested": records, "count": len(records)}

    @api.post("/api/ask", response_model=ResearchResult)
    def ask(payload: QuestionRequest) -> ResearchResult:
        try:
            return current().agent.ask(payload.question, payload.library)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @api.post("/api/research", response_model=ResearchResult)
    def research(payload: QuestionRequest) -> ResearchResult:
        try:
            return current().agent.research(payload.question, payload.library)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @api.get("/api/runs/{run_id}", response_model=ResearchResult)
    def run(run_id: str) -> ResearchResult:
        result = current().state.get_run(run_id)
        if result is None:
            raise HTTPException(404, "run not found")
        return result

    return api


app = create_api()

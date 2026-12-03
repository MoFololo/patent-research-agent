"""Loopback workbench: unchanged offline research plus opt-in public online jobs.

One worker; job lookup is ephemeral, while online material/report snapshots persist.
No query, document, prompt or credential logging.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
import os
import json
from pathlib import Path
from threading import RLock
import time
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from patent_agent.documents import load_public_documents
from patent_agent.errors import DatasetError
from patent_agent.research import run_research
from patent_agent.reporting import render_markdown
from patent_agent.online import run_online, render_online
from patent_agent.online_options import OnlineOptions
from patent_agent.online_store import history, load_report, storage_root
from patent_agent.output import write_reports
from patent_agent.private_workflow import PrivateWorkflow, ApprovalError, private_root
from patent_agent.generation import GenerationError


class ResearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=4000)
    public_query: StrictBool
    request_id: UUID

    @field_validator("query")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("Query required")
        return value.strip()

    @field_validator("public_query")
    @classmethod
    def acknowledged(cls, value):
        if not value:
            raise ValueError("Public or fictional queries only")
        return value


class OnlineInput(ResearchInput):
    sources: list[str] = Field(default_factory=lambda: list(OnlineOptions().sources))
    queries: list[str] = Field(default_factory=list)
    pages: int = Field(default=1, ge=1, le=3)
    page_size: int = Field(default=5, ge=1, le=10)
    date_from: str = ""
    date_to: str = ""
    open_access_only: StrictBool = False
    retriever: Literal["bm25", "embedding"] = "bm25"
    mode: Literal["online", "library"] = "online"

    def options(self):
        values = self.model_dump(exclude={"query", "public_query", "request_id"})
        values['sources'], values['queries'] = tuple(values['sources']), tuple(values['queries'])
        return OnlineOptions(**values)

    @model_validator(mode='after')
    def valid_plan(self):
        self.options().plan(self.query)
        return self


class InventionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invention: str = Field(min_length=1, max_length=4000)

    @field_validator('invention')
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError('Invention required')
        return value.strip()


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[str] = Field(default_factory=lambda: ['europe_pmc', 'europe_pat'])
    queries: list[str] = Field(min_length=1, max_length=3)
    pages: int = Field(default=1, ge=1, le=3)
    page_size: int = Field(default=3, ge=1, le=10)
    date_from: str = ''
    date_to: str = ''
    open_access_only: StrictBool = False
    mode: Literal['online', 'library'] = 'online'

    def options(self):
        return OnlineOptions(**self.model_dump())

    @model_validator(mode='after')
    def valid_options(self):
        self.options()
        return self


class ApprovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_id: UUID
    sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    approved: StrictBool
    request_id: UUID


class JobStatus(BaseModel):
    id: str
    state: Literal["queued", "running", "complete", "failed"]
    stage: Literal["queued", "search", "fetch", "retrieval", "generation", "report", "complete", "failed"]
    elapsed_seconds: float
    error: str | None
    candidate_count: int | None
    passage_count: int | None


@dataclass
class Job:
    id: str
    query: str
    created: float
    mode: str = "offline"
    state: str = "queued"
    stage: str = "queued"
    ended: float | None = None
    error: str | None = None
    report: dict | None = None
    markdown: str | None = None
    options: OnlineOptions | None = None
    draft: dict | None = None


def create_app(data_dir: Path | None = None, frontend_dir: Path | None = None, online_root: Path | None = None, private_workflow=None) -> FastAPI:
    data = data_dir or Path(os.environ.get("PATENT_DATA_DIR", "data/public_patents_v2/pilot"))
    online_root = online_root or storage_root()
    private = private_workflow or PrivateWorkflow()
    jobs: dict[str, Job] = {}
    lock = RLock()
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="patent-research")

    @asynccontextmanager
    async def lifespan(app):
        yield
        executor.shutdown(wait=True, cancel_futures=True)

    app = FastAPI(title="Local Patent Research", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"])

    @app.middleware("http")
    async def local_boundary(request: Request, call_next):
        # No CORS. Reject browser cross-origin requests, including simple form POSTs.
        origin = request.headers.get("origin")
        allowed = {"http://127.0.0.1:5173", "http://localhost:5173",
                   "http://127.0.0.1:8000", "http://localhost:8000"}
        if origin and origin not in allowed:
            return JSONResponse({"detail": "Use the local workbench origin."}, status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site" and not (
            request.method == "GET" and request.url.path == "/" and
            request.headers.get("sec-fetch-mode") == "navigate"
        ):
            return JSONResponse({"detail": "Cross-site requests are disabled."}, status_code=403)
        if request.method == "POST":
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                return JSONResponse({"detail": "JSON required."}, status_code=415)
            # Bound streamed bodies as well as Content-Length before validation.
            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > 20000:
                    return JSONResponse({"detail": "Request too large."}, status_code=413)
            request._body = bytes(body)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Pydantic's default detail includes the submitted input; do not echo it.
        return JSONResponse({"detail": "Enter 1–4,000 characters, confirm public/fictional content, and supply a request UUID."}, status_code=422)

    def status(job):
        return JobStatus(id=job.id, state=job.state, stage=job.stage,
                         elapsed_seconds=round((job.ended or time.monotonic()) - job.created, 2),
                         error=job.error,
                         candidate_count=len(job.report.get("documents", job.report.get("patent_candidates", []))) if job.report else None,
                         passage_count=len(job.report.get("evidence", job.report.get("candidate_passages", []))) if job.report else None)

    def execute(job):
        with lock:
            job.state, job.stage = "running", "retrieval"
        try:
            if job.mode in ("online", "private"):
                def progress(stage):
                    with lock:
                        job.stage = stage
                if job.mode == 'private':
                    report = private.execute(job.draft, progress)
                else:
                    report = run_online(query=job.query, public_query=True, progress=progress,
                                        root=online_root, options=job.options, run_id=job.id)
            else:
                report = run_research(query=job.query, data_dir=data, retriever="bm25",
                                      verification_mode="off", candidate_k=20, top_k=5)
            with lock:
                job.stage = "report"
            markdown = render_online(report) if job.mode in ("online", "private") else render_markdown(report)
            with lock:
                job.report, job.markdown = report, markdown
                job.state, job.stage = "complete", "complete"
                job.ended = time.monotonic()
        except Exception as exc:
            with lock:
                job.error = ("Public corpus unavailable or invalid. Check PATENT_DATA_DIR and restart the API."
                             if isinstance(exc, DatasetError) else
                             "Research failed. Retry the query; if it persists, check the local installation.")
                job.state, job.stage = "failed", "failed"
                job.ended = time.monotonic()

    def get_job(job_id):
        job = jobs.get(str(job_id))
        if not job:
            try:
                try:
                    saved = load_report(str(job_id), online_root)
                except FileNotFoundError:
                    saved = load_report(str(job_id), private.root)
                stamp = time.monotonic()
                return Job(str(job_id), saved["query"], stamp, mode="online", state="complete", stage="complete",
                           ended=stamp, report=saved, markdown=render_online(saved),
                           options=OnlineOptions(**saved["configuration"]) if "configuration" in saved else None)
            except FileNotFoundError:
                receipt = online_root / "requests" / (str(job_id) + ".json")
                if receipt.exists():
                    stamp = time.monotonic()
                    return Job(str(job_id), "", stamp, mode="online", state="failed", stage="failed", ended=stamp,
                               error="Run interrupted or failed before report publication. Saved materials remain; submit a new run.")
            except (ValueError, KeyError, TypeError, OSError):
                raise HTTPException(409, "Saved report failed integrity checks; preserve files for inspection.")
            raise HTTPException(404, "Run unavailable. It may have expired or the server restarted. Start a new research run.")
        return job

    @app.get("/api/health")
    def health():
        try:
            count = len(load_public_documents(data))
        except DatasetError:
            return JSONResponse({"detail": "Public corpus unavailable or invalid. Check PATENT_DATA_DIR."}, status_code=503)
        return {"status": "ready", "document_count": count, "retriever": "bm25",
                "verification_mode": "off", "processing": "local", "persistent_sessions": False}

    def submit(payload: ResearchInput, mode: str):
        with lock:
            key = str(payload.request_id)
            options = payload.options() if isinstance(payload, OnlineInput) else None
            receipt_path = online_root / "requests" / (key + ".json")
            if key not in jobs and not receipt_path.exists() and (online_root / "runs" / key / "report.json").exists():
                raise HTTPException(409, "Request ID already belongs to a saved report; choose a new request ID.")
            if key not in jobs and receipt_path.exists():
                try:
                    old = json.loads(receipt_path.read_text())
                except (OSError, ValueError):
                    raise HTTPException(409, "Saved request is unreadable; use a new request ID.")
                if old != payload.model_dump(mode="json"):
                    raise HTTPException(409, "Request ID already belongs to another request.")
                return status(get_job(key))
            if key in jobs:
                if jobs[key].query != payload.query or jobs[key].mode != mode or jobs[key].options != options:
                    raise HTTPException(409, "Request ID already belongs to another query.")
                return status(jobs[key])
            if sum(j.state in ("queued", "running") for j in jobs.values()) >= 4:
                raise HTTPException(503, "Research queue is full. Wait for a run to finish and retry.")
            if len(jobs) >= 32:
                oldest = next(k for k, j in jobs.items() if j.state in ("complete", "failed"))
                del jobs[oldest]
            job = Job(key, payload.query, time.monotonic(), mode=mode, options=options)
            if mode == "online":
                write_reports([(receipt_path, json.dumps(payload.model_dump(mode="json")))], root=online_root)
            jobs[key] = job
            executor.submit(execute, job)
            return status(job)

    @app.post("/api/research", response_model=JobStatus, status_code=202)
    def research(payload: ResearchInput):
        return submit(payload, "offline")

    @app.post("/api/online", response_model=JobStatus, status_code=202)
    def online_research(payload: OnlineInput):
        return submit(payload, "online")

    @app.post('/api/inventions')
    def create_invention(payload: InventionInput):
        try:
            return private.create(payload.invention)
        except GenerationError:
            raise HTTPException(503, 'Trusted generation unavailable. Check private storage approval, SSH tunnel and generation configuration.') from None
        except Exception:
            raise HTTPException(503, 'Local preparation failed; no external search was sent.') from None

    @app.post('/api/inventions/{draft_id}/review')
    def review_invention(draft_id: UUID, payload: ReviewInput):
        try:
            return private.review(str(draft_id), payload.options())
        except (ValueError, OSError, KeyError):
            raise HTTPException(409, 'Draft unavailable or invalid review. Prepare and review again.') from None

    @app.post('/api/inventions/{draft_id}/run', response_model=JobStatus, status_code=202)
    def run_invention(draft_id: UUID, payload: ApprovalInput):
        with lock:
            key = str(payload.request_id)
            if key in jobs or (private.root / 'runs' / key).exists() or (online_root / 'runs' / key).exists():
                raise HTTPException(409, 'Run already exists; reopen it. No automatic resend.')
            if sum(j.state in ('queued', 'running') for j in jobs.values()) >= 4:
                raise HTTPException(503, 'Research queue is full.')
            try:
                draft = private.reserve(str(draft_id), str(payload.review_id), payload.sha256, payload.approved, key)
            except GenerationError:
                raise HTTPException(503, 'Trusted generation unavailable; no external search sent.') from None
            except (ValueError, OSError, KeyError):
                raise HTTPException(409, 'Approval missing, stale or already used. Review again or reopen the existing run.') from None
            job = Job(key, '', time.monotonic(), mode='private', draft=draft)
            jobs[key] = job
            executor.submit(execute, job)
            return status(job)

    @app.get("/api/online/history")
    def online_history():
        result = history(online_root)
        with lock:
            for row in result['runs']:
                if row['id'] in jobs:
                    row['state'] = jobs[row['id']].state
        return result

    @app.get("/api/research/{job_id}/status", response_model=JobStatus)
    def job_status(job_id: UUID):
        with lock:
            return status(get_job(job_id))

    @app.get("/api/research/{job_id}/report")
    def report(job_id: UUID, format: Literal["json", "markdown"] = "json"):
        with lock:
            job = get_job(job_id)
            if job.state != "complete":
                raise HTTPException(409, "Report is available only after successful completion.")
            if format == "markdown":
                return Response(job.markdown, media_type="text/markdown",
                                headers={"Content-Disposition": f'attachment; filename="research-{job.id}.md"'})
            return JSONResponse(job.report, headers={"Content-Disposition": f'attachment; filename="research-{job.id}.json"'})

    @app.get("/api/research/{job_id}/candidates")
    def candidates(job_id: UUID):
        with lock:
            job = get_job(job_id)
            if job.state != "complete":
                raise HTTPException(409, "Candidates are available after successful completion.")
            if job.mode in ("online", "private"):
                return {"documents": job.report["documents"], "evidence": job.report["evidence"],
                        "generation": job.report['generation']}
            return {"patent_candidates": job.report["patent_candidates"],
                    "candidate_passages": job.report["candidate_passages"]}

    # Optional same-origin production serving, after all API routes.
    @app.get("/api/{unknown:path}")
    def unknown_api(unknown: str):
        raise HTTPException(404, "API route not found.")

    static = frontend_dir or Path("frontend/dist")
    if static.is_dir():
        app.mount("/", StaticFiles(directory=static, html=True), name="workbench")
    return app


app = create_app()

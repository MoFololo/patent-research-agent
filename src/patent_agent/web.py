"""Loopback workbench: unchanged offline research plus opt-in public online jobs.

One worker; job lookup is ephemeral, while online material/report snapshots persist.
No query, document, prompt or credential logging.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
from contextlib import nullcontext
import hashlib
import os
import json
import re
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
from patent_agent.embedding_client import EmbeddingClient, EmbeddingClientError
from patent_agent.errors import DatasetError
from patent_agent.research import run_research
from patent_agent.reporting import render_markdown
from patent_agent.online import run_online, render_online
from patent_agent.online_options import OnlineOptions
from patent_agent.online_store import history, load_report, storage_root
from patent_agent.output import write_reports
from patent_agent.private_workflow import PrivateWorkflow, ApprovalError, private_root
from patent_agent.generation import GenerationError, GenerationClient
from patent_agent.task_control import TaskControl, TaskJournal, TaskStopped, now, TERMINAL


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
    sources: list[str] = Field(default_factory=lambda: ['openai_web', 'europe_pat', 'crossref'])
    queries: list[str] = Field(min_length=1, max_length=3)
    pages: int = Field(default=1, ge=1, le=3)
    page_size: int = Field(default=5, ge=1, le=10)
    retriever: Literal['embedding', 'bm25'] = 'embedding'
    date_from: str = ''
    date_to: str = ''
    open_access_only: StrictBool = False
    mode: Literal['online', 'library'] = 'online'

    def options(self):
        return OnlineOptions(**self.model_dump(), fetch_originals=self.mode == 'online', fallback_lookups=self.mode == 'online')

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
    state: Literal["queued", "running", "cancelling", "cancelled", "interrupted", "complete", "failed"]
    stage: Literal["queued", "search", "fetch", "retrieval", "generation", "report", "complete", "failed", "cancelled", "interrupted"]
    elapsed_seconds: float
    error: str | None
    in_flight: str | None = None
    checkpoint: bool = False
    external_requests: int = 0
    model_requests: int = 0
    created_at: str | None = None
    parent_run_id: str | None = None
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
    control: TaskControl | None = None
    saved: dict | None = None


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
        for job in jobs.values():
            if job.control and job.state not in TERMINAL:
                job.control.cancelled.set()
        executor.shutdown(wait=True, cancel_futures=True)

    app = FastAPI(title="Local Patent Research", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"])

    @app.middleware("http")
    async def local_boundary(request: Request, call_next):
        # No CORS. Reject browser cross-origin requests, including simple form POSTs.
        origin = request.headers.get("origin")
        port = os.environ.get("PATENT_APP_PORT", "8000")
        allowed = {"http://127.0.0.1:5173", "http://localhost:5173",
                   f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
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
        elapsed = (job.ended or time.monotonic()) - job.created
        if job.control:
            from datetime import datetime
            row = job.control.row
            end = row.get('updated_at') if job.state in TERMINAL else now()
            elapsed = max(0, (datetime.fromisoformat(end) - datetime.fromisoformat(row['created_at'])).total_seconds())
        return JobStatus(id=job.id, state=job.state, stage=job.stage,
                         elapsed_seconds=round(elapsed, 2),
                         error=job.error,
                         in_flight=job.control.row.get("in_flight") if job.control else None,
                         checkpoint=bool(job.control and job.control.row.get("checkpoint")),
                         external_requests=job.control.row.get("external_requests", 0) if job.control else 0,
                         model_requests=job.control.row.get("model_requests", 0) if job.control else 0,
                         created_at=job.control.row.get("created_at") if job.control else (job.report or {}).get("created_at"),
                         parent_run_id=(job.control.row.get("parent_run_id") if job.control else (job.report or {}).get("parent_run_id")),
                         candidate_count=len(job.report.get("documents", job.report.get("patent_candidates", []))) if job.report else None,
                         passage_count=len(job.report.get("evidence", job.report.get("candidate_passages", []))) if job.report else None)

    def attach_control(job, **extra):
        root = private.root if job.mode == 'private' else online_root
        row = {'id': job.id, 'mode': job.mode, 'state': 'queued', 'stage': 'queued',
               'created_at': now(), 'updated_at': now(), 'in_flight': None,
               'checkpoint': False, 'parent_run_id': None, **extra}
        # Web search plus original downloads need longer than a metadata-only run.
        job.control = TaskControl(TaskJournal(root), row, timeout=1800 if job.mode == 'private' else 600)
        job.control.update()

    def execute(job):
        control = job.control
        try:
            with control.bind() if control else nullcontext():
                def progress(stage):
                    if control:
                        control.check()
                    with lock:
                        job.state, job.stage = 'running', stage
                        if control:
                            control.update(state=job.state, stage=stage)
                progress('retrieval')
                if job.saved is not None:
                    if job.mode == 'private':
                        report = private.regenerate(job.saved, job.id, progress)
                    else:
                        from patent_agent.online import regenerate_report
                        report = regenerate_report(job.saved, root=online_root, run_id=job.id, progress=progress)
                elif job.mode == 'private':
                    report = private.execute(job.draft, progress)
                elif job.mode == 'online':
                    report = run_online(query=job.query, public_query=True, progress=progress,
                                        root=online_root, options=job.options, run_id=job.id)
                else:
                    report = run_research(query=job.query, data_dir=data, retriever='bm25',
                                          verification_mode='off', candidate_k=20, top_k=5)
                    progress('report')
                # Publication is the commit point: late cancellation cannot revoke a
                # completed immutable report. Never mark published output cancelled.
                markdown = render_online(report) if job.mode in ('online', 'private') else render_markdown(report)
                with lock:
                    job.report, job.markdown = report, markdown
                    job.state, job.stage, job.ended = 'complete', 'complete', time.monotonic()
                    job.error = None
                    if control:
                        control.update(state='complete', stage='complete', in_flight=None, error=None)
        except Exception as exc:
            with lock:
                stopped = isinstance(exc, TaskStopped)
                job.error = (str(exc) if stopped else
                             'Public corpus unavailable. Check PATENT_DATA_DIR.' if isinstance(exc, DatasetError) else
                             'Research stopped. Reopen saved evidence and retry generation; external search needs a new reviewed approval.')
                job.state = 'cancelled' if stopped and control.cancelled.is_set() else 'failed'
                job.stage, job.ended = job.state, time.monotonic()
                if control:
                    control.update(state=job.state, stage=job.stage, error=job.error, in_flight=None)

    def checkpoint_report(job):
        if job.report is not None:
            return job.report
        if job.control:
            path = job.control.journal.root / 'checkpoints' / (job.id + '.json')
            try:
                from patent_agent.online_store import validate_documents
                value = json.loads(path.read_text())
                if value.get('run_id') != job.id:
                    raise ValueError('Checkpoint identity mismatch')
                validate_documents(value['documents'])
                docs = {d['document_id']: d for d in value['documents']}
                for e in value['evidence']:
                    d = docs[e['document_id']]
                    if d['content_hash'] != e['content_hash'] or d['text'][e['source_start']:e['source_end']] != e['excerpt']:
                        raise ValueError('Invalid checkpoint evidence')
                return value
            except FileNotFoundError:
                return None
        return None

    def get_job(job_id):
        job = jobs.get(str(job_id))
        if not job:
            try:
                mode = "online"
                try:
                    saved = load_report(str(job_id), online_root)
                except FileNotFoundError:
                    saved = load_report(str(job_id), private.root)
                    mode = "private"
                stamp = time.monotonic()
                journal = TaskJournal(private.root if mode == 'private' else online_root)
                control = None
                try:
                    row = journal.read(job_id)
                    # A published immutable report is the durable commit point.
                    # A crash before the final journal write must not hide it.
                    if row['state'] != 'complete':
                        row.update(state='complete', stage='complete', in_flight=None, error=None)
                        journal.save(row)
                    control = TaskControl(journal, row)
                except FileNotFoundError:
                    pass
                return Job(str(job_id), saved["query"], stamp, mode=mode, state="complete", stage="complete",
                           ended=stamp, report=saved, markdown=render_online(saved), control=control,
                           options=OnlineOptions(**saved["configuration"]) if "configuration" in saved else None)
            except FileNotFoundError:
                for root in (private.root, online_root):
                    journal = TaskJournal(root)
                    try:
                        row = journal.read(job_id)
                    except FileNotFoundError:
                        continue
                    if row['state'] not in TERMINAL:
                        row.update(state='interrupted', stage='interrupted', in_flight=None,
                                   error='Application restarted. No requests were resent. A remote request may have completed; retry generation from saved evidence only.')
                        journal.save(row)
                    stamp = time.monotonic()
                    job = Job(str(job_id), '', stamp, mode=row['mode'], state=row['state'], stage=row['stage'],
                              ended=stamp, error=row.get('error'), control=TaskControl(journal, row))
                    return job
                receipt = online_root / "requests" / (str(job_id) + ".json")
                if receipt.exists():
                    stamp = time.monotonic()
                    return Job(str(job_id), "", stamp, mode="online", state="failed", stage="failed", ended=stamp,
                               error="Run interrupted or failed before report publication. Saved materials remain; submit a new run.")
            except (ValueError, KeyError, TypeError, OSError, GenerationError):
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
                "verification_mode": "off", "processing": "local", "persistent_sessions": True, "application": "patent-research-agent"}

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
            if sum(j.state in ("queued", "running", "cancelling") for j in jobs.values()) >= 4:
                raise HTTPException(503, "Research queue is full. Wait for a run to finish and retry.")
            if len(jobs) >= 32:
                oldest = next(k for k, j in jobs.items() if j.state in TERMINAL)
                del jobs[oldest]
            job = Job(key, payload.query, time.monotonic(), mode=mode, options=options)
            if mode == "online":
                write_reports([(receipt_path, json.dumps(payload.model_dump(mode="json")))], root=online_root)
            attach_control(job)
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
            if key in jobs or TaskJournal(private.root).path(key).exists() or (private.root / 'runs' / key).exists():
                old = private.read(str(draft_id))
                approved = old.get('approved_review', {})
                if old.get('run_id') == key and approved.get('id') == str(payload.review_id) and approved.get('sha256') == payload.sha256 and payload.approved is True:
                    return status(get_job(key))
                raise HTTPException(409, 'Run ID belongs to another submission; no resend.')
            if (online_root / 'runs' / key).exists():
                raise HTTPException(409, 'Run ID already exists.')
            if sum(j.state in ('queued', 'running', 'cancelling') for j in jobs.values()) >= 4:
                raise HTTPException(503, 'Research queue is full.')
            try:
                draft = private.reserve(str(draft_id), str(payload.review_id), payload.sha256, payload.approved, key)
            except GenerationError:
                raise HTTPException(503, 'Trusted generation unavailable; no external search sent.') from None
            except (ValueError, OSError, KeyError):
                raise HTTPException(409, 'Approval missing, stale or already used. Review again or reopen the existing run.') from None
            job = Job(key, '', time.monotonic(), mode='private', draft=draft)
            attach_control(job, draft_id=str(draft_id))
            jobs[key] = job
            executor.submit(execute, job)
            return status(job)

    def embedding_state():
        url, model = os.getenv('PATENT_EMBEDDING_URL'), os.getenv('PATENT_EMBEDDING_MODEL')
        if not url or not model:
            return 'missing PATENT_EMBEDDING_URL / PATENT_EMBEDDING_MODEL'
        try:
            EmbeddingClient(base_url=url, model=model, timeout_seconds=5, max_retries=0).health_check()
            return 'ready'
        except (EmbeddingClientError, ValueError):
            return 'unavailable; check the embedding service and tunnel'

    @app.get('/api/runtime')
    def runtime():
        """Readiness of everything the private invention flow needs, with a fix for each gap."""
        tunnel_fix = 'Run bash scripts/gpu.sh status, then bash scripts/gpu.sh connect or start.'
        services = []
        missing = [name for name in ('PATENT_PRIVATE_ENABLED', 'PATENT_GENERATION_TRUSTED') if os.getenv(name) != '1']
        services.append({'key': 'approval', 'name': 'Private mode approved', 'state': 'missing' if missing else 'ready',
                         'detail': ('Not enabled: ' + ', '.join(missing)) if missing else 'Local storage and model server approved for private text',
                         'fix': 'Add ' + ', '.join(n + '=1' for n in missing) + ' to .env.local after approving them, then restart the app.' if missing else ''})
        state, model, message = 'blocked', os.getenv('PATENT_GENERATION_MODEL', ''), ''
        try:
            client = private.client()
            client.health_check()
            state, model = 'ready', client.model
            message = 'Model discovery reachable through configured loopback service; chat verified only by actual generation.'
        except GenerationError as exc:
            message = 'Set ' + ', '.join(missing) + '=1 only for approved storage/server.' if missing else str(exc)
        if not missing:
            configured = os.getenv('PATENT_GENERATION_URL') and os.getenv('PATENT_GENERATION_MODEL')
            services.append({'key': 'generation', 'name': 'Local generation model', 'state': 'ready' if state == 'ready' else ('missing' if not configured else 'down'),
                             'detail': f"{model} via {os.getenv('PATENT_GENERATION_URL', '')}" if state == 'ready' else message,
                             'fix': '' if state == 'ready' else ('Set PATENT_GENERATION_URL and PATENT_GENERATION_MODEL in .env.local.' if not configured else tunnel_fix)})
        embedding = embedding_state()
        services.append({'key': 'embedding', 'name': 'Embedding model (evidence filtering)', 'state': 'ready' if embedding == 'ready' else ('missing' if embedding.startswith('missing') else 'down'),
                         'detail': f"{os.getenv('PATENT_EMBEDDING_MODEL')} via {os.getenv('PATENT_EMBEDDING_URL')}" if embedding == 'ready' else embedding,
                         'fix': '' if embedding == 'ready' else ('Set PATENT_EMBEDDING_URL and PATENT_EMBEDDING_MODEL in .env.local.' if embedding.startswith('missing') else tunnel_fix)})
        web = bool(os.getenv('OPENAI_API_KEY', '').strip())
        services.append({'key': 'web_search', 'name': 'OpenAI web search (optional source)', 'state': 'ready' if web else 'missing',
                         'detail': 'API key configured' if web else 'No OPENAI_API_KEY; untick OpenAI Web Search or add the key',
                         'fix': '' if web else 'Add OPENAI_API_KEY to .env.local and restart the app.'})
        extras = {'web_search': 'configured' if web else 'missing OPENAI_API_KEY', 'embedding': embedding, 'services': services}
        if state == 'ready':
            return {**extras, 'state': 'ready', 'model': model, 'message': message}
        return {**extras, 'state': 'blocked', 'model': model, 'message': message,
                'action': tunnel_fix + ' For a full check: bash scripts/doctor.sh.'}

    @app.get('/api/inventions/history')
    def private_history():
        result = history(private.root)
        # A private report's query field holds only the approved outbound queries, never the invention.
        rows = {row['id']: {**row, 'label': row.get('query', '')} for row in result['runs']}
        for row in TaskJournal(private.root).rows():
            job = get_job(row['id'])
            rows[row['id']] = {**rows.get(row['id'], {}), **status(job).model_dump(),
                               'updated_at': row.get('updated_at'), 'query': 'Private invention'}
        for row in rows.values():
            row['query'] = 'Private invention'
        return {'runs': sorted(rows.values(), key=lambda r: r.get('created_at') or '', reverse=True), 'unreadable': result['unreadable']}

    @app.post('/api/research/{job_id}/cancel', response_model=JobStatus)
    def cancel(job_id: UUID):
        with lock:
            job = get_job(job_id)
            if job.state in TERMINAL:
                return status(job)
            if not job.control:
                raise HTTPException(409, 'This legacy task cannot be cancelled.')
            job.control.cancelled.set()
            job.state = 'cancelling'
            job.error = 'Cancellation requested. Already issued HTTP/model calls may still execute; subsequent requests/stages will be blocked.'
            job.control.update(state='cancelling', error=job.error)
            return status(job)

    @app.post('/api/research/{job_id}/regenerate', response_model=JobStatus, status_code=202)
    def regenerate(job_id: UUID, payload: dict):
        if set(payload) != {'request_id'}:
            raise HTTPException(422, 'Only request_id is accepted; saved evidence and recipients cannot be replaced.')
        try:
            key = str(UUID(str(payload['request_id'])))
        except ValueError:
            raise HTTPException(422, 'A request UUID is required.') from None
        with lock:
            parent = get_job(job_id)
            if parent.mode not in ('private', 'online') or parent.state not in TERMINAL:
                raise HTTPException(409, 'Wait for the task to stop before regenerating saved evidence.')
            root = private.root if parent.mode == 'private' else online_root
            if key in jobs or TaskJournal(root).path(key).exists():
                existing = get_job(key)
                if existing.control and existing.control.row.get('parent_run_id') == str(job_id):
                    return status(existing)
                if (existing.report or {}).get('parent_run_id') == str(job_id):
                    return status(existing)
                raise HTTPException(409, 'Request ID already used.')
            if (private.root / 'runs' / key).exists() or (online_root / 'runs' / key).exists():
                raise HTTPException(409, 'Report ID already used.')
            # One regeneration per parent at a time, including clients with new UUIDs.
            if any(j.control and j.control.row.get('parent_run_id') == str(job_id) and j.state not in TERMINAL for j in jobs.values()):
                raise HTTPException(409, 'A regeneration of this version is already running; reopen it.')
            saved = checkpoint_report(parent)
            recoverable = saved and (saved.get('evidence') or any(d['content_scope'] != 'metadata' for d in saved.get('documents', [])))
            if not recoverable:
                raise HTTPException(409, 'No saved substantive evidence. Start a new draft and explicitly approve a new search.')
            if sum(j.state not in TERMINAL for j in jobs.values()) >= 4:
                raise HTTPException(503, 'Research queue is full.')
            job = Job(key, '', time.monotonic(), mode=parent.mode, saved=saved)
            attach_control(job, parent_run_id=str(job_id))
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
        rows = {row['id']: row for row in result['runs']}
        for row in TaskJournal(online_root).rows():
            if row['mode'] != 'online':
                continue
            job = get_job(row['id'])
            rows[row['id']] = {**rows.get(row['id'], {}), **status(job).model_dump()}
        result['runs'] = sorted(rows.values(), key=lambda r: r.get('created_at') or '', reverse=True)
        return result

    @app.get("/api/research/{job_id}/status", response_model=JobStatus)
    def job_status(job_id: UUID):
        with lock:
            return status(get_job(job_id))

    @app.get("/api/research/{job_id}/report")
    def report(job_id: UUID, format: Literal["json", "markdown"] = "json"):
        with lock:
            job = get_job(job_id)
            if job.state not in TERMINAL:
                raise HTTPException(409, "Report is available after the task stops.")
            saved = checkpoint_report(job)
            if saved is None:
                raise HTTPException(409, "No saved report or evidence checkpoint yet.")
            if job.report is None:
                job.markdown = render_online(saved)
            if format == "markdown":
                return Response(job.markdown, media_type="text/markdown",
                                headers={"Content-Disposition": f'attachment; filename="research-{job.id}.md"'})
            return JSONResponse(saved, headers={"Content-Disposition": f'attachment; filename="research-{job.id}.json"'})

    @app.get("/api/research/{job_id}/files/{sha256}")
    def original_file(job_id: UUID, sha256: str, inline: bool = False):
        with lock:
            job = get_job(job_id)
            saved = checkpoint_report(job)
        # Only files recorded by this task are reachable, and only while intact.
        row = next((d for d in (saved or {}).get('documents', []) if (d.get('original') or {}).get('sha256') == sha256), None)
        if row is None:
            raise HTTPException(404, 'No saved original file for this task.')
        root = private.root if job.mode == 'private' else online_root
        try:
            data = (root / 'files' / (sha256 + '.pdf')).read_bytes()
        except OSError:
            raise HTTPException(404, 'Saved original file is missing; open the source link instead.') from None
        if hashlib.sha256(data).hexdigest() != sha256:
            raise HTTPException(409, 'Saved original file failed its integrity check.')
        name = re.sub(r'[^A-Za-z0-9]+', '-', row['title']).strip('-')[:80] or 'document'
        return Response(data, media_type='application/pdf', headers={
            'Content-Disposition': f'{"inline" if inline else "attachment"}; filename="{name}-{sha256[:8]}.pdf"'})

    @app.get("/api/research/{job_id}/candidates")
    def candidates(job_id: UUID):
        with lock:
            job = get_job(job_id)
            saved = checkpoint_report(job)
            if saved is None:
                raise HTTPException(409, "No saved evidence yet.")
            if job.mode in ("online", "private"):
                return {"documents": saved["documents"], "evidence": saved["evidence"],
                        "generation": saved["generation"], "searches": saved["searches"],
                        "retrieval": saved.get("retrieval", {}),
                        "features": (saved.get("private_context") or {}).get("features", []),
                        "feature_coverage": (saved.get("private_context") or {}).get("feature_coverage", []),
                        "support_check": {k: v for k, v in ((saved.get("private_context") or {}).get("support_check") or {}).items() if k in ("status", "counts", "message")}}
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

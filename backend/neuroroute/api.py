import asyncio
import hashlib
import secrets
from time import monotonic
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from neuroroute.admission import WindowLimiter
from neuroroute.analytics import summary
from neuroroute.config import Settings
from neuroroute.contracts import InferenceRequest, Selection
from neuroroute.db import Chunk, Document, Event, Run, User, session_factory
from neuroroute.planning import CandidatePlanner, PolicyError, default_registry
from neuroroute.reports import PUBLICATIONS, archived_file
from neuroroute.retrieval import DocumentNotFound, parse_document
from neuroroute.service import InferenceService
from neuroroute.streaming import stream_run


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    sessions = session_factory(settings.database_url)
    service = InferenceService(
        sessions,
        CandidatePlanner(default_registry()),
        use_latency_history=settings.routing_latency_feedback,
    )
    app = FastAPI(
        title="NeuroRoute",
        version="0.2.0",
        description="Local deterministic routing slice. No live model claims.",
    )
    app.state.sessions, app.state.service = sessions, service
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.cors_origin],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization"],
    )
    limits = WindowLimiter()

    @app.middleware("http")
    async def size_and_rate(request: Request, call_next: Any) -> Any:
        if request.url.path.startswith("/api/"):
            peer = request.client.host if request.client else "unknown"
            retry = limits.retry_after(peer, monotonic())
            if retry:
                return JSONResponse(
                    {"detail": "Rate limit exceeded"},
                    status_code=429,
                    headers={"Retry-After": str(retry)},
                )
        if request.method == "POST":
            # Buffer bounded input before passing to parsers, including chunked requests.
            body = bytearray()
            async for part in request.stream():
                if len(part) > 2_100_000 - len(body):
                    return JSONResponse({"detail": "Request body too large"}, status_code=413)
                body.extend(part)
            request._body = bytes(body)
        return await call_next(request)

    async def owner(request: Request) -> str:
        if settings.api_token:
            supplied = request.headers.get("Authorization", "")
            if not secrets.compare_digest(
                supplied.encode(), ("Bearer " + settings.api_token).encode()
            ):
                raise HTTPException(401, "Bearer token required")
            identity = hashlib.sha256(settings.api_token.encode()).hexdigest()[:32]
        else:
            identity = "local-development-user"
        with sessions() as session:
            if session.get(User, identity) is None:
                session.add(User(id=identity))
                try:
                    session.commit()
                except IntegrityError:  # Another first request created the same identity.
                    session.rollback()
                    if session.get(User, identity) is None:
                        raise
        return identity

    Owner = Annotated[str, Depends(owner)]

    @app.exception_handler(PolicyError)
    async def policy_error(request: Request, exc: PolicyError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(DocumentNotFound)
    async def document_missing(request: Request, exc: DocumentNotFound) -> JSONResponse:
        return JSONResponse({"detail": "Document not found or unauthorized"}, status_code=404)

    @app.exception_handler(SQLAlchemyError)
    async def db_unavailable(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        return JSONResponse({"detail": "Persistence unavailable"}, status_code=503)

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "execution_mode": "local-deterministic",
            "auth_mode": "bearer" if settings.api_token else "local-development",
            "audio_available": False,
            "vision_available": False,
        }

    @app.get("/ready")
    async def ready() -> dict[str, str]:
        try:
            with sessions() as session:
                session.execute(text("SELECT id FROM users LIMIT 1"))
            return {"status": "ready"}
        except SQLAlchemyError:
            raise HTTPException(503, "Database unavailable or migrations required") from None

    @app.post("/api/v1/plans/preview")
    async def plans(request: InferenceRequest, identity: Owner) -> Selection:
        return service.preview(request, identity)

    @app.post("/api/v1/inference")
    async def inference(request: InferenceRequest, identity: Owner) -> Any:
        return await service.run(request, identity)

    @app.post("/api/v1/inference/stream")
    async def stream(request: InferenceRequest, identity: Owner) -> StreamingResponse:
        prepared = service.prepare(request, identity)
        return StreamingResponse(
            stream_run(prepared.id, lambda sink: service.run_prepared(prepared, sink)),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    def get_run(run_id: str, identity: str) -> Run:
        with sessions() as session:
            run = session.get(Run, run_id)
            if run is None or run.owner_id != identity:
                raise HTTPException(404, "Run not found")
            return run

    @app.get("/api/v1/runs/{run_id}")
    async def run(run_id: str, identity: Owner) -> Any:
        record = get_run(run_id, identity)
        with sessions() as session:
            events = session.scalars(
                select(Event).where(Event.run_id == run_id).order_by(Event.seq)
            )
            return {
                "run_id": run_id,
                "status": record.status,
                "result": record.result,
                "events": [e.payload for e in events],
            }

    @app.get("/api/v1/runs/{run_id}/graph")
    async def graph(run_id: str, identity: Owner) -> Any:
        record = get_run(run_id, identity)
        return {"plans": record.result.get("plans", []), "traces": record.result.get("traces", [])}

    @app.post("/api/v1/documents")
    async def documents(identity: Owner, file: Annotated[UploadFile, File()]) -> Any:
        data = await file.read(2_000_001)
        try:
            content = await asyncio.to_thread(parse_document, data, file.content_type or "")
        except Exception:
            raise HTTPException(422, "Invalid, unsupported or oversized document") from None
        finally:
            await file.close()
        with sessions() as session:
            document = Document(
                owner_id=identity,
                filename=(file.filename or "document")[:255],
                mime=file.content_type or "",
            )
            session.add(document)
            session.flush()
            for position, offset in enumerate(range(0, len(content), 700)):
                session.add(
                    Chunk(
                        document_id=document.id,
                        position=position,
                        text=content[offset : offset + 800],
                    )
                )
            session.commit()
            return {"document_id": document.id, "filename": document.filename}

    @app.get("/api/v1/analytics/summary")
    async def analytics(identity: Owner) -> Any:
        with sessions() as session:
            return summary(session, identity)

    @app.get("/api/v1/benchmarks")
    async def publications(identity: Owner) -> list[dict[str, Any]]:
        return [
            {"id": key, "title": title, "formats": formats}
            for key, (title, formats) in PUBLICATIONS.items()
        ]

    @app.get("/api/v1/benchmarks/{benchmark_id}")
    async def report(
        benchmark_id: str, identity: Owner, format: Literal["json", "csv"] = "json"
    ) -> FileResponse:
        return archived_file(benchmark_id, format)

    return app


app = create_app()

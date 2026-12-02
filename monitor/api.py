"""FastAPI entry point and application lifecycle."""

import asyncio
from contextlib import asynccontextmanager, suppress
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException, Query
import sqlite3

from .config import Settings, load_settings
from .models import StatusResponse
from .storage import SQLiteStorage
from .worker import run_worker


def create_app(settings: Settings | None = None, *, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """Factory; injectable settings and transport keep tests offline."""
    settings = settings if settings is not None else load_settings()
    storage = SQLiteStorage(settings.database_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await asyncio.to_thread(storage.initialize)
        async with httpx.AsyncClient(
            timeout=settings.timeout_seconds,
            limits=httpx.Limits(max_connections=settings.max_concurrency, max_keepalive_connections=settings.max_concurrency),
            transport=transport,
            trust_env=False,
        ) as client:
            task = asyncio.create_task(run_worker(settings, client, storage), name="url-monitor")
            try:
                yield
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(title="URL Monitor", version="1.0.0", lifespan=lifespan)

    @app.get("/status", response_model=StatusResponse)
    async def status(limit: Annotated[int, Query(ge=1, le=100, description="Checks per configured URL")] = 5) -> StatusResponse:
        """Get recent stored checks. Does not trigger outgoing HTTP requests."""
        try:
            targets = await asyncio.to_thread(storage.recent, settings.urls, limit)
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail="Check history temporarily unavailable") from exc
        return StatusResponse(targets=targets)

    return app

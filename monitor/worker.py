"""Run non-overlapping polling rounds with bounded HTTP concurrency."""

import asyncio
import logging
import sqlite3
import time

import httpx

from .checker import check_url
from .config import Settings
from .storage import SQLiteStorage

logger = logging.getLogger(__name__)


async def run_round(settings: Settings, client: httpx.AsyncClient, storage: SQLiteStorage) -> None:
    semaphore = asyncio.Semaphore(settings.max_concurrency)

    async def check_one(url: str):
        async with semaphore:
            return await check_url(client, url, settings.timeout_seconds)

    # TaskGroup cancels siblings if an unexpected programming error occurs.
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(check_one(url)) for url in settings.urls]
    results = [task.result() for task in tasks]
    await asyncio.to_thread(storage.save_batch, results)
    logger.info("Round stored: %d checks, %d transport failures", len(results), sum(r.error is not None for r in results))


async def run_worker(settings: Settings, client: httpx.AsyncClient, storage: SQLiteStorage) -> None:
    """Start immediately; aim for interval_seconds between starts, without overlap."""
    while True:
        started = time.monotonic()
        try:
            await run_round(settings, client, storage)
        except sqlite3.Error:
            logger.exception("Could not save polling round; will retry next round")
        # An overrun starts the next round immediately, with no backlog of ticks.
        await asyncio.sleep(max(0.0, settings.interval_seconds - (time.monotonic() - started)))

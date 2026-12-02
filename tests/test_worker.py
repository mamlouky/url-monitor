import asyncio
from contextlib import suppress

import httpx

from monitor.config import Settings
from monitor.storage import SQLiteStorage
from monitor.worker import run_round, run_worker


def test_round_bounds_concurrency_and_stores_failures(tmp_path):
    settings = Settings(tuple(f"https://target{i}.test" for i in range(5)), max_concurrency=2, database_path=tmp_path / "checks.db")
    storage = SQLiteStorage(settings.database_path)
    storage.initialize()
    active = peak = 0

    async def handler(request):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.01)
            if request.url.host == "target0.test":
                raise httpx.ConnectError("simulated", request=request)
            return httpx.Response(200)
        finally:
            active -= 1

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await run_round(settings, client, storage)

    asyncio.run(scenario())
    targets = storage.recent(settings.urls, 5)
    assert peak == 2
    assert all(len(t.checks) == 1 for t in targets)
    assert targets[0].checks[0].error == "network_error"
    assert all(t.checks[0].status_code == 200 for t in targets[1:])


def test_worker_runs_multiple_non_overlapping_rounds(tmp_path):
    settings = Settings(("https://target.test",), interval_seconds=0.01, database_path=tmp_path / "checks.db")
    storage = SQLiteStorage(settings.database_path)
    storage.initialize()
    active = peak = 0

    async def handler(request):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.02)  # Longer than interval, forces an overrun.
            return httpx.Response(200)
        finally:
            active -= 1

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            task = asyncio.create_task(run_worker(settings, client, storage))
            try:
                async with asyncio.timeout(3):
                    while len((await asyncio.to_thread(storage.recent, settings.urls, 10))[0].checks) < 2:
                        await asyncio.sleep(0.01)
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    asyncio.run(scenario())
    assert peak == 1

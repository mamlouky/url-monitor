"""Measure HTTP availability without downloading response bodies."""

import asyncio
import time
from datetime import datetime, timezone

import httpx

from .models import CheckResult, ErrorKind


async def check_url(client: httpx.AsyncClient, url: str, timeout_seconds: float) -> CheckResult:
    """Measure elapsed time to response headers, or to failure, in milliseconds."""
    started = time.perf_counter()
    status_code: int | None = None
    error: ErrorKind | None = None
    try:
        # HTTPX phase timeouts alone do not guarantee a total time limit.
        async with asyncio.timeout(timeout_seconds):
            async with client.stream("GET", url, follow_redirects=False) as response:
                elapsed_ms = (time.perf_counter() - started) * 1_000
                status_code = response.status_code
    except (TimeoutError, httpx.TimeoutException):
        error = "timeout"
    except httpx.RequestError:
        error = "network_error"

    if error is not None:
        status_code = None
        elapsed_ms = (time.perf_counter() - started) * 1_000

    return CheckResult(
        url=url,
        status_code=status_code,
        response_time_ms=round(elapsed_ms, 3),
        checked_at=datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        error=error,
    )

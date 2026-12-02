import asyncio
from datetime import datetime

import httpx
import pytest

from monitor.checker import check_url

URL = "https://example.test"


@pytest.mark.parametrize("code", [200, 302, 404, 503])
def test_records_http_status_without_following_redirects(code):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(code, headers={"Location": "https://elsewhere.test"})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await check_url(client, URL, 1)
        assert result.status_code == code
        assert result.error is None
        assert result.response_time_ms >= 0
        assert datetime.fromisoformat(result.checked_at).utcoffset().total_seconds() == 0
        assert len(requests) == 1
        assert requests[0].method == "GET"

    asyncio.run(scenario())


@pytest.mark.parametrize("exception,error", [(httpx.ConnectError, "network_error"), (httpx.ReadTimeout, "timeout")])
def test_records_transport_failure(exception, error):
    def handler(request):
        raise exception("simulated failure", request=request)

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await check_url(client, URL, 1)
        assert result.status_code is None
        assert result.error == error
        assert result.response_time_ms >= 0

    asyncio.run(scenario())


def test_total_timeout_even_when_transport_does_not_enforce_phase_timeouts():
    async def handler(request):
        await asyncio.sleep(10)
        return httpx.Response(200)

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await check_url(client, URL, 0.02)
        assert result.status_code is None
        assert result.error == "timeout"
        assert result.response_time_ms >= 0

    asyncio.run(scenario())

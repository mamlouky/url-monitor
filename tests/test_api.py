import asyncio
import time

import httpx
from fastapi.testclient import TestClient

from monitor.api import create_app
from monitor.config import Settings


def test_status_lifecycle_and_limit(tmp_path):
    urls = ("https://ok.test", "https://unavailable.test")
    settings = Settings(urls, interval_seconds=0.05, database_path=tmp_path / "checks.db")

    async def handler(request):
        await asyncio.sleep(0.01)
        return httpx.Response(200 if request.url.host == "ok.test" else 503)

    app = create_app(settings, transport=httpx.MockTransport(handler))
    with TestClient(app) as client:
        deadline = time.monotonic() + 3
        while True:
            response = client.get("/status?limit=2")
            assert response.status_code == 200
            targets = response.json()["targets"]
            if all(len(target["checks"]) == 2 for target in targets):
                break
            assert time.monotonic() < deadline, "Worker failed to persist two rounds"
            time.sleep(0.02)
        assert [t["url"] for t in targets] == list(urls)
        assert [t["checks"][0]["status_code"] for t in targets] == [200, 503]
        assert all(len(t["checks"]) == 1 for t in client.get("/status?limit=1").json()["targets"])
        assert client.get("/status?limit=0").status_code == 422
        assert client.get("/status?limit=101").status_code == 422


def test_status_returns_empty_checks_before_first_round(tmp_path):
    settings = Settings(("https://slow.test",), database_path=tmp_path / "checks.db")

    async def handler(request):
        await asyncio.sleep(10)
        return httpx.Response(200)

    with TestClient(create_app(settings, transport=httpx.MockTransport(handler))) as client:
        response = client.get("/status")
        assert response.status_code == 200
        assert response.json() == {"targets": [{"url": "https://slow.test", "checks": []}]}

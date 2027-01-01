import asyncio
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from nestops.app import Service, build_app, probe, record


@pytest.mark.parametrize(
    "target",
    [
        {"url": "https://user:pass@example.org/"},
        {"url": "https://example.org/?secret=1"},
        {"url": "file:///tmp/test"},
        {"host": "localhost", "port": 65536},
        {"host": "localhost", "port": 80, "url": "https://example.org"},
    ],
)
def test_bad_target(target):
    with pytest.raises(ValidationError):
        Service(name="web", device="demo", **target)


def test_expected_response_and_retention(tmp_path):
    async def run(expected):
        transport = httpx.MockTransport(lambda req: httpx.Response(401))
        async with httpx.AsyncClient(transport=transport) as client:
            return await probe(
                Service(
                    name="web",
                    device="demo",
                    url="https://example.org",
                    expected=expected,
                ),
                client,
            )

    row = asyncio.run(run(401))
    assert row["ok"] and row["detail"] == "HTTP 401"
    assert not asyncio.run(run(200))["ok"]
    db = tmp_path / "history.sqlite"
    for t in range(35):
        record(db, [row], t)
    assert len(row["history"]) == 30
    record(db, [row], 90000)
    assert len(row["history"]) == 1


def test_tcp():
    async def run():
        server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
        target = Service(
            name="tcp",
            device="demo",
            host="127.0.0.1",
            port=server.sockets[0].getsockname()[1],
        )
        async with httpx.AsyncClient() as client:
            async with server:
                assert (await probe(target, client))["ok"]
            assert not (await probe(target, client))["ok"]

    asyncio.run(run())


def test_api(tmp_path):
    with TestClient(build_app(tmp_path), base_url="http://localhost") as client:
        assert client.get("/api/status").status_code == 401
        assert (
            client.post(
                "/api/login", json={"key": (tmp_path / "admin.key").read_text().strip()}
            ).status_code
            == 204
        )
        for _ in range(100):
            data = client.get("/api/status").json()
            if data["updated"]:
                break
            time.sleep(0.01)
        assert data["updated"] and not data["rows"]
        assert (
            client.get("/api/status", headers={"host": "example.org"}).status_code
            == 400
        )
        assert client.post("/api/status").status_code == 405


def test_proxy_is_https_only():
    with pytest.raises(ValidationError):
        Service(device="test", name="p", url="http://example.org", proxy_port=1000)
    assert (
        Service(
            device="test", name="p", url="https://example.org", proxy_port=1000
        ).proxy_port
        == 1000
    )

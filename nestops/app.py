"""NestOps read-only collector and same-origin console."""

import asyncio
import json
import sqlite3
import time
from contextlib import AsyncExitStack, asynccontextmanager, closing
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .diagnostics import sample
from .access import DATA, init, install

ROOT = Path(__file__).resolve().parents[1]
INTERVAL = 60


class Service(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    device: str = Field(min_length=1)
    name: str = Field(min_length=1)
    host: str | None = Field(default=None, min_length=1)
    port: int | None = Field(default=None, ge=1, le=65535)
    url: HttpUrl | None = None
    proxy_port: int | None = Field(default=None, ge=1, le=65535)
    startup: str | None = None
    via: str | None = None
    depends: list[str] = Field(default_factory=list)
    expected: int = Field(default=200, ge=100, le=599)

    @model_validator(mode="after")
    def validate_target(self):
        if self.proxy_port and (not self.url or self.url.scheme != "https"):
            raise ValueError("Local proxy is only available for HTTPS probes")
        if self.url:
            if (
                self.host
                or self.port
                or self.url.username
                or self.url.password
                or self.url.query
                or self.url.fragment
            ):
                raise ValueError(
                    "Use a plain URL without credentials, query or fragment"
                )
        elif not self.host or not self.port or "expected" in self.model_fields_set:
            raise ValueError("TCP requires host and port only")
        return self


async def probe(service: Service, client: httpx.AsyncClient):
    start = time.monotonic()
    ok = False
    try:
        async with asyncio.timeout(5):
            if service.url:
                async with AsyncExitStack() as stack:
                    if service.proxy_port:
                        client = await stack.enter_async_context(
                            httpx.AsyncClient(
                                trust_env=False,
                                proxy=f"http://127.0.0.1:{service.proxy_port}",
                                headers={"User-Agent": "NestOps/1.0"},
                            )
                        )
                    response = await stack.enter_async_context(
                        client.stream("GET", str(service.url))
                    )
                    ok = response.status_code == service.expected
                    detail = f"HTTP {response.status_code}"
            else:
                _, writer = await asyncio.open_connection(service.host, service.port)
                writer.close()
                await writer.wait_closed()
                ok, detail = True, "TCP 已连接"
    except (TimeoutError, httpx.TimeoutException):
        detail = "连接超时"
    except (OSError, httpx.HTTPError):
        detail = "连接失败"
    return {
        **service.model_dump(mode="json"),
        "ok": ok,
        "detail": detail,
        "ms": round((time.monotonic() - start) * 1000),
    }


def record(path, rows, now):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS checks (target TEXT, ts INTEGER, ok INTEGER, ms INTEGER)"
        )
        db.execute("CREATE INDEX IF NOT EXISTS by_target ON checks(target,ts)")
        db.execute("DELETE FROM checks WHERE ts < ?", (now - 86400,))
        for row in rows:
            key = json.dumps(
                [
                    row[k]
                    for k in (
                        "device",
                        "name",
                        "host",
                        "port",
                        "url",
                        "expected",
                        "proxy_port",
                    )
                ]
            )
            db.execute(
                "INSERT INTO checks VALUES (?,?,?,?)", (key, now, row["ok"], row["ms"])
            )
            data = db.execute(
                "SELECT ok,ms FROM checks WHERE target=? ORDER BY ts DESC LIMIT 30",
                (key,),
            )
            row["history"] = list(reversed(data.fetchall()))


def build_app(folder: Path):
    @asynccontextmanager
    async def lifespan(app):
        init(folder)
        config = folder / "services.json"
        services = TypeAdapter(list[Service]).validate_json(
            config.read_bytes() if config.exists() else "[]"
        )
        if len({(s.device, s.name) for s in services}) != len(services):
            raise ValueError("Duplicate service on device")
        app.state.snapshot = {"updated": None, "rows": [], "error": False}

        app.state.checks = []
        lock = asyncio.Lock()
        last = 0

        async def cycle(full):
            nonlocal last
            async with lock:
                try:
                    async with httpx.AsyncClient(
                        trust_env=False, headers={"User-Agent": "NestOps/1.0"}
                    ) as client:
                        rows = await asyncio.gather(
                            *(probe(s, client) for s in services)
                        )
                    now = int(time.time())
                    await asyncio.to_thread(
                        record, folder / "history.sqlite", rows, now
                    )
                    app.state.snapshot = dict(updated=now, rows=rows, error=False)
                    if full or not last or time.monotonic() - last >= 300:
                        app.state.checks = await sample(folder, app.state.checks)
                        last = time.monotonic()
                    try:
                        await api.state.update_ops()
                    except Exception:
                        import logging

                        logging.getLogger("uvicorn.error").exception(
                            "Operations update failed"
                        )
                except Exception:
                    app.state.snapshot = {**app.state.snapshot, "error": True}

        async def periodic():
            while True:
                await cycle(False)
                await asyncio.sleep(INTERVAL)

        async def recheck():
            if lock.locked() or time.monotonic() - last < 10:
                raise HTTPException(429, "检测进行中或刚完成，请稍后重试")
            await cycle(True)
            if app.state.snapshot["error"]:
                raise HTTPException(503, "复测未完成")
            return {"result": "端口、HTTP 和应用层复测完成"}

        app.state.recheck = recheck
        task = asyncio.create_task(periodic())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    api = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    install(api, folder)

    dist = ROOT / "web/dist"
    if dist.is_dir():
        api.mount("/", StaticFiles(directory=dist, html=True))
    return api


app = build_app(DATA)

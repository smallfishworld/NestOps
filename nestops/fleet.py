"""Typed, write-only telemetry ingestion shared by both listeners."""

import json
import time
from typing import Annotated
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

Text = Annotated[str, Field(min_length=1, max_length=120)]
Percent = Annotated[float, Field(ge=0, le=100)]


class Metrics(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    system: Text
    cpu: Percent
    memory: Percent
    disk: Percent
    memory_gb: float = Field(gt=0)
    disk_gb: float = Field(gt=0)
    uptime: int = Field(ge=0)
    temperature: float | None
    interfaces: dict[Text, Text] = Field(max_length=64)
    processes: dict[Text, bool] = Field(max_length=32)
    ports: list[int] = Field(max_length=64)
    sent: int
    received: int


def routes(api, folder):
    from .access import database, digest

    @api.post("/api/heartbeat")
    async def heartbeat(request: Request):
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme != "Bearer" or not token:
            raise HTTPException(401)
        key = digest(token)
        with database(folder) as db:
            if not db.execute(
                "SELECT 1 FROM devices WHERE digest=?", (key,)
            ).fetchone():
                raise HTTPException(401)
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > 16384:
                raise HTTPException(413)
            raw.extend(part)
        try:
            payload = (
                Metrics.model_validate_json(raw).model_dump_json() if raw else None
            )
        except ValidationError:
            raise HTTPException(422) from None
        with database(folder) as db:
            if not db.execute(
                "UPDATE devices SET seen=?,metrics=? WHERE digest=?",
                (int(time.time()), payload, key),
            ).rowcount:
                raise HTTPException(401)
        return Response(status_code=204)


def receiver():
    from .access import DATA

    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    routes(api, DATA)
    return api

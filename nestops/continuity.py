"""Read-only network preview and encrypted exports."""

import io
import secrets
import threading
import zipfile
from pathlib import Path

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, SecretStr

from . import rescue


class Network(BaseModel):
    new: dict[str, str]
    cidr: str
    gateway: str


class Export(BaseModel):
    password: SecretStr


def install(api, folder, require, devices):
    root = Path(__file__).resolve().parents[1]
    busy = threading.Lock()

    def guard(request):
        require(request)
        if (
            request.headers.get("X-NestOps") != "continuity"
            or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
        ):
            raise HTTPException(403)

    @api.get("/api/migration")
    def addresses(request: Request):
        require(request)
        current = devices(folder)
        if any(n not in current or current[n]["state"] == "已吊销" for n in rescue.IDS):
            raise HTTPException(409, "请先登记三台设备")
        try:
            return rescue.inventory(folder)
        except (ValueError, OSError, KeyError):
            raise HTTPException(409, "需要每台设备唯一的内网地址") from None

    @api.post("/api/migration")
    def preview(request: Request, body: Network):
        guard(request)
        addresses(request)
        try:
            return rescue.plan(folder, body.new, body.cidr, body.gateway)
        except (ValueError, KeyError):
            raise HTTPException(
                422, "检查私网网段、网关和三个 IP，不能重复或越界"
            ) from None

    @api.post("/api/backup")
    def export(request: Request, body: Export):
        guard(request)
        pw = body.password.get_secret_value()
        if not 14 <= len(pw) <= 256:
            raise HTTPException(422, "口令长度须为 14 至 256")
        if not busy.acquire(False):
            raise HTTPException(429, "已有备份进行中")
        try:
            buf = io.BytesIO()
            data = rescue.collect(folder, root)
            archive = rescue.pack(data, secrets.token_hex(8), pw, b"C")
            rescue.unpack(archive, pw, b"C")
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("config.nest", archive)
                for name, content in rescue.offline_kit(root).items():
                    z.writestr(name, content)
                z.write(root / "nestops/rescue.py", "rescue.py")
            return Response(
                buf.getvalue(),
                media_type="application/zip",
                headers={
                    "Cache-Control": "no-store",
                    "Content-Disposition": "attachment; filename=NestOps-recovery.zip",
                },
            )
        finally:
            busy.release()

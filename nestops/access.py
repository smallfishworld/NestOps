"""Local administrator sessions and write-only device identities."""

import asyncio
import json
from .fleet import routes
from . import repair
from .ssh_login import verify
import argparse
import hashlib
import os
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr

DATA = Path(os.getenv("NESTOPS_DATA", Path(__file__).resolve().parents[1] / "local"))
TTL = 8 * 3600


@contextmanager
def database(folder):
    with closing(sqlite3.connect(folder / "devices.sqlite")) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS devices (name TEXT PRIMARY KEY, digest TEXT UNIQUE, seen INTEGER)"
        )
        if "metrics" not in {r[1] for r in db.execute("PRAGMA table_info(devices)")}:
            db.execute("ALTER TABLE devices ADD COLUMN metrics TEXT")
        yield db


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def register(folder, name):
    token = secrets.token_urlsafe(32)
    with database(folder) as db:
        db.execute(
            "INSERT INTO devices(name,digest,seen) VALUES (?,?,NULL) ON CONFLICT(name) DO UPDATE SET digest=excluded.digest,seen=NULL,metrics=NULL",
            (name, digest(token)),
        )
    return token


def revoke(folder, name):
    with database(folder) as db:
        if not db.execute(
            "UPDATE devices SET digest=NULL WHERE name=?", (name,)
        ).rowcount:
            raise ValueError("Unknown device")


def devices(folder):
    with database(folder) as db:
        return {
            name: {
                "seen": seen,
                "metrics": json.loads(metrics) if metrics else None,
                "state": "已吊销"
                if revoked
                else "未上报"
                if seen is None
                else "在线"
                if time.time() - seen <= 90
                else "离线",
            }
            for name, seen, revoked, metrics in db.execute(
                "SELECT name,seen,digest IS NULL,metrics FROM devices"
            )
        }


class Login(BaseModel):
    key: SecretStr = SecretStr("")
    username: str = ""
    password: SecretStr = SecretStr("")


def install(api: FastAPI, folder: Path):
    sessions = {}
    user = os.environ.get("NESTOPS_SSH_USER", "")
    failures = []
    lock = asyncio.Lock()

    @api.get("/api/auth-mode")
    def mode():
        return {"ssh": bool(user)}

    def require(request: Request):
        sid = request.cookies.get("nestops")
        if sessions.get(sid, 0) <= time.monotonic():
            raise HTTPException(401)
        return sid

    @api.post("/api/login")
    async def login(body: Login):
        if user:
            async with lock:
                failures[:] = [t for t in failures if t > time.monotonic() - 60]
                if len(failures) >= 5:
                    raise HTTPException(429)
                password = body.password.get_secret_value()
                if (
                    body.username != user
                    or not password
                    or len(password) > 1024
                    or not await asyncio.to_thread(verify, user, password)
                ):
                    failures.append(time.monotonic())
                    raise HTTPException(401)
                failures.clear()
        else:
            key = (folder / "admin.key").read_bytes().strip()
            if len(key) < 32 or not secrets.compare_digest(
                key, body.key.get_secret_value().encode()
            ):
                raise HTTPException(401)
        now = time.monotonic()
        for sid in list(sessions):
            if sessions[sid] <= now:
                del sessions[sid]
        sid = secrets.token_urlsafe(32)
        sessions[sid] = now + TTL
        response = Response(status_code=204)
        response.set_cookie(
            "nestops", sid, max_age=TTL, httponly=True, samesite="strict", path="/api"
        )
        return response

    @api.post("/api/logout")
    async def logout(request: Request):
        sessions.pop(request.cookies.get("nestops"), None)
        response = Response(status_code=204)
        response.delete_cookie("nestops", path="/api")
        return response

    routes(api, folder)
    from . import installer, continuity

    installer.install(api, require)
    continuity.install(api, folder, require, devices)
    actions = repair.install(api, folder, require, user, devices)
    from . import operations

    operations.install(api, folder, require, devices, actions)

    @api.get("/api/status")
    async def status(request: Request, response: Response):
        require(request)
        response.headers["Cache-Control"] = "no-store"
        current = devices(folder)
        return {
            "incidents": repair.incidents(
                api.state.snapshot, current, api.state.checks
            ),
            "canRepair": actions.enabled,
            "audit": repair.audit(folder),
            **api.state.snapshot,
            "devices": current,
            "checks": api.state.checks,
        }


def init(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / "admin.key"
    if not os.environ.get("NESTOPS_SSH_USER") and not path.exists():
        with os.fdopen(
            os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
        ) as f:
            f.write(secrets.token_urlsafe(32) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["register", "revoke"])
    parser.add_argument("device")
    args = parser.parse_args()
    init(DATA)
    if args.action == "register":
        print(register(DATA, args.device))
    else:
        revoke(DATA, args.device)

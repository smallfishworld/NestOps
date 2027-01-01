"""Group observations and gate one explicitly enabled user service action."""

import asyncio
import os
import secrets
import sqlite3
import subprocess
import time
from contextlib import closing
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict
from typing import Literal

UNIT = "nestops-heartbeat.service"


def incidents(snapshot, devices, checks):
    if (
        snapshot["error"]
        or not snapshot["updated"]
        or time.time() - snapshot["updated"] > 90
    ):
        return [
            {
                "device": "采集器",
                "title": "状态未知",
                "evidence": ["采集过期或失败"],
                "advice": "先恢复采集再判断下游服务。",
            }
        ]
    result = []
    rows = snapshot["rows"]
    grouped = set()
    for name in sorted(set(devices) | {r["device"] for r in rows}):
        state = devices.get(name, {}).get("state")
        own = [r for r in rows if r["device"] == name]
        lan = [
            r
            for r in own
            if r["host"] and r["host"] not in ("localhost", "127.0.0.1", "::1")
        ]
        failures = [r["name"] + " · " + r["detail"] for r in own if not r["ok"]]
        for c in checks:
            if not c["ok"] and c.get("device") == name:
                failures.append(c["name"] + " · " + c["detail"])
                grouped.add(c["name"])
        if state == "离线":
            failures.insert(0, "心跳超时")
            if lan and not any(r["ok"] for r in lan):
                title, advice = (
                    "疑似设备失联",
                    "检查供电、休眠和局域网连接，再检查服务。",
                )
            else:
                title, advice = "采集降级", "检查 Agent、接收证书与上报通道。"
                if any(r["ok"] for r in lan):
                    failures.append("仍有内网端口可达")
        elif failures:
            title, advice = "服务降级", "先复核本地进程与端口，再检查公网转发和认证。"
        else:
            continue
        result.append(dict(device=name, title=title, evidence=failures, advice=advice))
    for c in checks:
        if not c["ok"] and c["name"] not in grouped:
            result.append(
                dict(
                    device=c["name"],
                    title="链路异常",
                    evidence=[c["detail"]],
                    advice="检查出口、隧道连接和目标响应。",
                )
            )
    return result


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["restart-collector"]


class Confirmation(Plan):
    token: str


def systemctl(command):
    result = subprocess.run(
        ["systemctl", "--user", command, UNIT],
        timeout=12,
        capture_output=True,
        text=True,
    )
    if command == "is-active" and result.stdout.strip() in (
        "active",
        "inactive",
        "failed",
    ):
        return result.stdout.strip()
    result.check_returncode()
    if command == "is-active":
        raise RuntimeError("unstable state")


def audit(folder, actor=None, before=None, result=None):
    with closing(sqlite3.connect(folder / "repair.sqlite")) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS audit(at INTEGER,actor TEXT,unit TEXT,prior TEXT,result TEXT)"
        )
        if actor:
            db.execute(
                "INSERT INTO audit VALUES(?,?,?,?,?)",
                (int(time.time()), actor, UNIT, before, result),
            )
        db.row_factory = sqlite3.Row
        return [
            dict(r)
            for r in db.execute("SELECT * FROM audit ORDER BY rowid DESC LIMIT 12")
        ]


class Repairs:
    def __init__(self, folder, actor, enabled, control=systemctl):
        self.folder, self.actor, self.enabled, self.control = (
            folder,
            actor,
            enabled,
            control,
        )
        self.pending = {}
        self.lock = asyncio.Lock()

    async def run(self, action):
        try:
            return await asyncio.to_thread(self.control, action)
        except (OSError, subprocess.SubprocessError, RuntimeError):
            raise HTTPException(503, "无法确认服务状态或执行操作") from None

    async def preview(self, sid):
        if not self.enabled:
            raise HTTPException(403, "修复执行未启用")
        prior = await self.run("is-active")
        token = secrets.token_urlsafe(32)
        self.pending = {
            k: v for k, v in self.pending.items() if v[1] > time.monotonic()
        }
        self.pending[sid] = (token, time.monotonic() + 60, prior)
        return dict(token=token, unit=UNIT, prior=prior)

    async def execute(self, sid, token, health):
        if not self.enabled:
            raise HTTPException(403)
        async with self.lock:
            plan = self.pending.pop(sid, None)
            if (
                not plan
                or plan[1] <= time.monotonic()
                or not secrets.compare_digest(plan[0].encode(), token.encode())
            ):
                raise HTTPException(409, "预览已失效，请重新预览")
            prior = plan[2]
            if await self.run("is-active") != prior:
                raise HTTPException(409, "状态已变化，请重新预览")
            audit(self.folder, self.actor, prior, "开始重启")
            start = time.time()
            try:
                await self.run("restart")
                if not await health(start) or await self.run("is-active") != "active":
                    raise RuntimeError()
                result = "已恢复，心跳复测通过"
            except (HTTPException, RuntimeError, OSError, sqlite3.Error):
                target = "active" if prior == "active" else "inactive"
                try:
                    if await self.run("is-active") != target:
                        await self.run("start" if target == "active" else "stop")
                    restored = await self.run("is-active") == target
                except HTTPException:
                    restored = False
                result = "复测失败，" + (
                    "已恢复原启停状态" if restored else "回滚失败，需人工检查"
                )
            audit(self.folder, self.actor, prior, result)
            return {"result": result}


def install(api, folder, require, user, read_devices):
    actions = Repairs(
        folder, user, bool(user and os.getenv("NESTOPS_ALLOW_REPAIR") == "1")
    )

    async def health(start):
        for _ in range(16):
            await asyncio.sleep(1)
            row = read_devices(folder).get("Ubuntu", {})
            if row.get("metrics") and (row.get("seen") or 0) > start:
                return True
        return False

    def session(request):
        sid = require(request)
        if (
            request.headers.get("X-NestOps") != "repair"
            or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
        ):
            raise HTTPException(403)
        return sid

    @api.post("/api/repair/preview")
    async def preview(request: Request, body: Plan):
        return await actions.preview(session(request))

    @api.post("/api/repair/confirm")
    async def confirm(request: Request, body: Confirmation):
        return await actions.execute(session(request), body.token, health)

    return actions

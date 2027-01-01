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
from . import recovery as rc
from pydantic import field_validator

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
    rows = list(snapshot["rows"])
    checks = list(checks)
    for dep, label in (("tunnel", "Cloudflare 隧道"), ("proxy", "代理出口")):
        roots = [c for c in checks if not c["ok"] and c.get("root") == dep]
        if not roots:
            continue

        def related(x):
            return not x["ok"] and dep in x.get("depends", [])

        impacted = roots + [x for x in rows + checks if related(x) and x not in roots]
        result.append(
            dict(
                device=label,
                title="共享链路异常",
                evidence=[x["name"] + " · " + x["detail"] for x in impacted],
                advice="先复测共享入口，再处理下游服务。",
            )
        )
        rows = [r for r in rows if not related(r)]
        checks = [c for c in checks if c not in impacted]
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
    action: str

    @field_validator("action")
    @classmethod
    def allowed(cls, value):
        if value not in rc.CATALOG:
            raise ValueError("Unknown action")
        return value


class Confirmation(Plan):
    token: str
    phrase: str = ""


def systemctl(command, unit=UNIT):
    result = subprocess.run(
        ["systemctl", "--user", command, unit],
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


def audit(folder, actor=None, before=None, result=None, unit=UNIT):
    with closing(sqlite3.connect(folder / "repair.sqlite")) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS audit(at INTEGER,actor TEXT,unit TEXT,prior TEXT,result TEXT)"
        )
        if actor:
            db.execute(
                "INSERT INTO audit VALUES(?,?,?,?,?)",
                (int(time.time()), actor, unit, before, result),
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

    async def run(self, command, unit):
        try:
            if unit == UNIT:
                return await asyncio.to_thread(self.control, command)
            return await asyncio.to_thread(systemctl, command, unit)
        except (OSError, subprocess.SubprocessError, RuntimeError):
            raise HTTPException(503, "无法确定服务状态") from None

    async def preview(self, sid, action="restart-collector"):
        if not self.enabled:
            raise HTTPException(403, "修复执行未启用")
        unit, title = rc.CATALOG[action]
        prior = await self.run("is-active", unit)
        try:
            files = rc.capture(self.folder, unit)
        except OSError:
            raise HTTPException(409, "无法读取待备份文件") from None
        token = secrets.token_urlsafe(32)
        self.pending = {
            k: v for k, v in self.pending.items() if v[1] > time.monotonic()
        }
        self.pending[sid] = (
            token,
            time.monotonic() + 60,
            prior,
            action,
            rc.fingerprint(files),
        )
        return dict(
            token=token,
            unit=unit,
            prior=prior,
            title=title,
            strict=action in rc.STRICT,
            files=[p.name for p in files],
        )

    async def healthy(self, unit, start, health):
        if unit == UNIT:
            return await health(start)
        for _ in range(4):
            await asyncio.sleep(2)
            try:
                if await rc.verify_unit(unit, self.folder):
                    return True
            except Exception:
                pass
        return False

    async def execute(self, sid, token, health, action="restart-collector", phrase=""):
        if not self.enabled:
            raise HTTPException(403)
        async with self.lock:
            plan = self.pending.pop(sid, None)
            if (
                not plan
                or plan[1] <= time.monotonic()
                or plan[3] != action
                or not secrets.compare_digest(plan[0].encode(), token.encode())
            ):
                raise HTTPException(409, "预览已失效，请重新预览")
            unit, title = rc.CATALOG[action]
            if action in rc.STRICT and phrase != unit:
                raise HTTPException(403, "请输入完整服务名")
            prior = plan[2]
            original = rc.capture(self.folder, unit)
            if (
                await self.run("is-active", unit) != prior
                or rc.fingerprint(original) != plan[4]
            ):
                raise HTTPException(409, "状态或配置已变化，请重新预览")

            def log(msg):
                audit(self.folder, self.actor, prior, title + " · " + msg, unit)

            log("开始")
            try:
                replacement = await asyncio.to_thread(
                    rc.prepare, self.folder, action, original
                )
                await asyncio.to_thread(rc.backup, self.folder, original)
            except Exception:
                log("预检失败，未执行")
                raise HTTPException(409, "配置校验或备份失败，未执行") from None
            start = time.time()
            try:
                rc.restore(replacement)
                verb = {"stop-collector": "stop", "start-collector": "start"}.get(
                    action, "restart"
                )
                await self.run(verb, unit)
                if verb == "stop":
                    if await self.run("is-active", unit) != "inactive":
                        raise RuntimeError()
                    result = "已停止，状态复测通过"
                elif (
                    not await self.healthy(unit, start, health)
                    or await self.run("is-active", unit) != "active"
                ):
                    raise RuntimeError()
                else:
                    result = "已恢复，复测通过"
            except Exception:
                target = "active" if prior == "active" else "inactive"
                try:
                    rc.restore(original)
                    if target == "active":
                        await self.run("restart", unit)
                    else:
                        await self.run("stop", unit)
                    restored = await self.run("is-active", unit) == target
                    if restored and target == "active":
                        restored = await self.healthy(unit, time.time() - 1, health)
                except Exception:
                    restored = False
                result = "复测失败，" + (
                    "已恢复原启停状态" if restored else "回滚未通过，需人工检查"
                )
            log(result)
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

    actions.health = health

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
        return await actions.preview(session(request), body.action)

    @api.post("/api/repair/confirm")
    async def confirm(request: Request, body: Confirmation):
        return await actions.execute(
            session(request), body.token, health, body.action, body.phrase
        )

    @api.post("/api/repair/recheck")
    async def recheck(request: Request):
        session(request)
        return await api.state.recheck()

    return actions

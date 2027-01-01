"""Persistence, fixed diagnostic vocabulary and bounded heartbeat recovery."""

import asyncio
from contextlib import closing, contextmanager
import hashlib
import logging
import json
import os
import re
import sqlite3
import time

from cryptography import x509
from pydantic import BaseModel, StrictBool
from fastapi import Request, HTTPException
from . import repair, recovery

NODES = ("Ubuntu", "macOS", "Windows")
DAY = 86400
COOLDOWN = 600
LIMIT = 2


@contextmanager
def store(folder):
    with closing(sqlite3.connect(folder / "operations.sqlite", timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.executescript("""
        CREATE TABLE IF NOT EXISTS samples(node TEXT,ts INTEGER,total INTEGER,passed INTEGER,latency INTEGER,sent INTEGER,received INTEGER,PRIMARY KEY(node,ts));
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,ts INTEGER,node TEXT,kind TEXT,message TEXT);
        CREATE TABLE IF NOT EXISTS state(id TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS attempts(ts INTEGER PRIMARY KEY);
        """)
        yield db


def get(db, k, default=None):
    row = db.execute("SELECT value FROM state WHERE id=?", (k,)).fetchone()
    return json.loads(row[0]) if row else default


def put(db, k, v):
    db.execute("INSERT OR REPLACE INTO state VALUES(?,?)", (k, json.dumps(v)))


def emit(db, now, node, kind, message):
    logging.getLogger("uvicorn.error").info("NestOps %s · %s · %s", node, kind, message)
    db.execute(
        "INSERT INTO events(ts,node,kind,message) VALUES(?,?,?,?)",
        (now, node, kind, message),
    )


def diagnose(snapshot, devices, checks):
    """Never copy arbitrary device, service, URL, process or evidence strings to MCP."""
    diagnoses = []
    for i, item in enumerate(repair.incidents(snapshot, devices, checks)):
        node = item["device"]
        if node not in (*NODES, "Cloudflare 隧道", "代理出口", "采集器"):
            node = "专项检查 " + str(i + 1)
        rows = [x for x in snapshot["rows"] if x["device"] == node]
        lan = [
            x
            for x in rows
            if x.get("host") and x["host"] not in ("localhost", "127.0.0.1", "::1")
        ]
        failed = [x for x in rows if not x["ok"]]
        evidence = [f"异常证据 {len(item['evidence'])} 项"]
        advice = item["advice"]
        if node in NODES:
            evidence.extend(
                [
                    "心跳 " + devices.get(node, {}).get("state", "未知"),
                    f"内网可达 {sum(x['ok'] for x in lan)}/{len(lan)}",
                ]
            )
            if any(x.get("detail") == "连接超时" for x in failed):
                evidence.append("存在连接超时")
            if item["title"] == "服务降级" and lan and all(x["ok"] for x in lan):
                advice = "内网端口正常，优先核对公网路由、认证和应用层响应。"
            if item["title"] == "服务降级" and failed and any(not x["ok"] for x in lan):
                advice = "先确认失败端口对应的服务在监听，再复测主机防火墙和内网链路。"
        diagnoses.append(
            dict(node=node, title=item["title"], evidence=evidence, advice=advice)
        )
    return diagnoses


def record_sample(db, now, node, rows, device):
    metrics = device.get("metrics") or {}
    previous = get(db, "net:" + node)
    delta = [None, None]
    if device.get("state") == "在线" and all(
        k in metrics for k in ("sent", "received", "uptime")
    ):
        sample = [
            metrics["sent"],
            metrics["received"],
            metrics["uptime"],
            device.get("seen") or now,
        ]
        if (
            previous
            and 0 < sample[3] - previous[3] <= 180
            and sample[2] >= previous[2]
            and all(sample[i] >= previous[i] for i in (0, 1))
        ):
            delta = [sample[i] - previous[i] for i in (0, 1)]
        put(db, "net:" + node, sample)
    good = [row for row in rows if row["ok"]]
    db.execute(
        "INSERT OR REPLACE INTO samples VALUES(?,?,?,?,?,?,?)",
        (node, now, len(rows), len(good), sum(r["ms"] for r in good), *delta),
    )


def observe(folder, snapshot, devices, checks, now):
    issues = diagnose(snapshot, devices, checks)
    active = {d["node"]: d["title"] for d in issues}
    with store(folder) as db:
        if not get(db, "backfilled"):
            path = folder / "history.sqlite"
            if path.exists():
                with closing(
                    sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
                ) as old:
                    rows = old.execute(
                        """SELECT json_extract(target,'$[0]'),ts,count(*),sum(ok),
                        sum(CASE WHEN ok=1 THEN ms ELSE 0 END),NULL,NULL FROM checks
                        WHERE ts<? AND ts>=? AND json_valid(target)
                        GROUP BY 1,2""",
                        (now, now - DAY),
                    )
                    db.executemany(
                        "INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?,?,?)",
                        (r for r in rows if r[0] in NODES),
                    )
            put(db, "backfilled", True)
        for node in NODES:
            rows = [x for x in snapshot["rows"] if x["device"] == node]
            if rows or node in devices:
                record_sample(db, now, node, rows, devices.get(node, {}))
                # Compare a complete three-sample window against the preceding hour.
                series = db.execute(
                    """SELECT ts,latency*1.0/passed AS delay FROM samples
                   WHERE node=? AND ts>=? AND passed=total AND passed>0 ORDER BY ts DESC""",
                    (node, now - 3600),
                ).fetchall()
                if (
                    len(series) >= 13
                    and series[0]["ts"] == now
                    and 95 <= now - series[2]["ts"] <= 240
                ):
                    baseline = sorted(r["delay"] for r in series[3:])[
                        (len(series) - 3) // 2
                    ]
                    recent = min(r["delay"] for r in series[:3])
                    if recent > max(250, baseline * 3) and node not in active:
                        active[node] = "持续高延迟"
                        issues.append(
                            dict(
                                node=node,
                                title="持续高延迟",
                                evidence=[
                                    f"近三次均值至少 {round(recent)} ms",
                                    f"此前一小时中位数 {round(baseline)} ms",
                                ],
                                advice="比较内网与公网探测耗时，优先定位链路拥塞或代理切换。",
                            )
                        )
        for c in checks:
            if not c["ok"]:
                continue
            if c.get("kind") == "mihomo":
                route = hashlib.sha256(c["detail"].split(" · ")[0].encode()).hexdigest()
                if get(db, "route", route) != route:
                    emit(db, now, "代理出口", "切换", "代理策略已切换，请核对当前出口")
                put(db, "route", route)
            if c.get("kind") == "oauth":
                days = re.search(r"剩余 (-?\d+) 天", c["detail"])
                if days and int(days[1]) <= 14:
                    active["边缘证书"] = "证书剩余不足两周"
        cert = folder / "receiver.crt"
        if cert.is_file():
            try:
                expiry = x509.load_pem_x509_certificate(
                    cert.read_bytes()
                ).not_valid_after_utc.timestamp()
                if expiry - now <= 14 * DAY:
                    active["接收证书"] = "证书进入续期窗口"
            except ValueError:
                active["接收证书"] = "证书解析失败"
        prior = get(db, "active", {})
        if "边缘证书" in prior and any(
            c.get("kind") == "oauth" and not c["ok"] for c in checks
        ):
            active["边缘证书"] = prior["边缘证书"]
        for node, title in active.items():
            if prior.get(node) != title:
                emit(db, now, node, "到期" if node.endswith("证书") else "故障", title)
        for node in prior.keys() - active.keys():
            emit(db, now, node, "恢复", "复测已恢复可用")
        put(db, "active", active)
        put(db, "diagnosis", issues)
        heartbeat = devices.get("Ubuntu", {})
        streak = get(db, "streak", 0) if now - get(db, "last", 0) < 150 else 0
        eligible = (
            heartbeat.get("state") == "离线"
            and bool(heartbeat.get("metrics"))
            and any(i["node"] == "Ubuntu" and i["title"] == "采集降级" for i in issues)
            and any(
                x["device"] == "Ubuntu"
                and x["ok"]
                and x.get("host") not in (None, "localhost", "127.0.0.1", "::1")
                for x in snapshot["rows"]
            )
            and any(devices.get(n, {}).get("state") == "在线" for n in NODES[1:])
            and not any(i["title"] == "共享链路异常" for i in issues)
        )
        if not eligible:
            put(db, "streak", 0)
        elif not streak or now - get(db, "counted", 0) >= 50:
            put(db, "streak", streak + 1)
            put(db, "counted", now)
        put(db, "last", now)
        db.execute("DELETE FROM samples WHERE ts<?", (now - 7 * DAY,))
        db.execute("DELETE FROM events WHERE ts<?", (now - 30 * DAY,))
    return issues


def trends(db, hours, now):
    start = now - hours * 3600
    width = hours * 3600 // 24
    result = {}
    for node in NODES:
        rows = db.execute(
            "SELECT * FROM samples WHERE node=? AND ts>=? AND ts<=? ORDER BY ts",
            (node, start, now),
        ).fetchall()
        if not rows:
            continue
        slots = [[0, 0, 0] for _ in range(24)]
        volumes = [None] * 24
        durations = [0] * 24
        down = 0
        for index, r in enumerate(rows):
            bucket = min(23, (r["ts"] - start) // width)
            slot = slots[bucket]
            if r["sent"] is not None:
                volumes[bucket] = (volumes[bucket] or 0) + r["sent"] + r["received"]
            for i, key in enumerate(("total", "passed", "latency")):
                slot[i] += r[key]
            if r["total"] > r["passed"]:
                end = rows[index + 1]["ts"] if index + 1 < len(rows) else now
                duration = min(90, end - r["ts"])
                down += duration
                first = min(duration, start + (bucket + 1) * width - r["ts"])
                durations[bucket] += first
                if bucket < 23:
                    durations[bucket + 1] += duration - first

        def point(total, passed, latency):
            return dict(
                rate=round(100 * passed / total, 2) if total else None,
                ms=round(latency / passed) if passed else None,
            )

        def traffic(k):
            values = [r[k] for r in rows if r[k] is not None]
            return sum(values) if values else None

        result[node] = dict(
            **point(*map(sum, zip(*slots))),
            down=down,
            sent=traffic("sent"),
            received=traffic("received"),
            samples=len(rows),
            points=[
                dict(
                    **point(*s),
                    traffic=volumes[i],
                    down=durations[i] if s[0] or durations[i] else None,
                )
                for i, s in enumerate(slots)
            ],
        )
    return result


def project(folder, snapshot, devices, issues, now):
    rows = snapshot["rows"]
    with store(folder) as db:
        history = trends(db, 24, now)
    health = {
        n: dict(
            state=devices.get(n, {}).get("state", "未知"),
            failed=sum(not r["ok"] for r in rows if r["device"] == n),
            total=sum(r["device"] == n for r in rows),
        )
        for n in NODES
    }
    topology = [
        dict(
            node=r["device"],
            service=f"S{i + 1:02}",
            transport="HTTP" if r.get("url") else "TCP",
            depends=[k for k in ("tunnel", "proxy") if k in r.get("depends", [])],
            ok=r["ok"],
        )
        for i, r in enumerate(rows)
        if r["device"] in NODES
    ]
    recovery.atomic(
        folder / "readonly.json",
        json.dumps(
            dict(
                at=now,
                health=health,
                topology=topology,
                history=history,
                diagnosis=issues,
            ),
            ensure_ascii=False,
        ).encode(),
    )


def budget(db, now):
    stamps = [
        r[0]
        for r in db.execute(
            "SELECT ts FROM attempts WHERE ts>? ORDER BY ts", (now - DAY,)
        )
    ]
    return dict(
        attempts=len(stamps),
        blocked=len(stamps) >= LIMIT,
        nextAt=stamps[0] + DAY
        if len(stamps) >= LIMIT
        else stamps[-1] + COOLDOWN
        if stamps
        else 0,
    )


def reserve(folder, now):
    with store(folder) as db:
        db.execute("BEGIN IMMEDIATE")
        state = budget(db, now)
        if (
            get(db, "streak", 0) < 3
            or not 0 <= now - get(db, "last", 0) < 90
            or now < state["nextAt"]
        ):
            return False
        db.execute("DELETE FROM attempts WHERE ts<=?", (now - DAY,))
        db.execute("INSERT INTO attempts VALUES(?)", (now,))
        emit(db, now, "Ubuntu", "修复", "启动异常退出的心跳服务")
        if state["attempts"] + 1 >= LIMIT:
            emit(db, now, "Ubuntu", "熔断", "24 小时预算用尽，暂停自动动作")
        return True


async def autorecover(folder, actions, devices, now):
    if not actions.auto or actions.lock.locked():
        return
    with store(folder) as db:
        if get(db, "streak", 0) < 3:
            return
    async with actions.lock:
        if await actions.run("is-active", repair.UNIT) != "failed":
            return
        if devices(folder).get("Ubuntu", {}).get("state") != "离线" or not reserve(
            folder, now
        ):
            return
        result = "复测失败，请人工检查"
        repair.audit(folder, "自动策略", "failed", "开始")
        try:
            await actions.run("start", repair.UNIT)
            if (
                await actions.health(now)
                and await actions.run("is-active", repair.UNIT) == "active"
            ):
                result = "新心跳已确认"
        finally:
            repair.audit(folder, "自动策略", "failed", result)
            with store(folder) as db:
                emit(db, int(time.time()), "Ubuntu", "复测", result)


class Toggle(BaseModel):
    enabled: StrictBool
    confirm: str


def install(api, folder, require, devices, actions):
    actions.auto = actions.enabled and os.getenv("NESTOPS_AUTO_HEARTBEAT") == "1"

    editable = actions.enabled and "NESTOPS_AUTO_HEARTBEAT" not in os.environ

    @api.post("/api/operations/heartbeat")
    async def toggle(request: Request, body: Toggle):
        require(request)
        if (
            not editable
            or request.headers.get("X-NestOps") != "heartbeat"
            or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
            or body.confirm != repair.UNIT
        ):
            raise HTTPException(403)
        async with actions.lock:
            with store(folder) as db:
                put(db, "streak", 0)
                emit(
                    db,
                    int(time.time()),
                    "Ubuntu",
                    "策略",
                    "本次运行允许恢复异常退出的心跳"
                    if body.enabled
                    else "已关闭自动恢复",
                )
            actions.auto = body.enabled
            repair.audit(
                folder,
                actions.actor,
                "策略",
                "允许自动恢复" if body.enabled else "关闭自动恢复",
            )
            return {"enabled": actions.auto}

    async def update():
        snap, checks = api.state.snapshot, api.state.checks
        now = int(time.time())
        current = devices(folder)
        issues = await asyncio.to_thread(observe, folder, snap, current, checks, now)
        await asyncio.to_thread(project, folder, snap, current, issues, now)
        await autorecover(folder, actions, devices, now)

    api.state.update_ops = update

    @api.get("/api/live")
    def live():
        snap = api.state.snapshot
        if snap["error"] or not snap["updated"] or time.time() - snap["updated"] > 150:
            raise HTTPException(503)
        return {"ok": True}

    @api.get("/api/operations")
    def dashboard(request: Request, hours: int = 24):
        require(request)
        if hours not in (1, 24, 168):
            raise HTTPException(422)
        now = int(time.time())
        with store(folder) as db:
            return dict(
                trends=trends(db, hours, now),
                events=[
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM events ORDER BY id DESC LIMIT 40"
                    )
                ],
                policy=dict(editable=editable, enabled=actions.auto, **budget(db, now)),
                diagnosis=get(db, "diagnosis", []),
                at=get(db, "last", 0),
                watch=get(db, "watch"),
            )

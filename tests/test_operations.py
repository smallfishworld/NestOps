import time
import asyncio
import pytest
from fastapi.testclient import TestClient
from nestops import operations as ops, readonly
from nestops.app import build_app


def setup():
    now = int(time.time())
    devices = {
        n: dict(
            state="在线", seen=now, metrics=dict(sent=100, received=202, uptime=600)
        )
        for n in ops.NODES
    }
    snap = dict(
        error=False,
        updated=now,
        rows=[
            dict(
                name="Bearer CANARY",
                device=n,
                ok=True,
                detail="CANARY",
                host="192.168.71.2",
                ms=50,
                depends=["tunnel"],
            )
            for n in ops.NODES
        ],
    )
    return now, devices, snap


def events(d):
    with ops.store(d) as db:
        return [r[0] for r in db.execute("select kind from events order by id")]


def test_history_and_alerts(tmp_path):
    now, devices, snap = setup()
    for row in snap["rows"]:
        row["ok"] = False
    root = dict(root="tunnel", name="secret", ok=False, detail="secret")
    for i in range(2):
        ops.observe(tmp_path, snap, devices, [root], now + 60 * i)
    assert events(tmp_path) == ["故障"]
    for row in snap["rows"]:
        row["ok"] = True
    for d in devices.values():
        d["seen"] += 120
        d["metrics"]["sent"] += 51
    ops.observe(tmp_path, snap, devices, [], now + 120)
    assert events(tmp_path) == ["故障", "恢复"]
    with ops.store(tmp_path) as db:
        t = ops.trends(db, 1, now + 121)["macOS"]
        assert (t["down"], t["ms"], t["rate"], t["sent"]) == (120, 50, 33.33, 51)
        assert len(t["points"]) == 24


def test_switch_expiry(tmp_path):
    now, devices, snap = setup()
    for i, name in enumerate(["x", "y", "y"]):
        ops.observe(
            tmp_path,
            snap,
            devices,
            [
                dict(kind="mihomo", detail=name + " · other", ok=True),
                dict(kind="oauth", detail="剩余 7 天", ok=True),
            ],
            now + i,
        )
    assert events(tmp_path) == ["到期", "切换"]


def test_readonly(tmp_path):
    now, devices, snap = setup()
    for row in snap["rows"]:
        row["ok"] = False
    issues = ops.observe(tmp_path, snap, devices, [], now)
    assert len(issues) == 3
    ops.project(tmp_path, snap, devices, issues, now)
    path = tmp_path / "readonly.json"
    assert all(k not in path.read_text() for k in ["CANARY", "192.168", "Bearer"])

    def call(name, args):
        return readonly.answer(
            {
                "id": 1,
                "jsonrpc": "2.0",
                "method": "tools/call",
                "params": {"name": name, "arguments": args},
            },
            path,
        )

    for n in readonly.TOOLS:
        assert "result" in call(n, {})
    for n, a in [("repair", {}), ("history", {"name": "admin.key"}), ("shell", {})]:
        assert "error" in call(n, a)
    assert "error" in readonly.answer(
        {"id": 1, "jsonrpc": "2.0", "method": "resources/read"}, path
    )


def test_limit(tmp_path):
    now, devices, snap = setup()
    devices["Ubuntu"]["state"] = "离线"
    for i in [0, 1, 2]:
        ops.observe(tmp_path, snap, devices, [], now + i)
    assert not ops.reserve(tmp_path, now + 2)
    for i in range(1, 22):
        t = now + i * 60
        ops.observe(tmp_path, snap, devices, [], t)
        assert ops.reserve(tmp_path, t) == (i in [2, 12])
    assert events(tmp_path).count("熔断") == 1
    with ops.store(tmp_path) as db:
        assert ops.budget(db, t)["blocked"]
        assert not ops.budget(db, t + ops.DAY)["blocked"]


@pytest.mark.parametrize("inactive", [True, False])
def test_refuse_manual_stop_or_host_outage(tmp_path, inactive):
    now, devices, snap = setup()
    devices["Ubuntu"]["state"] = "离线"
    snap["rows"][0]["ok"] = inactive

    class Stub:
        auto = True
        lock = asyncio.Lock()

        async def run(self, cmd, unit):
            assert cmd == "is-active" and inactive
            return "inactive"

    for i in range(3):
        ops.observe(tmp_path, snap, devices, [], now + 60 * i)
    asyncio.run(ops.autorecover(tmp_path, Stub(), lambda f: devices, now + 120))
    assert "修复" not in events(tmp_path)


def test_dashboard(tmp_path):
    with TestClient(build_app(tmp_path), base_url="http://localhost") as c:
        assert c.get("/api/operations").status_code == 401
        c.post("/api/login", json={"key": (tmp_path / "admin.key").read_text().strip()})
        assert c.get("/api/operations?hours=0").status_code == 422
        assert not c.get("/api/operations").json()["policy"]["enabled"]
        assert c.post("/api/operations").status_code == 405


def test_slow_baseline_and_counter_reset(tmp_path):
    now, devices, snap = setup()
    for i in range(13):
        snap["rows"][0]["ms"] = 50 if i < 10 else 800
        devices["Ubuntu"]["seen"] = now + i * 60
        if i == 12:
            devices["Ubuntu"]["metrics"].update(sent=1, received=2, uptime=1)
        results = ops.observe(tmp_path, snap, devices, [], now + i * 60)
    assert results[0]["title"] == "持续高延迟"
    with ops.store(tmp_path) as db:
        assert (
            db.execute(
                "SELECT sent FROM samples WHERE node='Ubuntu' ORDER BY ts DESC LIMIT 1"
            ).fetchone()[0]
            is None
        )


def test_watch_boundary(tmp_path, monkeypatch):
    from nestops import watch
    import httpx

    replies = iter([503, 503, 503, 200, 200])
    monkeypatch.setattr(
        watch.httpx,
        "get",
        lambda *a, **k: httpx.Response(next(replies), json={"ok": True}),
    )
    for _ in range(5):
        watch.probe(tmp_path)
    assert events(tmp_path) == ["故障", "恢复"]


def test_temporary_policy(tmp_path, monkeypatch):
    from nestops import access

    monkeypatch.setenv("NESTOPS_SSH_USER", "sandbox")
    monkeypatch.setenv("NESTOPS_ALLOW_REPAIR", "1")
    monkeypatch.delenv("NESTOPS_AUTO_HEARTBEAT", raising=False)
    monkeypatch.setattr(access, "verify", lambda *_: True)
    with TestClient(build_app(tmp_path), base_url="http://localhost") as c:
        url = "/api/operations/heartbeat"
        data = dict(confirm="nestops-heartbeat.service", enabled=True)
        assert c.post(url, json=data).status_code == 401
        assert (
            c.post(
                "/api/login", json={"username": "sandbox", "password": "sample"}
            ).status_code
            == 204
        )
        assert c.post(url, json=data).status_code == 403
        c.headers.update({"X-NestOps": "heartbeat"})
        assert c.post(url, json=dict(data, confirm="other")).status_code == 403
        assert c.post(url, json=data).json()["enabled"]
        assert not c.post(url, json=dict(data, enabled=False)).json()["enabled"]

import asyncio, time
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from nestops.app import build_app
from nestops import repair


def test_group():
    snapshot = dict(
        updated=time.time(),
        error=False,
        rows=[
            dict(device="demo", name=n, host="example.org", ok=False, detail="timeout")
            for n in ["SSH", "MCP"]
        ],
    )
    devices = {"demo": {"state": "离线"}}
    checks = [dict(device="demo", ok=False, name="public", detail="HTTP 503")]
    issues = repair.incidents(snapshot, devices, checks)
    assert len(issues) == 1 and len(issues[0]["evidence"]) == 4
    assert issues[0]["title"] == "疑似设备失联"
    snapshot["rows"][0]["ok"] = True
    assert repair.incidents(snapshot, devices, checks)[0]["title"] == "采集降级"
    snapshot["updated"] -= 100
    assert repair.incidents(snapshot, devices, checks)[0]["title"] == "状态未知"


def test_api_disabled(tmp_path):
    with TestClient(build_app(tmp_path), base_url="http://localhost") as c:
        url = "/api/repair/preview"
        payload = {"action": "restart-collector"}
        assert c.post(url, json=payload).status_code == 401
        c.post("/api/login", json={"key": (tmp_path / "admin.key").read_text().strip()})
        c.headers.update({"X-NestOps": "repair"})
        assert c.post(url, json=payload).status_code == 403
        assert c.post(url, json={**payload, "unit": "sshd"}).status_code == 422
        assert c.post(url, json={"action": "shell"}).status_code == 422


def test_confirmation(tmp_path):
    async def scenario():
        state = ["inactive"]

        def control(verb):
            if verb == "is-active":
                return state[0]
            state[0] = "inactive" if verb == "stop" else "active"

        ops = repair.Repairs(tmp_path, "tester", True, control)

        async def health(start):
            return False

        plan = await ops.preview("one")
        with pytest.raises(HTTPException):
            await ops.execute("other", plan["token"], health)
        result = await ops.execute("one", plan["token"], health)
        assert state == ["inactive"] and "已恢复原启停状态" in result["result"]
        with pytest.raises(HTTPException):
            await ops.execute("one", plan["token"], health)
        plan = await ops.preview("one")
        state[0] = "active"
        with pytest.raises(HTTPException):
            await ops.execute("one", plan["token"], health)
        assert len(repair.audit(tmp_path)) == 2

    asyncio.run(scenario())


def test_shared_dependency():
    rows = [
        dict(
            device=d,
            name="public-" + d,
            host=None,
            ok=False,
            detail="502",
            depends=["tunnel"],
        )
        for d in ("desktop", "laptop")
    ]
    snapshot = dict(updated=time.time(), error=False, rows=rows)
    checks = [dict(root="tunnel", name="ready", ok=False, detail="503")]
    incidents = repair.incidents(snapshot, {}, checks)
    assert len(incidents) == 1 and len(incidents[0]["evidence"]) == 3
    rows.append(
        dict(device="desktop", name="ssh", host="host", ok=False, detail="timeout")
    )
    assert len(repair.incidents(snapshot, {}, checks)) == 2


def test_policy_and_rollback(tmp_path, monkeypatch):
    from nestops import recovery as rc
    import yaml

    path = tmp_path / "config.yaml"
    raw = b"proxy-groups: [{name: AUTO, type: fallback, proxies: [Mac-proxy], use: [primary,secondary]}]"
    path.write_bytes(raw)
    new = rc.proxy_config(raw, True)
    assert yaml.safe_load(new)["proxy-groups"][0]["proxies"] == []
    assert yaml.safe_load(rc.proxy_config(new, False)) == yaml.safe_load(raw)
    monkeypatch.setattr(rc, "targets", lambda *a: [path])
    monkeypatch.setattr(rc, "prepare", lambda *a: {path: new})
    monkeypatch.setattr(repair, "systemctl", lambda cmd, unit: "active")

    async def scenario():
        ops = repair.Repairs(tmp_path, "tester", True)

        async def health(*args):
            return path.read_bytes() == raw

        ops.healthy = health
        action = "proxy-local"
        for phrase in ["", rc.PROXY]:
            plan = await ops.preview("session", action)
            if not phrase:
                with pytest.raises(HTTPException):
                    await ops.execute("session", plan["token"], None, action, phrase)
            else:
                outcome = await ops.execute(
                    "session", plan["token"], None, action, phrase
                )
                assert "已恢复原启停状态" in outcome["result"]
        assert path.read_bytes() == raw
        assert (
            next((tmp_path / "repair-backups").glob("*/config.yaml")).read_bytes()
            == raw
        )

    asyncio.run(scenario())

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

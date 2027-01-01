import time
from fastapi.testclient import TestClient
from nestops.access import register, revoke, devices
from nestops.app import build_app


def test_sessions(tmp_path, monkeypatch):
    with TestClient(build_app(tmp_path), base_url="http://localhost") as c:
        key = (tmp_path / "admin.key").read_text().strip()
        assert c.post("/api/login", json={"key": "wrong"}).status_code == 401
        for mode in ("logout", "expire"):
            assert c.post("/api/login", json={"key": key}).status_code == 204
            cookie = c.cookies.get("nestops")
            assert c.get("/api/status").status_code == 200
            if mode == "logout":
                c.post("/api/logout")
            else:
                with monkeypatch.context() as mp:
                    now = time.monotonic()
                    mp.setattr(time, "monotonic", lambda: now + 29000)
                    assert c.get("/api/status").status_code == 401
                continue
            assert (
                c.get(
                    "/api/status", headers={"Cookie": f"nestops={cookie}"}
                ).status_code
                == 401
            )


def test_heartbeat(tmp_path, monkeypatch):
    token = register(tmp_path, "test")
    headers = {"Authorization": "Bearer " + token}
    with TestClient(build_app(tmp_path), base_url="http://localhost") as c:
        assert c.get("/api/status", headers=headers).status_code == 401
        assert c.post("/api/heartbeat").status_code == 401
        assert c.post("/api/heartbeat", headers=headers).status_code == 204
        row = devices(tmp_path)["test"]
        assert row["state"] == "在线"
        with monkeypatch.context() as mp:
            mp.setattr(time, "time", lambda: row["seen"] + 91)
            assert devices(tmp_path)["test"]["state"] == "离线"
        revoke(tmp_path, "test")
    with TestClient(build_app(tmp_path), base_url="http://localhost") as c:
        assert c.post("/api/heartbeat", headers=headers).status_code == 401
        assert devices(tmp_path)["test"] == {"state": "已吊销", "seen": row["seen"]}

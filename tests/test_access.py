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
        assert devices(tmp_path)["test"] == {
            "state": "已吊销",
            "seen": row["seen"],
            "metrics": None,
        }


def test_ssh_only(tmp_path, monkeypatch):
    monkeypatch.setenv("NESTOPS_SSH_USER", "operator")
    monkeypatch.setattr(
        "nestops.access.verify",
        lambda user, pw: user == "operator" and pw == "  sample  ",
    )
    with TestClient(build_app(tmp_path), base_url="http://localhost") as c:
        assert not (tmp_path / "admin.key").exists()
        assert c.get("/api/auth-mode").json()["ssh"]
        for body in [
            {"key": "old"},
            {"username": "another", "password": "  sample  "},
            {"username": "operator", "password": "bad"},
        ]:
            assert c.post("/api/login", json=body).status_code == 401
        assert (
            c.post(
                "/api/login", json={"username": "operator", "password": "  sample  "}
            ).status_code
            == 204
        )
        assert c.get("/api/status").status_code == 200
        c.post("/api/logout")
        assert c.get("/api/status").status_code == 401
        for _ in range(5):
            assert c.post("/api/login", json={}).status_code == 401
        assert c.post("/api/login", json={}).status_code == 429


def test_receiver_only(tmp_path, monkeypatch):
    from nestops.fleet import receiver
    from nestops.agent import collect

    monkeypatch.setattr("nestops.access.DATA", tmp_path)
    token = register(tmp_path, "demo")
    with TestClient(receiver(), headers={"Authorization": "Bearer " + token}) as c:
        assert c.get("/api/status").status_code == 404
        assert c.post("/api/login").status_code == 404
        metrics = collect()
        assert c.post("/api/heartbeat", json=metrics).status_code == 204
        assert devices(tmp_path)["demo"]["metrics"] == metrics
        assert c.post("/api/heartbeat", json={**metrics, "cpu": 111}).status_code == 422
        assert c.post("/api/heartbeat", content="x" * 17000).status_code == 413
        revoke(tmp_path, "demo")
        assert c.post("/api/heartbeat", json=metrics).status_code == 401

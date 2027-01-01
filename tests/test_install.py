import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from nestops.app import build_app
from nestops import deploy, installer


def test_templates(tmp_path):
    with TestClient(build_app(tmp_path), base_url="http://localhost") as c:
        path = "/api/installation"
        for url in [path, path + "/Ubuntu?items=agent"]:
            assert c.get(url).status_code == 401
        key = (tmp_path / "admin.key").read_text().strip()
        c.post("/api/login", json={"key": key})
        templates = c.get(path).json()
        assert set(templates) == {"Ubuntu", "macOS", "Windows"}
        for name, t in templates.items():
            r = c.get(path + "/" + name, params={"items": "agent,frp,ssh"})
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                assert set(z.namelist()) == {
                    "deploy.py",
                    "agent.py",
                    "startup.py",
                    "README.txt",
                    "plan.json",
                }
                assert key.encode() not in b"".join(z.read(f) for f in z.namelist())
                plan = json.loads(z.read("plan.json"))
                assert plan["ports"] == [22] and plan["target"] == t["target"]
                assert set(plan["packages"]) == {"agent", "frp"}
        for url in [
            "/Ubuntu?items=cmd",
            "/other?items=agent",
            "/macOS?items=agent,agent",
        ]:
            assert c.get(path + url).status_code == 422


def test_roll_back(tmp_path, monkeypatch):
    plan = dict(
        target=deploy.target(),
        packages={
            "agent": {
                "sha256": deploy.digest(deploy.HERE / "agent.py"),
                "version": "test",
            }
        },
        ports=[],
    )
    root = tmp_path / "test"

    def run(action):
        deploy.apply(plan, action, root)

    run("install")
    config = root / "config/keep"
    config.write_text("retain")
    run("reinstall")
    verify = deploy.verify

    def inject(folder):
        if folder == root / "current":
            (folder / "agent.py").write_text("broken")
        verify(folder)

    with monkeypatch.context() as m:
        m.setattr(deploy, "verify", inject)
        with pytest.raises(ValueError, match="损坏"):
            run("upgrade")
    run("verify")
    run("rollback")
    plan["packages"]["agent"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="SHA-256"):
        run("install")
    run("verify")
    run("uninstall")
    assert config.read_text() == "retain" and not (root / "current").exists()


def test_preflight(tmp_path):
    for machine in installer.ASSETS.values():
        for name, a in machine.items():
            assert len(bytes.fromhex(a["sha256"])) == 32
            assert a["url"].startswith(
                "https://github.com/" + deploy.SOURCES[name] + "/releases/download/"
            )
    with pytest.raises(ValueError):
        deploy.preflight({"target": "unknown"})
    with pytest.raises(ValueError):
        deploy.preflight(
            dict(
                target=deploy.target(),
                packages={"frp": {"url": "https://github.com/other/x"}},
            )
        )
    with pytest.raises(ValueError):
        deploy.apply({"packages": {}}, "install", tmp_path)
    (tmp_path / "other").touch()
    with pytest.raises(ValueError):
        deploy.apply({}, "uninstall", tmp_path)

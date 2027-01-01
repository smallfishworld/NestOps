import io
import json
import zipfile
from datetime import date, timedelta
import pytest
from cryptography.exceptions import InvalidTag
from fastapi.testclient import TestClient
from nestops.app import build_app
from nestops.access import register
from nestops import rescue as r

OLD = dict(zip(r.IDS, ["192.168.1.11", "192.168.1.12", "192.168.1.13"]))
NEW = dict(zip(r.IDS, ["10.51.0.11", "10.51.0.12", "10.51.0.13"]))
NETWORK = dict(new=NEW, cidr="10.51.0.0/24", gateway="10.51.0.1")
PW = "test configuration only"
SECRET = "other test secret"


@pytest.fixture
def source(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "services.json").write_text(
        json.dumps(
            [
                {"device": d, "name": "MCP", "host": h, "port": 8080}
                for d, h in OLD.items()
            ]
        )
    )
    (data / "agent.key").write_text("mock-value")
    (data / "checks.json").write_text("[]")
    return data


def test_preview_export(source, tmp_path):
    for name in r.IDS:
        register(source, name)
    with TestClient(build_app(source), base_url="http://localhost") as c:
        assert c.get("/api/migration").status_code == 401
        assert c.post("/api/backup", json={"password": PW}).status_code == 401
        c.post("/api/login", json={"key": (source / "admin.key").read_text().strip()})
        assert c.get("/api/migration").json() == OLD
        assert c.post("/api/migration", json=NETWORK).status_code == 403
        c.headers.update({"X-NestOps": "continuity"})
        assert c.post("/api/migration", json=NETWORK).json() == r.plan(
            source, **NETWORK
        )
        assert c.post("/api/backup", json={"password": "short"}).status_code == 422
        response = c.post("/api/backup", json={"password": PW})
        with zipfile.ZipFile(io.BytesIO(response.content)) as z:
            _, files = r.unpack(z.read("config.nest"), PW, b"C")
            assert "nestops/app.py" in files
            assert not set(files).intersection({"data/" + k for k in r.SECRET})
            assert b"mock-value" not in b"".join(files.values())
        c.headers.update({"Sec-Fetch-Site": "cross-site"})
        assert c.post("/api/backup", json={"password": PW}).status_code == 403


@pytest.mark.parametrize(
    "bad", ["10.51.0.1", "10.51.0.12", "10.51.0.255", "10.52.0.3", "127.0.0.1"]
)
def test_collision(source, bad):
    with pytest.raises(ValueError):
        r.plan(source, dict(NEW, Ubuntu=bad), NETWORK["cidr"], NETWORK["gateway"])


def test_migration(source, tmp_path, monkeypatch):
    plan = r.plan(source, **NETWORK)
    out = tmp_path / "candidate"

    def apply():
        r.migrate(source, tmp_path, plan, plan["confirm"], out, PW, SECRET)

    def offline(*args, **kwargs):
        raise TimeoutError()

    monkeypatch.setattr(r.socket, "create_connection", offline)
    with pytest.raises(ConnectionError):
        apply()
    assert not out.exists() and r.inventory(source) == OLD
    assert len(list((tmp_path / "snapshots").glob("*/config.nest"))) == 1
    (source / "services.json").write_text((source / "services.json").read_text() + " ")
    with pytest.raises(ValueError):
        apply()


def test_encryption(source, tmp_path):
    snap = r.backup(source, tmp_path, tmp_path / "vault", PW, SECRET)
    data = (snap / "config.nest").read_bytes()
    keys = (snap / "credentials.nest").read_bytes()
    out = tmp_path / "restore"
    with pytest.raises(InvalidTag):
        r.restore(data, SECRET, out)
    with pytest.raises(InvalidTag):
        r.restore(data[:-1] + bytes([data[-1] ^ 1]), PW, out)
    with pytest.raises(ValueError):
        r.restore(data, PW, out, (r.pack({}, "wrong", SECRET, b"S"), SECRET))
    assert not out.exists()
    r.restore(data, PW, out, (keys, SECRET))
    assert (out / "data/agent.key").read_text() == "mock-value"
    with pytest.raises(FileExistsError):
        r.restore(data, PW, out)


def test_rotation(tmp_path):
    for i in range(400):
        path = tmp_path / (
            "nestops-"
            + (date(2026, 12, 31) - timedelta(days=i)).strftime("%Y%m%d")
            + "T000000-0123456789abcdef"
        )
        path.mkdir()
        for name in ("config.nest", "credentials.nest", "rescue.py"):
            (path / name).touch()
    keep = tmp_path / "other"
    keep.mkdir()
    r.rotate(tmp_path)
    remaining = list(tmp_path.glob("nestops-*"))
    assert keep.exists() and 12 <= len(remaining) <= 23
    assert len({x.name[8:14] for x in remaining}) == 12

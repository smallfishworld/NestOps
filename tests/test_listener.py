import asyncio, time, tempfile
from pathlib import Path

from nestops import operations as ops, watch, repair
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, *args):
        pass


class Listener(ThreadingHTTPServer):
    allow_reuse_address = True


class Sandbox:
    def __init__(self, folder):
        self.folder = folder
        self.port = 0
        self.auto = True
        self.lock = asyncio.Lock()
        self.opens = 0

    def start(self):
        self.server = Listener(("127.0.0.1", self.port), Health)
        self.port = self.server.server_port
        self.url = f"http://127.0.0.1:{self.port}/api/live"
        Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    async def run(self, cmd, unit):
        assert unit == repair.UNIT
        if cmd == "is-active":
            return "active" if self.opens else "failed"
        assert cmd == "start"
        self.start()
        self.opens += 1

    async def health(self, now):
        return watch.probe(self.folder, self.url)


def test_listener_outage():
    def events():
        with ops.store(folder) as db:
            return [r[0] for r in db.execute("select kind from events order by id")]

    with tempfile.TemporaryDirectory() as path:
        folder = Path(path)
        s = Sandbox(folder)
        s.start()
        assert watch.probe(folder, s.url)
        s.stop()
        for i in range(3):
            assert not watch.probe(folder, s.url)
        assert events() == ["故障"]
        now = int(time.time())
        snap = dict(
            updated=now,
            error=False,
            rows=[
                dict(
                    device=n,
                    name="CANARY",
                    host="192.168.1.9",
                    ok=True,
                    ms=5,
                    detail="ok",
                )
                for n in ops.NODES
            ],
        )
        devices = {n: dict(state="在线", metrics={"uptime": 100}) for n in ops.NODES}
        devices["Ubuntu"]["state"] = "离线"
        for i in range(3):
            ops.observe(folder, snap, devices, [], now - 120 + i * 60)
        asyncio.run(ops.autorecover(folder, s, lambda f: devices, now))
        assert s.opens == 1 and watch.probe(folder, s.url)
        devices["Ubuntu"]["state"] = "在线"
        ops.observe(folder, snap, devices, [], now + 1)
        s.stop()
        assert events() == ["故障", "故障", "修复", "恢复", "复测", "恢复"], events()

"""Out-of-process liveness probe, scheduled independently of the console."""

import argparse
import os
import time
from pathlib import Path

import httpx
from .operations import store, get, put, emit


def probe(folder, url="http://127.0.0.1:8800/api/live"):
    try:
        r = httpx.get(url, timeout=4, trust_env=False)
        ok = r.status_code == 200 and r.json() == {"ok": True}
    except (httpx.HTTPError, ValueError):
        ok = False
    now = int(time.time())
    with store(folder) as db:
        db.execute("BEGIN IMMEDIATE")
        state = get(db, "watch", {"count": 0, "down": False})
        count = 0 if ok else state["count"] + 1
        down = count >= 2
        if state["down"] != down:
            text = "控制台连续两次不可达" if down else "控制台已恢复"
            emit(db, now, "独立探针", "故障" if down else "恢复", text)
            print(text, flush=True)
        put(db, "watch", dict(at=now, count=count, down=down))
    return ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8800)
    parser.add_argument("--loop", action="store_true")
    args = parser.parse_args()
    folder = Path(os.environ.get("NESTOPS_DATA", Path.home() / ".local/share/nestops"))
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    while True:
        probe(folder, f"http://127.0.0.1:{args.port}/api/live")
        if not args.loop:
            break
        time.sleep(60)

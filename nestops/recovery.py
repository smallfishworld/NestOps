"""Server-side repair catalog. No user-provided paths, commands or endpoints."""

import hashlib
import os
import ssl
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import httpx
import yaml

COLLECTOR = "nestops-heartbeat.service"
PROXY = "home-mihomo.service"
TUNNEL = "cloudflared-home.service"
RECEIVER = "nestops-receiver.service"
CATALOG = {
    "restart-collector": (COLLECTOR, "重启 Ubuntu 采集器"),
    "start-collector": (COLLECTOR, "启动 Ubuntu 采集器"),
    "stop-collector": (COLLECTOR, "停止 Ubuntu 采集器"),
    "restart-tunnel": (TUNNEL, "重连 Cloudflare 隧道"),
    "proxy-local": (PROXY, "使用 Ubuntu 订阅回退"),
    "proxy-auto": (PROXY, "恢复 Mac 优先"),
    "restore-cert": (RECEIVER, "恢复接收端已信任证书"),
}
STRICT = set(CATALOG) - {"restart-collector", "start-collector"}


def atomic(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(content)
    os.replace(f.name, path)


def targets(folder, unit):
    if unit == PROXY:
        return [Path.home() / ".local/opt/home-mihomo/config.yaml"]
    if unit == RECEIVER:
        return [folder / "receiver.crt", folder / "receiver.key"]
    return []


def capture(folder, unit):
    return {
        path: path.read_bytes() if path.exists() else None
        for path in targets(folder, unit)
    }


def fingerprint(files):
    return tuple(
        hashlib.sha256(x).digest() if x is not None else None for x in files.values()
    )


def restore(files):
    for path, value in files.items():
        if value is None:
            path.unlink(missing_ok=True)
        else:
            atomic(path, value)


def backup(folder, files):
    if not files:
        return
    root = folder / "repair-backups"
    root.mkdir(mode=0o700, exist_ok=True)
    dest = root / uuid.uuid4().hex
    dest.mkdir(mode=0o700)
    for p, value in files.items():
        if value is not None:
            atomic(dest / p.name, value)


def proxy_config(raw, local):
    cfg = yaml.safe_load(raw)
    group = next(g for g in cfg["proxy-groups"] if g["name"] == "AUTO")
    if (
        group["type"] != "fallback"
        or group.get("use") != ["primary", "secondary"]
        or group.get("proxies", []) not in ([], ["Mac-proxy"])
    ):
        raise ValueError("Unsupported policy")
    group["proxies"] = [] if local else ["Mac-proxy"]
    return yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False).encode()


def prepare(folder, action, files):
    if action == "restore-cert":
        source = folder / "trusted-receiver"
        cert = source / "receiver.crt"
        key = source / "receiver.key"
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, key)
        subprocess.run(
            ["openssl", "x509", "-in", str(cert), "-noout", "-checkend", "86400"],
            check=True,
            capture_output=True,
            timeout=5,
        )
        return {p: (source / p.name).read_bytes() for p in files}
    if action.startswith("proxy-"):
        path = next(iter(files))
        data = proxy_config(files[path], action == "proxy-local")
        with tempfile.NamedTemporaryFile(dir=path.parent) as f:
            f.write(data)
            f.flush()
            subprocess.run(
                [
                    str(Path.home() / ".local/bin/mihomo-home"),
                    "-t",
                    "-d",
                    str(path.parent),
                    "-f",
                    f.name,
                ],
                capture_output=True,
                timeout=15,
                check=True,
            )
        return {path: data}
    return {}


async def verify_unit(unit, folder):
    if unit == TUNNEL:
        async with httpx.AsyncClient(trust_env=False, timeout=3) as c:
            r = await c.get("http://127.0.0.1:20241/ready")
            return r.status_code == 200 and r.json()["readyConnections"] > 0
    if unit == PROXY:
        async with httpx.AsyncClient(
            trust_env=False, proxy="http://127.0.0.1:18890", timeout=5
        ) as c:
            return (
                await c.get("https://www.gstatic.com/generate_204")
            ).status_code == 204
    if unit == RECEIVER:
        import ipaddress

        host = ipaddress.IPv4Address(
            (folder / "receiver.env").read_text().strip().split("=", 1)[1]
        )
        ctx = ssl.create_default_context(
            cafile=str(folder / "trusted-receiver/receiver.crt")
        )
        async with httpx.AsyncClient(trust_env=False, verify=ctx, timeout=3) as c:
            return (
                await c.post(f"https://{host}:8803/api/heartbeat")
            ).status_code == 401
    return False

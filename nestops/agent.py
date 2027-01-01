"""Standalone reporter. Requires psutil only. No remote command interface."""

import json, os, platform, socket, ssl, time, urllib.request, urllib.error
from pathlib import Path
import psutil

DATA = Path(os.environ.get("NESTOPS_DATA", Path(__file__).resolve().parent))
NAMES = {
    "Linux": [
        "sshd",
        "nginx",
        "cloudflared",
        "mihomo-home",
        "mcp-gateway",
        "hermes",
        "magpie",
    ],
    "Darwin": [
        "cloudflared",
        "frpc",
        "FRP 已建立连接",
        "反向 SSH 已建立连接",
        "autossh",
        "ssh",
        "RustDesk",
        "Tailscale",
        "verge-mihomo",
        "ollama",
    ],
    "Windows": [
        "tailscaled",
        "verge-mihomo",
        "clash-verge",
        "node",
        "RustDesk",
        "sshd",
        "frpc",
    ],
}
PORTS = {
    22,
    80,
    443,
    3389,
    7573,
    7897,
    8080,
    8781,
    8782,
    8783,
    8784,
    8800,
    8803,
    8888,
    11434,
    18888,
    18889,
    18890,
    20241,
}


def collect():
    names = set()
    for proc in psutil.process_iter(["name"]):
        names.add((proc.info["name"] or "").lower().removesuffix(".exe"))
    if platform.system() == "Darwin":
        for process in psutil.process_iter(["name"]):
            name = process.info["name"]
            if name not in ("frpc", "autossh"):
                continue
            try:
                targets = (
                    [process] if name == "frpc" else process.children(recursive=True)
                )
                if any(
                    c.status == "ESTABLISHED"
                    for p in targets
                    for c in p.net_connections("tcp")
                ):
                    names.add(
                        "frp 已建立连接" if name == "frpc" else "反向 ssh 已建立连接"
                    )
            except (OSError, psutil.Error):
                pass
    ports = []
    try:
        ports = sorted(
            {
                c.laddr.port
                for c in psutil.net_connections("tcp")
                if c.status == "LISTEN"
            }
            & PORTS
        )
    except (psutil.Error, OSError):
        pass
    if platform.system() == "Darwin":
        for port in [22, 8080, 8781, 8888, 11434, 20241]:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    ports.append(port)
            except OSError:
                pass
    temp = None
    try:
        temp = max(
            (
                x.current
                for k, v in psutil.sensors_temperatures().items()
                if k in ("coretemp", "k10temp", "cpu_thermal", "zenpower")
                for x in v
                if x.current is not None
            ),
            default=None,
        )
    except (AttributeError, OSError):
        pass
    net = psutil.net_io_counters()
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(str(Path.home()))
    return dict(
        system=platform.system()
        + " "
        + (
            platform.mac_ver()[0]
            if platform.system() == "Darwin"
            else platform.release()
        )
        + " · "
        + platform.machine(),
        cpu=psutil.cpu_percent(interval=0.5),
        memory=vm.percent,
        memory_gb=round(vm.total / 2**30, 1),
        disk=disk.percent,
        disk_gb=round(disk.total / 2**30, 1),
        uptime=max(0, int(time.time() - psutil.boot_time())),
        temperature=temp,
        interfaces={
            k: a.address
            for k, v in psutil.net_if_addrs().items()
            for a in v
            if a.family == socket.AF_INET
            and not a.address.startswith(("127.", "169.254."))
        },
        processes={n: n.lower() in names for n in NAMES.get(platform.system(), [])},
        ports=sorted(set(ports)),
        sent=net.bytes_sent,
        received=net.bytes_recv,
    )


def main():
    url = (DATA / "endpoint").read_text().strip()
    if not url.startswith("https://") and url != "http://127.0.0.1:8800":
        raise ValueError("HTTPS required")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if url.startswith("https://"):
        tls.load_verify_locations(cafile=str(DATA / "receiver.crt"))

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        NoRedirect(),
        urllib.request.HTTPSHandler(context=tls),
    )
    token = (DATA / "agent.key").read_text().strip()
    while True:
        try:
            req = urllib.request.Request(
                url + "/api/heartbeat",
                json.dumps(collect()).encode(),
                {
                    "Authorization": "Bearer " + token,
                    "Content-Type": "application/json",
                },
            )
            with opener.open(req, timeout=8) as result:
                result.read(64)
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise SystemExit(42)
            print("Receiver HTTP", exc.code, flush=True)
        except (OSError, psutil.Error) as exc:
            print("Retry", type(exc).__name__, flush=True)
        time.sleep(30)


if __name__ == "__main__":
    main()

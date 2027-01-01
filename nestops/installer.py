"""Authenticated template exports. No device credentials or shell input."""

import io
import json
import zipfile
from pathlib import Path

from fastapi import HTTPException, Request, Response

from .deploy import digest

BASE = Path(__file__).parent
ASSETS = json.loads((BASE / "assets.json").read_text())
TARGETS = {"Ubuntu": "linux-amd64", "macOS": "darwin-arm64", "Windows": "windows-amd64"}
CAT = {
    "agent": (
        "NestOps Agent",
        0,
        "安装 psutil，单独登记设备，配置 endpoint、receiver.crt 和 agent.key。",
        "https://github.com/smallfishworld/NestOps",
    ),
    "frp": (
        "FRP 客户端",
        0,
        "填写 frpc.toml 并确认服务端授权和映射端口。",
        "https://github.com/fatedier/frp",
    ),
    "cloudflared": (
        "Cloudflare Tunnel",
        0,
        "在控制台创建隧道并单独授权连接器。",
        "https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/",
    ),
    "mihomo": (
        "Clash · Mihomo",
        7890,
        "导入私人订阅，核对代理端口，再手动启用系统代理。",
        "https://github.com/MetaCubeX/mihomo",
    ),
    "mcp": (
        "Desktop Commander MCP",
        0,
        "安装 Node.js，按官方说明配置 stdio，核对目录权限。",
        "https://github.com/wonderwhy-er/DesktopCommanderMCP",
    ),
    "oauth": (
        "OAuth 网关",
        443,
        "恢复原网关与密钥，核对 HTTPS、回调地址和客户端授权。",
        "https://oauth.net/2/",
    ),
    "ssh": (
        "OpenSSH",
        22,
        "系统设置启用远程登录，配置密钥，在第二会话验证后再调整防火墙。",
        "https://www.openssh.com/",
    ),
    "nginx": (
        "Nginx",
        80,
        "按系统安装说明部署，先 nginx -t 再启用站点。",
        "https://nginx.org/en/download.html",
    ),
    "webssh": (
        "WebSSH",
        8888,
        "独立虚拟环境安装，只绑定回环，配置反代认证。",
        "https://github.com/huashengdun/webssh",
    ),
    "tailscale": (
        "Tailscale",
        0,
        "登录并批准设备，核对路由策略。",
        "https://tailscale.com/download",
    ),
    "rustdesk": (
        "RustDesk",
        0,
        "确认设备身份并授予屏幕录制和辅助控制权限。",
        "https://rustdesk.com/",
    ),
    "docker": (
        "Docker",
        0,
        "可选。确认虚拟化与用户权限，检查现有容器。",
        "https://docs.docker.com/get-docker/",
    ),
}
DEFAULTS = {
    "Ubuntu": "agent cloudflared mihomo mcp ssh nginx webssh oauth",
    "macOS": "agent frp mihomo ssh mcp tailscale rustdesk",
    "Windows": "agent mihomo mcp tailscale rustdesk",
}
START = {
    "Ubuntu": "systemd 用户服务，启用 linger 后可随系统启动",
    "macOS": "LaunchAgent，用户登录后启动",
    "Windows": "启动文件夹，用户登录后启动",
}


def catalog():
    return {
        device: dict(
            target=target,
            start=START[device],
            defaults=DEFAULTS[device].split(),
            items=[
                dict(
                    id=k,
                    title=v[0],
                    port=v[1],
                    note=v[2],
                    link=v[3],
                    version="0.5.0"
                    if k == "agent"
                    else ASSETS[target].get(k, {}).get("version"),
                )
                for k, v in CAT.items()
            ],
        )
        for device, target in TARGETS.items()
    }


def bundle(device, ids):
    if (
        device not in TARGETS
        or not ids
        or not set(ids) <= CAT.keys()
        or len(set(ids)) != len(ids)
    ):
        raise HTTPException(422)
    target = TARGETS[device]
    packages = {k: v for k, v in ASSETS[target].items() if k in ids}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(BASE / "deploy.py", "deploy.py")
        if "agent" in ids:
            packages["agent"] = dict(version="0.5.0", sha256=digest(BASE / "agent.py"))
            z.write(BASE / "agent.py", "agent.py")
            z.write(BASE / "startup.py", "startup.py")
        plan = dict(
            target=target,
            packages=packages,
            ports=sorted({CAT[k][1] for k in ids if CAT[k][1]}),
            selected=ids,
        )
        z.writestr("plan.json", json.dumps(plan, indent=2))
        lines = [
            device + " · " + target,
            "Python 3.11+。使用可信部署包。先执行 python deploy.py check，再执行 python deploy.py install。",
            "其余操作 reinstall / upgrade / verify / rollback / uninstall。每次替换整个受管组件集。配置保存在 ~/.nestops-managed/config。不要在运行中替换文件。",
            "启用前核对端口，不自动启动。Agent 配置完成后按需执行 python startup.py enable，停用执行 python startup.py disable。"
            + START[device]
            if "agent" in ids
            else "请按说明手动配置并启动。",
        ]
        for k in ids:
            title, port, note, link = CAT[k]
            lines.append(
                f"【{'文件安装' if k in packages else '人工配置'}】{title} · {port or '按配置'} · {note} {link}"
            )
        z.writestr("README.txt", "\n\n".join(lines))
    return buf.getvalue()


def install(api, require):
    @api.get("/api/installation")
    def templates(request: Request):
        require(request)
        return catalog()

    @api.get("/api/installation/{device}")
    def download(request: Request, device: str, items: str):
        require(request)
        return Response(
            bundle(device, items.split(",")),
            media_type="application/zip",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": f'attachment; filename="NestOps-{device}.zip"',
            },
        )

"""Portable installer. Execute locally from a trusted NestOps export."""

import argparse
import gzip
import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path.home() / ".nestops-managed"
COMMANDS = {
    "frp": ("frpc", "--version"),
    "mihomo": ("mihomo", "-v"),
    "cloudflared": ("cloudflared", "--version"),
}


def target():
    return (
        platform.system().lower()
        + "-"
        + {
            "x86_64": "amd64",
            "amd64": "amd64",
            "arm64": "arm64",
            "aarch64": "arm64",
        }.get(platform.machine().lower(), "unknown")
    )


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


SOURCES = {
    "frp": "fatedier/frp",
    "cloudflared": "cloudflare/cloudflared",
    "mihomo": "MetaCubeX/mihomo",
}


def preflight(plan):
    if sys.version_info < (3, 11) or target() != plan["target"]:
        raise ValueError("需要对应系统、架构和 Python 3.11+")
    if "agent" in plan["packages"]:
        import psutil  # noqa: F401
    for name, entry in plan["packages"].items():
        if name != "agent" and (
            name not in COMMANDS
            or not entry["url"].startswith(
                f"https://github.com/{SOURCES[name]}/releases/download/"
            )
        ):
            raise ValueError(name)
    for port in plan["ports"]:
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                print("端口占用或受限，启用前请调整配置", port)
    print(target(), "依赖检查通过。仅安装文件，不启动服务。")


def unpack(name, entry, stage):
    if name == "agent":
        output = stage / "agent.py"
        shutil.copyfile(HERE / "agent.py", output)
        if digest(output) != entry["sha256"]:
            raise ValueError("Agent SHA-256")
        return
    url = entry["url"]
    filename = url.split("/")[-1]
    source = HERE / filename
    archive = stage / "download"
    if source.is_file():
        shutil.copyfile(source, archive)
    else:
        with urllib.request.urlopen(url, timeout=45) as r, archive.open("wb") as f:
            if not r.url.startswith("https://"):
                raise ValueError("HTTPS required")
            shutil.copyfileobj(r, f)
    if digest(archive) != entry["sha256"]:
        raise ValueError(name + " SHA-256")
    binary = COMMANDS[name][0] + (".exe" if os.name == "nt" else "")
    output = stage / binary
    with output.open("wb") as f:
        if filename.endswith((".tgz", ".tar.gz")):
            with tarfile.open(archive) as t:
                member = next(
                    m for m in t if m.isfile() and Path(m.name).name == binary
                )
                with t.extractfile(member) as src:
                    shutil.copyfileobj(src, f)
        elif filename.endswith(".zip"):
            with zipfile.ZipFile(archive) as z:
                member = next(
                    m
                    for m in z.namelist()
                    if Path(m).name == binary
                    or (name == "mihomo" and m.endswith(".exe"))
                )
                with z.open(member) as src:
                    shutil.copyfileobj(src, f)
        elif filename.endswith(".gz"):
            with gzip.open(archive) as src:
                shutil.copyfileobj(src, f)
        else:
            with archive.open("rb") as src:
                shutil.copyfileobj(src, f)
    archive.unlink()
    output.chmod(0o700)


def verify(folder):
    manifest = json.loads((folder / "receipt.json").read_text())
    for file, expected in manifest["files"].items():
        if digest(folder / file) != expected:
            raise ValueError("损坏 " + file)
    for name, entry in manifest["packages"].items():
        if name == "agent":
            cmd = [
                sys.executable,
                "-I",
                "-c",
                "import runpy,sys; assert runpy.run_path(sys.argv[1])['collect']()",
                str(folder / "agent.py"),
            ]
        else:
            exe, flag = COMMANDS[name]
            cmd = [str(folder / (exe + (".exe" if os.name == "nt" else ""))), flag]
        result = subprocess.run(cmd, check=True, timeout=20, capture_output=True)
        if (
            name != "agent"
            and entry["version"].lstrip("v").encode()
            not in result.stdout + result.stderr
        ):
            raise ValueError(name + " version")
        print(name, entry["version"], "OK")


@contextmanager
def exclusive(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink():
        raise ValueError("禁止软链接")
    marker = root / ".nestops-v1"
    if not marker.exists():
        if any(root.iterdir()):
            raise ValueError("目录已有其他文件")
        marker.touch(exist_ok=False)
    lock = root / "busy"
    lock.mkdir()
    try:
        yield
    finally:
        lock.rmdir()


def apply(plan, action, root=ROOT):
    current, old = root / "current", root / "previous"
    if action == "check":
        return preflight(plan)
    if action in ("install", "upgrade", "reinstall") and not plan["packages"]:
        raise ValueError("仅人工配置，请查阅 README.txt")
    with exclusive(root):
        if action == "verify":
            return verify(current)
        if action == "uninstall":
            for path in (old, current):
                if path.exists():
                    shutil.rmtree(path)
            return
        if action == "rollback":
            verify(old)
        else:
            preflight(plan)
        (root / "config").mkdir(mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / "candidate"
            backup = Path(tmp) / "saved"
            if action == "rollback":
                old.rename(stage)
            else:
                stage.mkdir()
                for name, entry in plan["packages"].items():
                    unpack(name, entry, stage)
                files = {f.name: digest(f) for f in stage.iterdir()}
                (stage / "receipt.json").write_text(
                    json.dumps(dict(files=files, packages=plan["packages"]))
                )
                verify(stage)
            # Keep the last working copy outside the disposable staging tree.
            if old.exists():
                old.rename(backup)
            try:
                if current.exists():
                    current.rename(old)
                try:
                    stage.rename(current)
                    try:
                        verify(current)
                    except BaseException:
                        current.rename(stage)
                        raise
                except BaseException:
                    if old.exists():
                        old.rename(current)
                    raise
            except BaseException:
                if backup.exists():
                    backup.rename(old)
                elif action == "rollback" and stage.exists():
                    stage.rename(old)
                raise
            print(current)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=[
            "check",
            "install",
            "reinstall",
            "upgrade",
            "verify",
            "rollback",
            "uninstall",
        ],
    )
    args = parser.parse_args()
    apply(json.loads((HERE / "plan.json").read_text(encoding="utf8")), args.action)

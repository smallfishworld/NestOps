"""Opt-in login startup for the managed reporter only."""

import argparse
import os
import platform
import plistlib
import subprocess
import sys
from pathlib import Path


def main(enable):
    home = Path.home()
    root = home / ".nestops-managed"
    config = root / "config"
    agent = root / "current/agent.py"
    python = sys.executable
    if enable:
        import psutil  # noqa: F401

        for p in [
            agent,
            config / "agent.key",
            config / "receiver.crt",
            config / "endpoint",
        ]:
            if not p.is_file():
                raise FileNotFoundError(p)
    label = "local.nestops.managed"
    if platform.system() == "Darwin":
        path = home / "Library/LaunchAgents" / (label + ".plist")
        content = plistlib.dumps(
            dict(
                Label=label,
                ProgramArguments=[python, str(agent)],
                EnvironmentVariables={"NESTOPS_DATA": str(config)},
                RunAtLoad=True,
            )
        )
    elif os.name == "nt":
        path = (
            Path(os.environ["APPDATA"])
            / "Microsoft/Windows/Start Menu/Programs/Startup/NestOpsManaged.cmd"
        )
        if any(x in python + str(root) for x in "%!\r\n"):
            raise ValueError("unsupported path")
        content = f'@echo off\r\nset "NESTOPS_DATA={config}"\r\nstart "" "{Path(python).with_name("pythonw.exe")}" "{agent}"\r\n'.encode(
            "mbcs"
        )
    else:
        path = home / ".config/systemd/user/nestops-managed.service"
        if any(x in python + str(root) for x in '%$"\\\r\n'):
            raise ValueError("unsupported path")
        content = f'[Unit]\nDescription=NestOps managed reporter\n[Service]\nEnvironment="NESTOPS_DATA={config}"\nExecStart="{python}" "{agent}"\nRestart=on-failure\nRestartPreventExitStatus=42\n[Install]\nWantedBy=default.target\n'.encode()
    if path.exists() and path.read_bytes() != content:
        raise ValueError("已有不同的启动项")
    if enable and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(content)
    if path.exists() and platform.system() == "Linux":
        subprocess.run(
            ["systemctl", "--user", "enable" if enable else "disable", path.name],
            check=True,
        )
    if not enable:
        path.unlink(missing_ok=True)
    print("下次登录生效", path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["enable", "disable"])
    main(parser.parse_args().action == "enable")

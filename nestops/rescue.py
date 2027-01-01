"""Standalone recovery CLI. Copy this file and compatible wheels off the host."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sqlite3
import tempfile
import zipfile
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"NestOps06"
IDS = ("Ubuntu", "macOS", "Windows")
PRIVATE = [
    ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
]
PUBLIC = (
    "services.json",
    "history.sqlite",
    "operations.sqlite",
    "repair.sqlite",
    "receiver.crt",
    "trusted-receiver/receiver.crt",
)
SECRET = (
    "checks.json",
    "devices.sqlite",
    "receiver.env",
    "console.env",
    "endpoint",
    "agent.key",
    "admin.key",
    "receiver.key",
    "trusted-receiver/receiver.key",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def key(password, salt):
    if len(password) < 14:
        raise ValueError("口令至少 14 个字符")
    return Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(password.encode())


def seal(data, password, kind):
    salt = os.urandom(16)
    nonce = os.urandom(12)
    header = MAGIC + kind + salt + nonce
    return header + AESGCM(key(password, salt)).encrypt(nonce, data, header)


def unlock(blob, password, kind):
    if not blob.startswith(MAGIC + kind):
        raise ValueError("格式或类型不匹配")
    n = len(MAGIC) + 1
    header = blob[: n + 28]
    return AESGCM(key(password, header[n : n + 16])).decrypt(
        header[-12:], blob[n + 28 :], header
    )


def snapshot(path):
    if path.suffix != ".sqlite":
        return path.read_bytes()
    with (
        closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as src,
        closing(sqlite3.connect(":memory:")) as dest,
    ):
        src.backup(dest)
        if dest.execute("pragma integrity_check").fetchone() != ("ok",):
            raise ValueError("SQLite integrity")
        return dest.serialize()


def collect(data, release, private=False):
    files = {}
    for name in SECRET if private else PUBLIC:
        p = data / name
        if p.is_file():
            if not p.resolve().is_relative_to(data.resolve()):
                raise ValueError("外部路径")
            files["data/" + name] = snapshot(p)
    if not private:
        for row in json.loads(files["data/services.json"]):
            if set(row) - {
                "device",
                "name",
                "host",
                "port",
                "url",
                "proxy_port",
                "startup",
                "via",
                "depends",
                "expected",
            }:
                raise ValueError("清单包含未知字段")
            url = urlsplit(row.get("url") or "")
            if url.username or url.password or url.query or url.fragment:
                raise ValueError("清单 URL 含敏感字段")
        for mask in (
            "nestops/*.py",
            "nestops/assets.json",
            "web/dist/index.html",
            "web/dist/assets/*.js",
            "web/dist/assets/*.css",
            "requirements.txt",
        ):
            for p in release.glob(mask):
                if p.is_file() and p.resolve().is_relative_to(release.resolve()):
                    files[p.relative_to(release).as_posix()] = p.read_bytes()
    return files


def pack(files, identity, password, kind):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, value in files.items():
            z.writestr(name, value)
        z.writestr(
            "manifest.json",
            json.dumps(
                {
                    "version": "0.6.0",
                    "id": identity,
                    "files": {k: sha(v) for k, v in files.items()},
                }
            ),
        )
    return seal(buf.getvalue(), password, kind)


def unpack(blob, password, kind):
    with zipfile.ZipFile(io.BytesIO(unlock(blob, password, kind))) as z:
        meta = json.loads(z.read("manifest.json"))
        files = {}
        for name, digest in meta["files"].items():
            if not re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*", name) or any(
                x in (".", "..") for x in name.split("/")
            ):
                raise ValueError("非法路径")
            value = z.read(name)
            if sha(value) != digest:
                raise ValueError("摘要不匹配")
            files[name] = value
        return meta["id"], files


def publish(files, out):
    if out.exists() or out.is_symlink():
        raise FileExistsError(out)
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp) / "new"
        stage.mkdir(mode=0o700)
        for name, value in files.items():
            p = stage / name
            p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            p.write_bytes(value)
            p.chmod(0o600)
            if sha(p.read_bytes()) != sha(value):
                raise OSError("写入校验失败")
        stage.rename(out)


def restore(blob, password, out, credentials=None):
    identity, files = unpack(blob, password, b"C")
    if credentials:
        other, private = unpack(*credentials, b"S")
        if other != identity:
            raise ValueError("快照不匹配")
        files.update(private)
    publish(files, out)


def offline_kit(release):
    """Keep the bootstrap environment outside the encrypted payload."""
    if not (release / "wheels").is_dir():
        return {}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.write(release / "requirements.txt", "requirements.txt")
        for p in sorted((release / "wheels").glob("*.whl")):
            if p.is_file() and not p.is_symlink():
                z.write(p, "wheels/" + p.name)
    return {"offline.zip": buf.getvalue()}


def rotate(dest):
    buckets = [set(), set(), set()]
    for p in sorted(dest.glob("nestops-*"), reverse=True):
        if p.is_symlink() or not re.fullmatch(
            r"nestops-\d{8}T\d{6}-[0-9a-f]{16}", p.name
        ):
            continue
        if not p.is_dir() or (set(x.name for x in p.iterdir()) - {"offline.zip"}) != {
            "config.nest",
            "credentials.nest",
            "rescue.py",
        }:
            continue
        date = datetime.strptime(p.name[8:23], "%Y%m%dT%H%M%S")
        keep = False
        for seen, limit, fmt in zip(buckets, (7, 4, 12), ("%Y%m%d", "%G%V", "%Y%m")):
            period = date.strftime(fmt)
            if len(seen) < limit and period not in seen:
                keep = True
                seen.add(period)
        if not keep:
            shutil.rmtree(p)


def backup(data, release, dest, password, secret, mirror=None, prune=False):
    if password == secret:
        raise ValueError("请分别设置两份口令")
    identity = secrets.token_hex(8)
    name = datetime.now(timezone.utc).strftime("nestops-%Y%m%dT%H%M%S-") + identity
    files = {"rescue.py": Path(__file__).read_bytes(), **offline_kit(release)}
    for private, k, filename, pw in [
        (False, b"C", "config.nest", password),
        (True, b"S", "credentials.nest", secret),
    ]:
        files[filename] = pack(collect(data, release, private), identity, pw, k)
        unpack(files[filename], pw, k)
    targets = [dest]
    if mirror:
        if not mirror.is_dir() or mirror.resolve() == dest.resolve():
            raise ValueError("请先挂载独立副本目录")
        targets.append(mirror)
    for base in targets:
        publish(files, base / name)
    if prune:
        for base in targets:
            rotate(base)
    return dest / name


def lan(value):
    try:
        return any(ipaddress.IPv4Address(value) in net for net in PRIVATE)
    except ValueError:
        return False


def inventory(data):
    rows = json.loads((data / "services.json").read_bytes())
    found = {}
    for device in IDS:
        hosts = {
            r.get("host") for r in rows if r["device"] == device and lan(r.get("host"))
        }
        if len(hosts) != 1:
            raise ValueError(device + " 无唯一局域网地址")
        found[device] = hosts.pop()
    if len(set(found.values())) != 3:
        raise ValueError("原地址冲突")
    return found


def plan(data, new, cidr, gateway):
    old = inventory(data)
    net = ipaddress.IPv4Network(cidr)
    if not any(net.subnet_of(n) for n in PRIVATE) or set(new) != set(IDS):
        raise ValueError("需要私有 IPv4 网段和三个设备")
    hosts = [*new.values(), gateway]
    if (
        not all(isinstance(h, str) for h in hosts)
        or len(set(hosts)) != 4
        or any(
            ipaddress.IPv4Address(h) not in net
            or ipaddress.IPv4Address(h) in (net.network_address, net.broadcast_address)
            for h in hosts
        )
    ):
        raise ValueError("地址冲突或超出可用范围")
    rows = json.loads((data / "services.json").read_bytes())
    probes = [
        dict(device=r["device"], name=r["name"], port=r["port"])
        for r in rows
        if r.get("host") in old.values() and r.get("host") == old.get(r["device"])
    ]
    result = dict(
        old=old,
        new=new,
        cidr=cidr,
        gateway=gateway,
        probes=probes,
        source=sha((data / "services.json").read_bytes()),
    )
    result["confirm"] = sha(json.dumps(result, sort_keys=True).encode())[:16]
    return result


def rewrite(files, old, new):
    mapping = {v: new[k] for k, v in old.items()}
    pattern = re.compile(
        r"(?<![\w.])(?:" + "|".join(map(re.escape, mapping)) + r")(?![\w.])"
    )

    def sub(text):
        return pattern.sub(lambda m: mapping[m.group()], text)

    for filename in ("services.json", "checks.json"):
        name = "data/" + filename
        if name not in files:
            continue
        rows = json.loads(files[name])
        for r in rows:
            if "host" in r:
                r["host"] = mapping.get(r["host"], r["host"])
            for field in ("url", "proxy"):
                if isinstance(r.get(field), str):
                    url = urlsplit(r[field])
                    if url.hostname in mapping:
                        r[field] = url._replace(
                            netloc=url.netloc.replace(
                                url.hostname, mapping[url.hostname]
                            )
                        ).geturl()
        files[name] = json.dumps(rows, ensure_ascii=False, indent=2).encode()
    for name in ("data/receiver.env", "data/console.env", "data/endpoint"):
        if name in files:
            lines = files[name].decode().splitlines(True)
            files[name] = "".join(
                sub(line)
                if name == "data/endpoint"
                or line.split("=")[0]
                in ("NESTOPS_BIND", "NO_PROXY", "no_proxy", "HTTPS_PROXY", "HTTP_PROXY")
                else line
                for line in lines
            ).encode()


def migrate(data, release, proposal, confirm, out, password, secret):
    actual = plan(data, proposal["new"], proposal["cidr"], proposal["gateway"])
    if actual != proposal or confirm != actual["confirm"]:
        raise ValueError("计划过期或确认码不匹配")
    saved = backup(data, release, out.parent / "snapshots", password, secret)
    print("安全副本", saved)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        copy = Path(tmp) / "restore"
        restore(
            (saved / "config.nest").read_bytes(),
            password,
            copy,
            ((saved / "credentials.nest").read_bytes(), secret),
        )
        files = {
            p.relative_to(copy).as_posix(): p.read_bytes()
            for p in copy.rglob("*")
            if p.is_file()
        }
    if sha(files["data/services.json"]) != actual["source"]:
        raise ValueError("清单已变化")
    rewrite(files, actual["old"], actual["new"])
    failed = []
    for item in actual["probes"]:
        try:
            with socket.create_connection(
                (actual["new"][item["device"]], item["port"]), timeout=3
            ):
                pass
            print(item["device"], item["port"], "OK")
        except OSError:
            failed.append((item["device"], item["port"]))
    if failed:
        raise ConnectionError(f"停止发布，原配置保留 {failed}")
    publish(files, out)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    for command in ("backup", "migrate", "restore", "restore-secrets"):
        p = sub.add_parser(command)
        p.add_argument("source", type=Path)
        p.add_argument("out", type=Path)
        if command == "restore-secrets":
            continue
        if command == "restore":
            p.add_argument("--credentials", type=Path)
        else:
            p.add_argument(
                "--release", type=Path, default=Path(__file__).resolve().parents[1]
            )
            if command == "backup":
                p.add_argument("--mirror", type=Path)
                p.add_argument("--rotate", action="store_true")
            else:
                p.add_argument("--plan", type=Path, required=True)
                p.add_argument("--confirm", required=True)
    a = parser.parse_args()
    if a.action == "restore-secrets":
        _, files = unpack(a.source.read_bytes(), getpass("凭据包口令 > "), b"S")
        publish(files, a.out)
        print("凭据已恢复到独立目录", a.out)
        return
    pw = getpass("常规包口令 > ")
    if a.action == "restore":
        creds = (
            (a.credentials.read_bytes(), getpass("凭据包口令 > "))
            if a.credentials
            else None
        )
        restore(a.source.read_bytes(), pw, a.out, creds)
    else:
        secret = getpass("凭据包口令 > ")
        if pw != getpass("重复常规包口令 > ") or secret != getpass("重复凭据包口令 > "):
            raise ValueError("两次输入不同")
        if a.action == "backup":
            print(backup(a.source, a.release, a.out, pw, secret, a.mirror, a.rotate))
        else:
            migrate(
                a.source,
                a.release,
                json.loads(a.plan.read_bytes()),
                a.confirm,
                a.out,
                pw,
                secret,
            )
    print("完成", a.out)


if __name__ == "__main__":
    main()

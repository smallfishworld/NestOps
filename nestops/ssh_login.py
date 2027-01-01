"""Authenticate against local OpenSSH. No shell, forwarding or client key lookup."""

import base64, socket
from pathlib import Path
import paramiko


def verify(user, password):
    try:
        kind, encoded, *_ = (
            Path("/etc/ssh/ssh_host_ed25519_key.pub").read_text().split()
        )
        expected = paramiko.PKey.from_type_string(kind, base64.b64decode(encoded))
        with (
            socket.create_connection(("127.0.0.1", 22), timeout=4) as sock,
            paramiko.Transport(sock) as transport,
        ):
            transport.banner_timeout = 5
            transport.auth_timeout = 8
            transport.connect(hostkey=expected)
            transport.auth_password(user, password, fallback=False)
            return transport.is_authenticated()
    except (OSError, paramiko.SSHException, ValueError, EOFError):
        return False

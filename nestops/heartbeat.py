"""Minimal local reporter. Only the server's loopback endpoint is trusted."""

import time
import httpx
from .access import DATA


def main():
    token = (DATA / "agent.key").read_text().strip()
    with httpx.Client(trust_env=False, timeout=5) as client:
        while True:
            try:
                response = client.post(
                    "http://127.0.0.1:8800/api/heartbeat",
                    headers={"Authorization": "Bearer " + token},
                )
                if response.status_code == 401:
                    raise SystemExit(42)
                response.raise_for_status()
            except httpx.HTTPError:
                print("Heartbeat failed, retrying", flush=True)
            time.sleep(30)


if __name__ == "__main__":
    main()

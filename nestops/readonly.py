"""MCP stdio server. The only data source is a pre-redacted projection."""

import json
import os
from pathlib import Path
import sys
import time

TOOLS = {
    "health": "三机心跳、检测数和故障数量",
    "topology": "设备、匿名服务编号、传输方式和依赖关系",
    "history": "24 小时可用率、成功延迟、流量与估计故障秒数，24 个时间桶",
    "diagnosis": "根因推断、可达性证据与排查建议",
}
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def answer(msg, path):
    if not isinstance(msg, dict):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid request"},
        }
    if "id" not in msg:
        return None
    result = {"jsonrpc": "2.0", "id": msg["id"]}

    def error(code, text):
        return {**result, "error": {"code": code, "message": text}}

    method = msg.get("method")
    p = msg.get("params", {})
    if msg.get("jsonrpc") != "2.0" or not isinstance(p, dict):
        return error(-32600, "Invalid request")
    if method == "initialize":
        version = p.get("protocolVersion")
        data = {
            "protocolVersion": version if version in VERSIONS else VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "nestops-readonly", "version": "1.0.0"},
        }
    elif method == "ping":
        data = {}
    elif method == "tools/list":
        data = {
            "tools": [
                {
                    "name": k,
                    "description": desc,
                    "inputSchema": {
                        "type": "object",
                        "properties": {},
                        "additionalProperties": False,
                    },
                    "annotations": {
                        "readOnlyHint": True,
                        "destructiveHint": False,
                        "openWorldHint": False,
                    },
                }
                for k, desc in TOOLS.items()
            ]
        }
    elif method == "tools/call":
        name = p.get("name")
        if (
            not isinstance(name, str)
            or name not in TOOLS
            or p.get("arguments", {}) != {}
            or set(p) - {"name", "arguments", "_meta"}
        ):
            return error(-32602, "Unknown tool or invalid arguments")
        try:
            projection = json.loads(path.read_bytes())
            age = time.time() - projection["at"]
            out = {
                "at": projection["at"],
                "stale": not 0 <= age <= 150,
                "data": projection[name],
            }
        except (OSError, ValueError, KeyError, TypeError):
            return error(-32001, "Snapshot unavailable")
        data = {
            "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
            "isError": False,
        }
    else:
        return error(-32601, "Method not found")
    return {**result, "result": data}


def main():
    folder = Path(os.environ.get("NESTOPS_DATA", Path.home() / ".local/share/nestops"))
    for line in sys.stdin.buffer:
        try:
            response = answer(json.loads(line), folder / "readonly.json")
        except (ValueError, RecursionError):
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
        if response is not None:
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()

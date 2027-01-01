"""Application-level checks. Keep credentials and RPC response bodies out of snapshots."""

import asyncio, json, ssl, time
from pathlib import Path
import httpx


async def mcp(url, headers, proxy=None):
    headers = {**headers, "Accept": "application/json, text/event-stream"}
    async with httpx.AsyncClient(trust_env=False, proxy=proxy, timeout=9) as client:

        async def send(method, params, number=None):
            body = {"jsonrpc": "2.0", "method": method, "params": params}
            if number:
                body["id"] = number
            async with client.stream("POST", url, headers=headers, json=body) as res:
                res.raise_for_status()
                if "mcp-session-id" in res.headers:
                    headers["Mcp-Session-Id"] = res.headers["mcp-session-id"]
                if number is None:
                    return
                async for line in res.aiter_lines():
                    line = line.removeprefix("data:").strip()
                    if not line.startswith("{"):
                        continue
                    obj = json.loads(line)
                    if obj.get("id") == number:
                        return obj["result"]
                raise ValueError("Missing result")

        try:
            await send(
                "initialize",
                dict(
                    protocolVersion="2025-03-26",
                    capabilities={},
                    clientInfo=dict(name="NestOps", version="0.3"),
                ),
                1,
            )
            await send("notifications/initialized", {})
            tools = (await send("tools/list", {}, 2))["tools"]
            if not any(t["name"] == "get_config" for t in tools):
                raise ValueError()
            result = await send("tools/call", dict(name="get_config", arguments={}), 3)
            if result.get("isError") or not result.get("content"):
                raise ValueError()
            return f"{len(tools)} 工具 · get_config 成功"
        finally:
            if "Mcp-Session-Id" in headers:
                try:
                    await client.delete(url, headers=headers, timeout=3)
                except httpx.HTTPError:
                    pass


async def check(item):
    kind = item["type"]
    if kind == "mcp":
        url = item["url"]
        if not url.startswith("https://"):
            raise ValueError()
        return await mcp(url, item["headers"], item.get("proxy"))
    if kind == "mihomo":
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=item["socket"]),
            base_url="http://localhost",
        ) as c:
            group = (await c.get("/proxies/AUTO")).raise_for_status().json()
            pools = (
                (await c.get("/providers/proxies"))
                .raise_for_status()
                .json()["providers"]
            )
            parts = [group["now"]]
            for key in ("primary", "secondary"):
                nodes = pools[key]["proxies"]
                healthy = [
                    n
                    for n in nodes
                    if n.get("alive")
                    and n.get("history")
                    and n["history"][-1]["delay"] > 0
                ]
                delay = min((n["history"][-1]["delay"] for n in healthy), default=None)
                parts.append(
                    f"{key} {len(healthy)}/{len(nodes)} 最低 {delay or '—'} ms"
                )
            return " · ".join(parts)
    async with httpx.AsyncClient(
        trust_env=False, proxy=item.get("proxy"), headers={"User-Agent": "NestOps/0.3"}
    ) as client:
        r = await client.get(item["url"])
        r.raise_for_status()
        if kind == "tunnel":
            count = int(r.json()["readyConnections"])
            if count < 1:
                raise ValueError()
            return f"{count} 条就绪连接"
        if kind == "oauth":
            if not all(
                r.json().get(k)
                for k in ("issuer", "authorization_endpoint", "token_endpoint")
            ):
                raise ValueError()
            stream = r.extensions["network_stream"]
            cert = stream.get_extra_info("ssl_object").getpeercert()
            days = int(
                (ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) / 86400
            )
            return f"元数据完整 · 边缘证书剩余 {days} 天"
        return f"HTTP {r.status_code}"


async def sample(folder, previous):
    path = folder / "checks.json"
    if not path.exists():
        return []

    async def run(item):
        start = time.monotonic()
        try:
            async with asyncio.timeout(25):
                detail = await check(item)
            ok = True
        except httpx.HTTPStatusError as exc:
            detail = f"HTTP {exc.response.status_code}"
            ok = False
        except Exception as exc:
            detail = type(exc).__name__
            ok = False
        name = item["name"]
        past = next((d["events"] for d in previous if d["name"] == name), [])
        if not past or past[0]["detail"] != detail:
            past = [dict(at=int(time.time()), detail=detail), *past][:10]
        return dict(
            name=name,
            kind=item["type"],
            device=item.get("device"),
            root=item.get("root"),
            depends=item.get("depends", []),
            detail=detail,
            ok=ok,
            ms=round((time.monotonic() - start) * 1000),
            events=past,
        )

    return await asyncio.gather(*(run(x) for x in json.loads(path.read_text())))

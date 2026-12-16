"""Minimal async Solana JSON-RPC client (only the read calls the bot needs)."""
from __future__ import annotations

import asyncio
import itertools

import httpx


class RpcError(Exception):
    pass


class SolanaRpc:
    def __init__(self, url: str, timeout: float = 20.0) -> None:
        self.url = url
        self._ids = itertools.count(1)
        self._client = httpx.AsyncClient(timeout=timeout, headers={"User-Agent": "solwatch-bot/0.1"})

    async def close(self) -> None:
        await self._client.aclose()

    async def call(self, method: str, params: list, retries: int = 3):
        payload = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
        delay = 1.0
        for attempt in range(retries):
            try:
                resp = await self._client.post(self.url, json=payload)
                if resp.status_code == 429:  # RPC công khai bị giới hạn tốc độ: chờ rồi thử lại
                    raise RpcError("429 rate limited")
                resp.raise_for_status()
                data = resp.json()
                if "error" in data:
                    raise RpcError(str(data["error"]))
                return data.get("result")
            except (httpx.HTTPError, RpcError, ValueError):
                if attempt == retries - 1:
                    raise
                await asyncio.sleep(delay)
                delay *= 2
        return None

    async def signatures(self, wallet: str, until: str | None, limit: int = 20) -> list[dict]:
        opts: dict = {"limit": limit, "commitment": "confirmed"}
        if until:
            opts["until"] = until
        return await self.call("getSignaturesForAddress", [wallet, opts]) or []

    async def transaction(self, signature: str) -> dict | None:
        return await self.call(
            "getTransaction",
            [signature, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0, "commitment": "confirmed"}],
        )

    async def balance_sol(self, wallet: str) -> float:
        result = await self.call("getBalance", [wallet, {"commitment": "confirmed"}])
        return (result or {}).get("value", 0) / 1e9

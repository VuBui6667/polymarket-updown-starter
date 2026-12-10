"""Spot price feed from Binance public trades (no key). Keeps the last price and a short history."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque

log = logging.getLogger("feed")
BINANCE_WS = "wss://stream.binance.com:9443/ws/{sym}@trade"


class PriceFeed:
    def __init__(self, asset: str, history_s: int = 900):
        self.symbol = f"{asset.lower()}usdt"
        self.last: float | None = None
        self.last_ts: float = 0.0
        self.hist: deque[tuple[float, float]] = deque()
        self.history_s = history_s

    def on_price(self, px: float, ts: float | None = None) -> None:
        ts = ts or time.time()
        self.last, self.last_ts = px, ts
        self.hist.append((ts, px))
        while self.hist and self.hist[0][0] < ts - self.history_s:
            self.hist.popleft()

    def price_at(self, ts: float) -> float | None:
        """Last trade price at or before ts (None if history does not reach back that far)."""
        best = None
        for t, p in self.hist:
            if t > ts:
                break
            best = p
        return best

    def stale(self, max_age_s: float = 3.0) -> bool:
        return self.last is None or time.time() - self.last_ts > max_age_s

    async def run(self) -> None:
        import websockets
        while True:
            try:
                async with websockets.connect(BINANCE_WS.format(sym=self.symbol), ping_interval=15) as ws:
                    async for raw in ws:
                        m = json.loads(raw)
                        self.on_price(float(m["p"]), m["T"] / 1000)
            except Exception as e:
                log.warning("feed reconnect: %s", e)
                await asyncio.sleep(1)

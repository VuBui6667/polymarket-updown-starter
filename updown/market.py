"""Round discovery (Gamma API) and a live order book (public CLOB market WebSocket). Read-only, no keys needed."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import urllib.request
from dataclasses import dataclass, field

log = logging.getLogger("market")
GAMMA = "https://gamma-api.polymarket.com"
WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
LENGTH_S = {"5m": 300, "15m": 900, "1h": 3600}


def round_start(now: float, interval: str) -> int:
    """Start timestamp of the round that contains `now`."""
    n = LENGTH_S[interval]
    return int(now // n * n)


def round_slug(asset: str, interval: str, start: int) -> str:
    return f"{asset.lower()}-updown-{interval}-{start}"


def get_json(url: str, timeout: float = 10.0, tries: int = 3):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "updown-starter/0.1"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except Exception as e:  # network errors are retried, then reported as None
            log.debug("GET %s failed: %s", url, e)
            time.sleep(0.5 * (k + 1))
    return None


@dataclass
class Round:
    asset: str
    interval: str
    start: int
    slug: str
    condition_id: str
    tokens: dict[str, str]                 # "Up"/"Down" -> CLOB token id
    tick: float = 0.01

    @property
    def end(self) -> int:
        return self.start + LENGTH_S[self.interval]


def parse_event(asset: str, interval: str, start: int, events) -> Round | None:
    if not events:
        return None
    m = events[0]["markets"][0]
    try:
        ids, outs = json.loads(m["clobTokenIds"]), json.loads(m["outcomes"])
    except (KeyError, TypeError, ValueError):
        return None
    if sorted(outs) != ["Down", "Up"]:
        return None
    return Round(asset, interval, start, round_slug(asset, interval, start), m.get("conditionId", ""),
                 dict(zip(outs, ids)), float(m.get("orderPriceMinTickSize") or 0.01))


def find_round(asset: str, interval: str, start: int) -> Round | None:
    slug = round_slug(asset, interval, start)
    return parse_event(asset, interval, start, get_json(f"{GAMMA}/events?slug={slug}"))


@dataclass
class Book:
    bids: dict[float, float] = field(default_factory=dict)   # price -> size
    asks: dict[float, float] = field(default_factory=dict)
    ts: float = 0.0

    def best_ask(self) -> tuple[float, float] | None:
        live = [(p, s) for p, s in self.asks.items() if s > 0]
        return min(live) if live else None

    def best_bid(self) -> tuple[float, float] | None:
        live = [(p, s) for p, s in self.bids.items() if s > 0]
        return max(live) if live else None


class BookStream:
    """Keeps a Book per token id from the public market channel. Reconnects forever."""

    def __init__(self, token_ids: list[str]):
        self.token_ids = token_ids
        self.books: dict[str, Book] = {t: Book() for t in token_ids}
        self._stop = False

    def apply(self, msg: dict) -> None:
        tid = msg.get("asset_id")
        if tid not in self.books:
            return
        b = self.books[tid]
        if msg.get("event_type") == "book":
            b.bids = {float(x["price"]): float(x["size"]) for x in msg.get("bids", [])}
            b.asks = {float(x["price"]): float(x["size"]) for x in msg.get("asks", [])}
        elif msg.get("event_type") == "price_change":
            for ch in msg.get("changes", []):
                side = b.bids if ch.get("side") == "BUY" else b.asks
                side[float(ch["price"])] = float(ch["size"])
        b.ts = time.time()

    async def run(self) -> None:
        import websockets
        while not self._stop:
            try:
                async with websockets.connect(WS_URL, ping_interval=10) as ws:
                    await ws.send(json.dumps({"assets_ids": self.token_ids, "type": "market"}))
                    async for raw in ws:
                        data = json.loads(raw)
                        for msg in data if isinstance(data, list) else [data]:
                            self.apply(msg)
            except Exception as e:
                log.warning("book stream reconnect: %s", e)
                await asyncio.sleep(1)

    def stop(self) -> None:
        self._stop = True


def parse_result(events) -> str | None:
    """'Up' / 'Down' once the round is resolved (an outcome price >= 0.99), else None."""
    if not events:
        return None
    m = events[0]["markets"][0]
    try:
        prices = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
        outs = json.loads(m.get("outcomes") or "[]")
    except (TypeError, ValueError):
        return None
    for o, p in zip(outs, prices):
        if p >= 0.99:
            return o
    return None


def round_result(slug: str) -> str | None:
    return parse_result(get_json(f"{GAMMA}/events?slug={slug}"))

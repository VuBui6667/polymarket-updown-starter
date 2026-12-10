"""Order execution. DryExecutor simulates against the live book; LiveExecutor uses the official SDK.

Your private key stays in YOUR .env and is only handed to the SDK. It is never logged or sent anywhere else.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def price_to_tick(p: float, tick: float = 0.01) -> float:
    """Round a price DOWN to the tick, so a cap is never exceeded."""
    return round(math.floor(p / tick + 1e-9) * tick, 4)


@dataclass
class Fill:
    ok: bool
    shares: float = 0.0
    cost: float = 0.0
    status: str = ""
    order_id: str | None = None


class DryExecutor:
    """Fills FAK buys against a snapshot of the asks, at or below the cap."""

    async def buy(self, token_id: str, usd: float, max_price: float, asks: dict[float, float]) -> Fill:
        cap = price_to_tick(max_price)
        shares = cost = 0.0
        for px in sorted(p for p, s in asks.items() if s > 0 and p <= cap):
            take = min(asks[px], (usd - cost) / px)
            shares, cost = shares + take, cost + take * px
            if cost >= usd - 1e-9:
                break
        return Fill(shares > 0, round(shares, 4), round(cost, 4), "dry" if shares else "unfilled")


class LiveExecutor:  # pragma: no cover - needs a funded wallet
    def __init__(self, client):
        self.client = client

    @classmethod
    async def create(cls, private_key: str, funder: str) -> "LiveExecutor":
        from polymarket import AsyncSecureClient          # pip install polymarket-client
        return cls(await AsyncSecureClient.create(private_key=private_key, wallet=funder))

    async def buy(self, token_id: str, usd: float, max_price: float, asks=None) -> Fill:
        px = price_to_tick(max_price)
        try:
            r = await self.client.place_market_order(token_id=token_id, side="BUY", amount=f"{usd:.2f}",
                                                     max_price=f"{px:.2f}", order_type="FAK")
        except Exception as e:
            return Fill(False, status="unfilled" if "no orders found" in repr(e) else f"error: {e!r}"[:200])
        making, taking = float(getattr(r, "making_amount", 0) or 0), float(getattr(r, "taking_amount", 0) or 0)
        return Fill(taking > 0, shares=taking, cost=making, status=str(getattr(r, "status", "")),
                    order_id=getattr(r, "order_id", None))

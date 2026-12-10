"""Example strategy: textbook fair value vs. the order book.

This is an ILLUSTRATION of how to plug a signal into the framework, not a profitable strategy.
Replace `ExampleFairValue` with your own logic: anything with a `decide(...) -> Signal | None` method works.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def norm_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def prob_up(spot: float, open_px: float, sigma_per_s: float, tau_s: float) -> float:
    """P(price at round end >= open) under a driftless Brownian model. sigma is per-second log volatility."""
    if tau_s <= 0:
        return 1.0 if spot >= open_px else 0.0
    if sigma_per_s <= 0:
        return 0.5
    z = math.log(spot / open_px) / (sigma_per_s * math.sqrt(tau_s))
    return norm_cdf(z)


def realized_sigma(prices: list[float]) -> float:
    """Per-sample log-return standard deviation of a 1-second price series."""
    if len(prices) < 3:
        return 0.0
    rets = [math.log(b / a) for a, b in zip(prices, prices[1:]) if a > 0 and b > 0]
    m = sum(rets) / len(rets)
    return math.sqrt(sum((r - m) ** 2 for r in rets) / max(1, len(rets) - 1))


@dataclass
class Signal:
    side: str              # "Up" | "Down"
    fair: float            # model probability of that side
    max_price: float       # do not pay more than this


@dataclass
class ExampleFairValue:
    min_edge: float = 0.05
    max_price: float = 0.95

    def decide(self, fair_up: float, ask_up: float | None, ask_down: float | None) -> Signal | None:
        best = None
        for side, fair, ask in (("Up", fair_up, ask_up), ("Down", 1 - fair_up, ask_down)):
            if ask is None or ask > self.max_price:
                continue
            edge = fair - ask
            if edge >= self.min_edge and (best is None or edge > best[0]):
                best = (edge, Signal(side, fair, min(self.max_price, round(fair - self.min_edge, 2))))
        return best[1] if best else None

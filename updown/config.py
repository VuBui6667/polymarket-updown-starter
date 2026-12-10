"""All settings come from environment variables (or a .env file). Nothing secret is ever logged."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

ROOT = Path(__file__).resolve().parent.parent


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


@dataclass
class Config:
    mode: str = "dry"                      # dry | live
    assets: list[str] = field(default_factory=lambda: ["BTC"])
    intervals: list[str] = field(default_factory=lambda: ["5m"])
    stake_usd: float = 1.0                 # pUSD per order
    max_price: float = 0.95                # never pay more than this per share
    min_edge: float = 0.05                 # fair value must beat the ask by this much
    max_orders_per_round: int = 1
    max_daily_loss_usd: float = 10.0
    max_open_exposure_usd: float = 20.0
    log_dir: Path = ROOT / "logs"
    stop_file: Path = ROOT / "STOP"        # create this file to halt new orders immediately

    @classmethod
    def from_env(cls) -> "Config":
        if load_dotenv:
            load_dotenv(ROOT / ".env")
        c = cls(
            mode=os.getenv("MODE", "dry"),
            assets=_list("ASSETS", "BTC"),
            intervals=_list("INTERVALS", "5m"),
            stake_usd=_f("STAKE_USD", 1.0),
            max_price=_f("MAX_PRICE", 0.95),
            min_edge=_f("MIN_EDGE", 0.05),
            max_orders_per_round=int(_f("MAX_ORDERS_PER_ROUND", 1)),
            max_daily_loss_usd=_f("MAX_DAILY_LOSS_USD", 10.0),
            max_open_exposure_usd=_f("MAX_OPEN_EXPOSURE_USD", 20.0),
        )
        c.validate()
        return c

    def validate(self) -> None:
        if self.mode not in ("dry", "live"):
            raise ValueError("MODE must be dry or live")
        if not 0 < self.max_price < 1:
            raise ValueError("MAX_PRICE must be in (0, 1)")
        if self.stake_usd <= 0 or self.max_daily_loss_usd <= 0:
            raise ValueError("STAKE_USD and MAX_DAILY_LOSS_USD must be > 0")
        if self.mode == "live" and os.getenv("I_UNDERSTAND_REAL_MONEY") != "yes":
            raise ValueError("live mode needs I_UNDERSTAND_REAL_MONEY=yes")

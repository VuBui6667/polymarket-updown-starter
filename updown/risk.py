"""Risk limits that every order must pass. State survives restarts in logs/risk_state.json."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path


def utc_day(ts: float | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts or time.time()))


@dataclass
class RiskManager:
    max_daily_loss_usd: float
    max_open_exposure_usd: float
    max_orders_per_round: int
    stop_file: Path
    state_file: Path | None = None
    day: str = field(default_factory=utc_day)
    realized_pnl: float = 0.0
    open_exposure: float = 0.0
    orders_in_round: dict[str, int] = field(default_factory=dict)

    def __post_init__(self):
        if self.state_file and self.state_file.exists():
            s = json.loads(self.state_file.read_text())
            if s.get("day") == self.day:
                self.realized_pnl = s.get("realized_pnl", 0.0)
                self.open_exposure = s.get("open_exposure", 0.0)

    def _roll(self) -> None:
        today = utc_day()
        if today != self.day:
            self.day, self.realized_pnl = today, 0.0

    def check(self, round_slug: str, cost_usd: float) -> str | None:
        """None if the order may go, else the reason it may not."""
        self._roll()
        if self.stop_file.exists():
            return "STOP file present"
        if -self.realized_pnl >= self.max_daily_loss_usd:
            return f"daily loss cap reached ({self.realized_pnl:.2f})"
        if self.open_exposure + cost_usd > self.max_open_exposure_usd:
            return "open exposure cap"
        if self.orders_in_round.get(round_slug, 0) >= self.max_orders_per_round:
            return "max orders for this round"
        return None

    def on_fill(self, round_slug: str, cost_usd: float) -> None:
        self.orders_in_round[round_slug] = self.orders_in_round.get(round_slug, 0) + 1
        self.open_exposure += cost_usd
        self._save()

    def on_settle(self, cost_usd: float, payout_usd: float) -> None:
        self._roll()
        self.open_exposure = max(0.0, self.open_exposure - cost_usd)
        self.realized_pnl += payout_usd - cost_usd
        self._save()

    def _save(self) -> None:
        if self.state_file:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(json.dumps({"day": self.day, "realized_pnl": self.realized_pnl,
                                                   "open_exposure": self.open_exposure}))

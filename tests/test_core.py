import asyncio
import json

import pytest

from updown.config import Config
from updown.executor import DryExecutor, price_to_tick
from updown.feed import PriceFeed
from updown.market import Book, BookStream, parse_event, parse_result, round_slug, round_start
from updown.risk import RiskManager
from updown.strategy import ExampleFairValue, prob_up, realized_sigma


def test_round_start_and_slug():
    assert round_start(1_700_000_123, "5m") == 1_700_000_100
    assert round_slug("BTC", "5m", 1_700_000_100) == "btc-updown-5m-1700000100"


def _event(prices=("0.5", "0.5")):
    return [{"markets": [{"clobTokenIds": json.dumps(["t_up", "t_down"]), "outcomes": json.dumps(["Up", "Down"]),
                          "conditionId": "0xabc", "orderPriceMinTickSize": "0.01",
                          "outcomePrices": json.dumps(list(prices))}]}]


def test_parse_event():
    r = parse_event("BTC", "5m", 300, _event())
    assert r.tokens == {"Up": "t_up", "Down": "t_down"} and r.end == 600
    assert parse_event("BTC", "5m", 300, []) is None


def test_parse_result():
    assert parse_result(_event(("1", "0"))) == "Up"
    assert parse_result(_event(("0", "1"))) == "Down"
    assert parse_result(_event()) is None


def test_book_stream_apply():
    bs = BookStream(["a"])
    bs.apply({"asset_id": "a", "event_type": "book", "bids": [{"price": "0.4", "size": "10"}],
              "asks": [{"price": "0.6", "size": "5"}, {"price": "0.55", "size": "0"}]})
    assert bs.books["a"].best_ask() == (0.6, 5.0)
    bs.apply({"asset_id": "a", "event_type": "price_change", "changes": [{"side": "SELL", "price": "0.58", "size": "3"}]})
    assert bs.books["a"].best_ask() == (0.58, 3.0)
    assert bs.books["a"].best_bid() == (0.4, 10.0)
    assert Book().best_ask() is None


def test_price_to_tick_never_rounds_up():
    assert price_to_tick(0.957) == 0.95
    assert price_to_tick(0.95) == 0.95


def test_dry_executor_respects_cap_and_budget():
    asks = {0.90: 2.0, 0.93: 100.0, 0.97: 100.0}
    f = asyncio.run(DryExecutor().buy("t", usd=5.0, max_price=0.95, asks=asks))
    assert f.ok and f.cost == pytest.approx(5.0)
    assert f.shares == pytest.approx(2 + (5 - 1.8) / 0.93, rel=1e-3)
    miss = asyncio.run(DryExecutor().buy("t", usd=5.0, max_price=0.85, asks=asks))
    assert not miss.ok


def test_prob_up_limits():
    assert prob_up(101, 100, 1e-4, 0) == 1.0
    assert prob_up(99, 100, 1e-4, 0) == 0.0
    assert prob_up(100, 100, 1e-4, 60) == pytest.approx(0.5)
    assert prob_up(100.5, 100, 1e-4, 60) > 0.99


def test_realized_sigma():
    assert realized_sigma([100, 100, 100, 100]) == 0
    assert realized_sigma([100, 101, 100, 101]) > 0


def test_strategy_picks_best_edge_under_cap():
    s = ExampleFairValue(min_edge=0.05, max_price=0.95)
    sig = s.decide(fair_up=0.98, ask_up=0.90, ask_down=0.05)
    assert sig.side == "Up" and sig.max_price <= 0.93
    assert s.decide(fair_up=0.98, ask_up=0.96, ask_down=0.05) is None     # above cap
    assert s.decide(fair_up=0.5, ask_up=0.5, ask_down=0.5) is None         # no edge


def test_risk_limits(tmp_path):
    stop = tmp_path / "STOP"
    r = RiskManager(10, 20, 1, stop, tmp_path / "risk.json")
    assert r.check("r1", 5) is None
    r.on_fill("r1", 5)
    assert r.check("r1", 5) == "max orders for this round"
    assert r.check("r2", 16) == "open exposure cap"
    r.on_settle(5, 0)
    r.on_fill("r3", 5); r.on_settle(5, 0)
    assert "daily loss cap" in r.check("r4", 1)
    stop.touch()
    assert r.check("r5", 1) == "STOP file present"
    assert RiskManager(10, 20, 1, tmp_path / "nope", tmp_path / "risk.json").realized_pnl == -10


def test_feed_price_at():
    f = PriceFeed("BTC")
    f.on_price(100, 1000); f.on_price(101, 1001); f.on_price(102, 1002)
    assert f.price_at(1001.5) == 101 and f.price_at(999) is None


def test_config_guards_live(monkeypatch):
    monkeypatch.setenv("MODE", "live")
    monkeypatch.delenv("I_UNDERSTAND_REAL_MONEY", raising=False)
    with pytest.raises(ValueError):
        Config.from_env()
    monkeypatch.setenv("MODE", "dry")
    assert Config.from_env().mode == "dry"

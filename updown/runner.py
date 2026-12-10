"""Main loop: for each asset/interval, find the current round, stream its book, ask the strategy, check risk, trade.

    python -m updown.runner            # dry run (default): no keys, no money
    MODE=live python -m updown.runner  # real orders: needs .env with keys and I_UNDERSTAND_REAL_MONEY=yes
"""
from __future__ import annotations

import asyncio
import logging
import os
import time

from .config import Config
from .executor import DryExecutor, LiveExecutor
from .feed import PriceFeed
from .journal import Journal
from .market import BookStream, find_round, round_result, round_start
from .risk import RiskManager
from .strategy import ExampleFairValue, prob_up, realized_sigma

log = logging.getLogger("runner")


async def trade_round(cfg, asset, interval, feed, strat, risk, ex, journal):
    start = round_start(time.time(), interval)
    rnd = find_round(asset, interval, start)
    if rnd is None:
        log.info("no round for %s %s @%s", asset, interval, start)
        await asyncio.sleep(5)
        return
    books = BookStream(list(rnd.tokens.values()))
    task = asyncio.create_task(books.run())
    journal.write("round", slug=rnd.slug)
    fills = []
    try:
        while time.time() < rnd.end - 1:
            await asyncio.sleep(0.25)
            if feed.stale() or (open_px := feed.price_at(rnd.start)) is None:
                continue
            tail = [p for t, p in feed.hist if t >= time.time() - 300]
            fair_up = prob_up(feed.last, open_px, realized_sigma(tail[::max(1, len(tail) // 300)]),
                              rnd.end - time.time())
            ask = {s: books.books[t].best_ask() for s, t in rnd.tokens.items()}
            sig = strat.decide(fair_up, ask["Up"] and ask["Up"][0], ask["Down"] and ask["Down"][0])
            if sig is None:
                continue
            if (why := risk.check(rnd.slug, cfg.stake_usd)) is not None:
                journal.write("skip", slug=rnd.slug, reason=why)
                continue
            tid = rnd.tokens[sig.side]
            fill = await ex.buy(tid, cfg.stake_usd, sig.max_price, books.books[tid].asks)
            journal.write("order", slug=rnd.slug, side=sig.side, fair=round(sig.fair, 4), cap=sig.max_price,
                          ok=fill.ok, shares=fill.shares, cost=fill.cost, status=fill.status)
            if fill.ok:
                risk.on_fill(rnd.slug, fill.cost)
                fills.append((sig.side, fill))
    finally:
        books.stop()
        task.cancel()
    if fills:
        asyncio.create_task(settle(rnd.slug, fills, risk, journal))


async def settle(slug, fills, risk, journal, timeout_s: float = 900):
    """Wait for the round to resolve, then book the PnL (winning shares pay 1 pUSD each)."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        winner = await asyncio.to_thread(round_result, slug)
        if winner:
            for side, f in fills:
                payout = f.shares if side == winner else 0.0
                risk.on_settle(f.cost, payout)
                journal.write("settle", slug=slug, side=side, winner=winner, cost=f.cost,
                              pnl=round(payout - f.cost, 4))
            return
        await asyncio.sleep(20)
    journal.write("settle_timeout", slug=slug)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    cfg = Config.from_env()
    journal = Journal(cfg.log_dir / f"{cfg.mode}.jsonl")
    risk = RiskManager(cfg.max_daily_loss_usd, cfg.max_open_exposure_usd, cfg.max_orders_per_round,
                       cfg.stop_file, cfg.log_dir / "risk_state.json")
    strat = ExampleFairValue(cfg.min_edge, cfg.max_price)
    ex = DryExecutor() if cfg.mode == "dry" else await LiveExecutor.create(os.environ["POLY_PRIVATE_KEY"],
                                                                          os.environ["POLY_FUNDER"])
    feeds = {a: PriceFeed(a) for a in cfg.assets}
    for f in feeds.values():
        asyncio.create_task(f.run())

    async def loop(asset, interval):
        while True:
            await trade_round(cfg, asset, interval, feeds[asset], strat, risk, ex, journal)

    log.info("starting in %s mode: %s x %s", cfg.mode, cfg.assets, cfg.intervals)
    await asyncio.gather(*(loop(a, i) for a in cfg.assets for i in cfg.intervals))


if __name__ == "__main__":
    asyncio.run(main())

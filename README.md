# polymarket-updown-starter

A clean, tested Python skeleton for bots that trade Polymarket's crypto **Up/Down rounds** (5m / 15m / 1h).
It handles the plumbing every such bot needs, so you can focus on your signal:

| Piece | File | What it does |
|---|---|---|
| Round discovery | `updown/market.py` | Finds the live `btc-updown-5m-<start>` round via the Gamma API, reads results |
| Order book | `updown/market.py` | Public CLOB WebSocket, `book` + `price_change` deltas, auto-reconnect |
| Price feed | `updown/feed.py` | Binance trade stream, price history, staleness check |
| Strategy | `updown/strategy.py` | Pluggable `decide()`; ships a textbook fair-value example |
| Risk | `updown/risk.py` | Daily loss cap, exposure cap, orders-per-round cap, `STOP` kill-switch, restart-safe state |
| Execution | `updown/executor.py` | Dry-run fills against the real book; live FAK orders via the official SDK, tick-safe caps |
| Settlement + logs | `updown/runner.py`, `journal.py` | Books PnL when rounds resolve; every decision/order/settle as JSONL |

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q                       # 12 tests, no network needed
cp .env.example .env
python -m updown.runner         # DRY RUN: real market data, simulated fills, no keys, no money
tail -f logs/dry.jsonl
```

Live mode needs `MODE=live`, `I_UNDERSTAND_REAL_MONEY=yes`, your own key in `.env`, and `pip install polymarket-client`.
Your key stays on your machine and is passed only to the official SDK.

## Things that bite people (handled or flagged here)
- **Settlement is not spot.** Check each market's rules: Polymarket's crypto rounds resolve on an oracle price
  (e.g. Chainlink), not the exchange you watch. Model the real settlement source before trusting any edge.
- **Never round a price cap up.** `price_to_tick` floors to the tick, so a cap of 0.957 is sent as 0.95.
- **FAK "no orders found to match" is a miss, not an error.**
- **Fees** depend on the market and price; include them in any backtest.
- **Duplicate orders** after reconnects: the risk manager caps orders per round.

## Disclaimer
Educational code. The example strategy is not expected to be profitable. Trading involves risk of loss,
and prediction markets are not available in every jurisdiction: check that you are allowed to use them.

## Custom work
I build, fix and speed up prediction-market bots (Polymarket, predict.fun): execution, settlement models,
backtests on 1-second data, VPS deployment. Open an issue or contact me via my freelance profile.

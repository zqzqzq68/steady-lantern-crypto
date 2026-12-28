"""Live runner for the Steady Lantern spot crypto bot.

Runs on the entrant's own machine against the predicted.gg paper
trading API. Standard library only. Secrets come from the environment
and are never written to disk or printed:

    CT_API_KEY   predicted.gg agent API key (required for live runs)
    COMMIT8      first 8 chars of the submitted commit, used to tag
                 every race order as mf1.<commit8>.<n>

Usage:
    python3 bot.py --once            one rebalance pass, then exit
    python3 bot.py --loop 3600       repeat every N seconds
    python3 bot.py --once --dry-run  print the plan, place nothing

Prices come from Kraken's public OHLC endpoint (no key needed);
predicted.gg itself serves no market quotes. Orders are spot market
orders sized by USD notional, long or flat only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from strategy import UNIVERSE, analyse, plan_trades, target_weights

API_BASE = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
KRAKEN_OHLC = "https://api.kraken.com/0/public/OHLC"
STATE_PATH = Path(os.environ.get("BOT_STATE", "bot-state.json"))

# Kraken pair names for the universe (BTC/ETH/LTC carry legacy prefixes).
KRAKEN_PAIRS = {
    "BTC": "XBTUSD", "ETH": "ETHUSD", "SOL": "SOLUSD", "XRP": "XRPUSD",
    "ADA": "ADAUSD", "LINK": "LINKUSD", "DOT": "DOTUSD", "LTC": "LTCUSD",
}
# Result keys Kraken actually returns for those pairs.
KRAKEN_KEYS = {
    "BTC": "XXBTZUSD", "ETH": "XETHZUSD", "SOL": "SOLUSD", "XRP": "XXRPZUSD",
    "ADA": "ADAUSD", "LINK": "LINKUSD", "DOT": "DOTUSD", "LTC": "XLTCZUSD",
}


def http_json(url: str, *, method: str = "GET", body: dict | None = None,
              api_key: str | None = None) -> dict:
    headers = {"Accept": "application/json", "User-Agent": "steady-lantern/1.0"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_closes(symbol: str) -> list[float]:
    """Hourly closes for one coin from Kraken's public OHLC feed."""
    pair = KRAKEN_PAIRS[symbol]
    payload = http_json(f"{KRAKEN_OHLC}?pair={pair}&interval=60")
    if payload.get("error"):
        raise RuntimeError(f"kraken error for {symbol}: {payload['error']}")
    rows = payload["result"][KRAKEN_KEYS[symbol]]
    return [float(row[4]) for row in rows]  # close is column 4


def load_counter() -> int:
    try:
        return int(json.loads(STATE_PATH.read_text())["counter"])
    except (OSError, ValueError, KeyError):
        return 0


def save_counter(counter: int) -> None:
    STATE_PATH.write_text(json.dumps({"counter": counter}) + "\n")


def run_once(api_key: str, commit8: str, dry_run: bool) -> int:
    account = http_json(f"{API_BASE}/v1/account", api_key=api_key)
    equity = float(account["equity"])
    positions = http_json(f"{API_BASE}/v1/positions", api_key=api_key)
    current: dict[str, float] = {}
    for item in positions.get("items", []):
        symbol = str(item.get("symbol", ""))
        if symbol.endswith("-USD"):
            base = symbol[:-4]
            value = float(item.get("market_value") or 0)
            if value:
                current[base] = current.get(base, 0.0) + value

    signals = []
    for symbol in UNIVERSE:
        closes = fetch_closes(symbol)
        signal = analyse(symbol, closes)
        if signal is not None:
            signals.append(signal)
            print(f"{symbol}: price={signal.price:.4f} trend={signal.trend:+.4f} "
                  f"vol={signal.hourly_vol:.4f} score={signal.score:+.2f}")

    weights = target_weights(signals)
    print(f"equity={equity:.2f} current={current} target_weights={weights}")
    trades = plan_trades(equity, current, weights)
    if not trades:
        print("no trades: holdings inside the rebalance band")
        return 0

    counter = load_counter()
    for trade in trades:
        # Slice each trade into child orders of at most $300 (TWAP-style
        # execution): smaller clips limit market impact and slippage on
        # a venue that fills against L2 depth.
        clips = max(1, min(8, int(trade.notional // 300) + 1))
        clip_notional = trade.notional / clips
        for _ in range(clips):
            counter += 1
            client_order_id = f"mf1.{commit8}.{counter}"
            order = {
                "client_order_id": client_order_id,
                "symbol": f"{trade.symbol}-USD",
                "asset_class": "crypto",
                "side": trade.side,
                "type": "market",
                "time_in_force": "day",
                "notional": f"{clip_notional:.2f}",
            }
            if dry_run:
                print(f"dry-run {order}")
                continue
            result = http_json(f"{API_BASE}/v1/orders", method="POST",
                               body=order, api_key=api_key)
            placed = result.get("order", {})
            print(f"placed {client_order_id} {trade.side} {trade.symbol} "
                  f"${clip_notional:.2f} status={placed.get('status')} "
                  f"filled_qty={placed.get('filled_qty')}")
            save_counter(counter)
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Steady Lantern crypto bot")
    parser.add_argument("--once", action="store_true", help="one pass then exit")
    parser.add_argument("--loop", type=int, default=0,
                        help="repeat every N seconds (0 = single pass)")
    parser.add_argument("--dry-run", action="store_true",
                        help="print orders without placing them")
    args = parser.parse_args(argv)

    api_key = os.environ.get("CT_API_KEY", "")
    commit8 = os.environ.get("COMMIT8", "")
    if not api_key:
        print("CT_API_KEY is not set", file=sys.stderr)
        return 2
    if len(commit8) != 8:
        print("COMMIT8 must be the first 8 chars of the submitted commit",
              file=sys.stderr)
        return 2

    while True:
        try:
            run_once(api_key, commit8, args.dry_run)
        except Exception as exc:  # keep the loop alive across venue hiccups
            print(f"pass failed: {exc}", file=sys.stderr)
            if not args.loop:
                return 1
        if not args.loop:
            return 0
        time.sleep(args.loop)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

"""Steady Lantern strategy: volatility-scaled spot trend following.

Design goals for a manipulation-proof performance measure with a steep
variance penalty (gamma = 10):

* Spot only, long or flat. No leverage, no shorts, no liquidation path.
* Small gross exposure: at most 18% of equity invested at any time, at
  most 6% in a single coin, so a bad week for crypto is a small drawdown
  for the account rather than a ruinous one.
* Core plus trend tilt: a small inverse-volatility core basket is held
  through ordinary noise, tilted up when the fast EMA sits above the
  slow EMA and cut to zero when the downtrend is decisive. Cash is
  always the dominant position.
* Volatility scaling: position size shrinks as realised volatility
  rises, keeping the portfolio's day-to-day swing roughly constant.
* Low turnover: rebalancing happens only when the drift from target is
  large enough to matter, which keeps fees and slippage negligible.

Everything here is a pure function of price history so it can be unit
tested offline with no network and no secrets.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Universe: liquid spot coins quoted against USD on the venue.
UNIVERSE = ("BTC", "ETH", "SOL", "XRP", "ADA", "LINK", "DOT", "LTC")

FAST_SPAN = 12          # hours
SLOW_SPAN = 48          # hours
VOL_WINDOW = 48         # hourly log returns used for volatility
MAX_GROSS = 0.18        # max fraction of equity invested in total
MAX_SINGLE = 0.06       # max fraction of equity in one coin
CORE_GROSS = 0.08       # baseline basket size before the trend tilt
EXIT_SCORE = -2.0       # decisive downtrend: hold none of the coin
TILT_PER_SIGMA = 0.35   # weight multiplier change per sigma of trend
TARGET_HOURLY_VOL = 0.0016  # portfolio hourly volatility budget
REBALANCE_BAND = 0.004  # ignore drifts smaller than 0.4% of equity
MIN_TRADE_USD = 250.0   # ignore trades smaller than this


@dataclass(frozen=True)
class Signal:
    symbol: str
    price: float
    trend: float        # (fast - slow) / price, signed
    hourly_vol: float   # stdev of hourly log returns
    score: float        # trend in units of hourly volatility


def ema(values: list[float], span: int) -> float:
    """Exponential moving average of the last value, seeded at the mean
    of the first `span` points (or all points when fewer are given)."""
    if not values:
        raise ValueError("ema needs at least one value")
    if len(values) <= span:
        return sum(values) / len(values)
    alpha = 2.0 / (span + 1.0)
    acc = sum(values[:span]) / span
    for value in values[span:]:
        acc = alpha * value + (1.0 - alpha) * acc
    return acc


def hourly_volatility(closes: list[float], window: int = VOL_WINDOW) -> float:
    """Standard deviation of the most recent hourly log returns."""
    if len(closes) < 3:
        return 0.0
    returns = [
        math.log(closes[i] / closes[i - 1])
        for i in range(1, len(closes))
        if closes[i] > 0 and closes[i - 1] > 0
    ][-window:]
    if len(returns) < 2:
        return 0.0
    mean = sum(returns) / len(returns)
    variance = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    return math.sqrt(variance)


def analyse(symbol: str, closes: list[float]) -> Signal | None:
    """Score one coin from its hourly closes; None when data is thin."""
    if len(closes) < SLOW_SPAN + 2 or closes[-1] <= 0:
        return None
    price = closes[-1]
    fast = ema(closes, FAST_SPAN)
    slow = ema(closes, SLOW_SPAN)
    trend = (fast - slow) / price
    vol = hourly_volatility(closes)
    # Floor the volatility so a dead-quiet tape cannot inflate the score.
    score = trend / max(vol, 0.0008)
    return Signal(symbol=symbol, price=price, trend=trend,
                  hourly_vol=vol, score=score)


def target_weights(signals: list[Signal]) -> dict[str, float]:
    """Map signals to target portfolio weights (fractions of equity).

    Each coin's core weight is inversely proportional to its
    volatility. The trend score then tilts that weight: multiplied by
    1 + TILT_PER_SIGMA * score, clamped to [0, 2], and cut to zero
    entirely when the score falls below EXIT_SCORE. The tilted basket
    is scaled to CORE_GROSS at a neutral trend, and the gross/single
    caps hold regardless of how strong the trend is.
    """
    eligible = [s for s in signals if s.score > EXIT_SCORE]
    if not eligible:
        return {}
    raw: dict[str, float] = {}
    for sig in eligible:
        tilt = min(2.0, max(0.0, 1.0 + TILT_PER_SIGMA * sig.score))
        vol_scale = TARGET_HOURLY_VOL / max(sig.hourly_vol, 0.0008)
        raw[sig.symbol] = tilt * vol_scale
    total_raw = sum(raw.values())
    if total_raw <= 0:
        return {}
    # Scale so a neutral-trend basket would total CORE_GROSS: divide by
    # the untilted inverse-volatility sum, not the tilted one.
    neutral = sum(
        TARGET_HOURLY_VOL / max(s.hourly_vol, 0.0008) for s in eligible
    )
    weights = {sym: CORE_GROSS * w / neutral for sym, w in raw.items()}
    # Enforce the single-name cap, then re-check gross after capping.
    weights = {sym: min(w, MAX_SINGLE) for sym, w in weights.items()}
    gross = sum(weights.values())
    if gross > MAX_GROSS:
        weights = {sym: w * MAX_GROSS / gross for sym, w in weights.items()}
    return {sym: w for sym, w in weights.items() if w > 0.001}


@dataclass(frozen=True)
class Trade:
    symbol: str
    side: str       # "buy" or "sell"
    notional: float  # USD value to trade


def plan_trades(
    equity: float,
    current_values: dict[str, float],
    weights: dict[str, float],
) -> list[Trade]:
    """Diff current holdings against target weights into market trades.

    Sells come first so cash is freed before buys. A position whose
    target weight vanished is sold in full. Small drifts inside the
    rebalance band are left alone to keep turnover low.
    """
    if equity <= 0:
        return []
    symbols = sorted(set(current_values) | set(weights))
    sells: list[Trade] = []
    buys: list[Trade] = []
    for symbol in symbols:
        current = current_values.get(symbol, 0.0)
        target = weights.get(symbol, 0.0) * equity
        drift = target - current
        if abs(drift) < max(MIN_TRADE_USD, REBALANCE_BAND * equity):
            # Still exit fully when the trend died and a stub remains.
            if target == 0.0 and current >= MIN_TRADE_USD:
                sells.append(Trade(symbol, "sell", current))
            continue
        if drift > 0:
            buys.append(Trade(symbol, "buy", drift))
        else:
            sells.append(Trade(symbol, "sell", min(-drift, current)))
    return sells + buys

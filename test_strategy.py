"""Offline unit tests for the Steady Lantern strategy.

Run with: python3 -m unittest test_strategy -v
"""

import math
import unittest

from strategy import (
    MAX_GROSS,
    MAX_SINGLE,
    Signal,
    analyse,
    ema,
    hourly_volatility,
    plan_trades,
    target_weights,
)


def rising_closes(start: float, drift: float, hours: int, wiggle: float = 0.001):
    return [
        start * math.exp(drift * i) * (1 + wiggle * math.sin(i / 3.0))
        for i in range(hours)
    ]


class TestIndicators(unittest.TestCase):
    def test_ema_of_constant_series_is_the_constant(self):
        self.assertAlmostEqual(ema([10.0] * 60, 12), 10.0)

    def test_ema_tracks_recent_values_more_than_old_ones(self):
        values = [10.0] * 40 + [20.0] * 5
        self.assertGreater(ema(values, 12), 12.0)
        self.assertLess(ema(values, 12), 20.0)

    def test_volatility_is_zero_for_flat_prices(self):
        self.assertEqual(hourly_volatility([100.0] * 60), 0.0)

    def test_volatility_grows_with_wiggle(self):
        calm = hourly_volatility(rising_closes(100, 0.0, 80, wiggle=0.001))
        wild = hourly_volatility(rising_closes(100, 0.0, 80, wiggle=0.02))
        self.assertGreater(wild, calm * 5)

    def test_analyse_needs_enough_history(self):
        self.assertIsNone(analyse("BTC", [100.0] * 20))

    def test_uptrend_scores_positive_downtrend_negative(self):
        up = analyse("BTC", rising_closes(100, 0.002, 120))
        down = analyse("BTC", rising_closes(100, -0.002, 120))
        self.assertIsNotNone(up)
        self.assertIsNotNone(down)
        self.assertGreater(up.score, 0)
        self.assertLess(down.score, 0)


class TestWeights(unittest.TestCase):
    def signal(self, symbol, score, vol=0.004):
        return Signal(symbol=symbol, price=100.0, trend=score * vol,
                      hourly_vol=vol, score=score)

    def test_decisive_downtrend_means_flat(self):
        self.assertEqual(target_weights([self.signal("BTC", -2.5)]), {})
        self.assertEqual(target_weights([self.signal("BTC", -5.0)]), {})

    def test_neutral_trend_holds_the_core_basket(self):
        weights = target_weights([self.signal("BTC", 0.0),
                                  self.signal("ETH", 0.0)])
        self.assertAlmostEqual(sum(weights.values()), 0.08, places=6)

    def test_uptrend_tilts_up_downtrend_tilts_down(self):
        up = target_weights([self.signal("BTC", 2.0),
                             self.signal("ETH", 0.0)])
        down = target_weights([self.signal("BTC", -1.0),
                               self.signal("ETH", 0.0)])
        self.assertGreater(up["BTC"], up["ETH"])
        self.assertLess(down["BTC"], down["ETH"])

    def test_caps_hold_with_many_strong_signals(self):
        signals = [self.signal(sym, 3.0) for sym in
                   ("BTC", "ETH", "SOL", "XRP", "ADA", "LINK", "DOT", "LTC")]
        weights = target_weights(signals)
        self.assertLessEqual(sum(weights.values()), MAX_GROSS + 1e-9)
        for weight in weights.values():
            self.assertLessEqual(weight, MAX_SINGLE + 1e-9)

    def test_single_strong_signal_is_capped(self):
        weights = target_weights([self.signal("BTC", 3.0)])
        self.assertLessEqual(weights["BTC"], MAX_SINGLE + 1e-9)
        self.assertGreater(weights["BTC"], 0)

    def test_higher_volatility_gets_less_weight(self):
        calm = self.signal("BTC", 2.0, vol=0.002)
        wild = self.signal("ETH", 2.0, vol=0.012)
        weights = target_weights([calm, wild])
        self.assertGreater(weights["BTC"], weights["ETH"])


class TestPlanTrades(unittest.TestCase):
    def test_buys_toward_target(self):
        trades = plan_trades(100_000, {}, {"BTC": 0.05})
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0].side, "buy")
        self.assertAlmostEqual(trades[0].notional, 5_000)

    def test_sells_before_buys_and_exits_dead_positions(self):
        trades = plan_trades(100_000, {"ETH": 4_000}, {"BTC": 0.05})
        self.assertEqual([t.side for t in trades], ["sell", "buy"])
        self.assertEqual(trades[0].symbol, "ETH")
        self.assertAlmostEqual(trades[0].notional, 4_000)

    def test_small_drift_is_left_alone(self):
        trades = plan_trades(100_000, {"BTC": 4_900}, {"BTC": 0.05})
        self.assertEqual(trades, [])

    def test_never_sells_more_than_held(self):
        trades = plan_trades(100_000, {"BTC": 1_000}, {"BTC": 0.0})
        self.assertEqual(len(trades), 1)
        self.assertAlmostEqual(trades[0].notional, 1_000)

    def test_zero_equity_plans_nothing(self):
        self.assertEqual(plan_trades(0, {"BTC": 100}, {"BTC": 0.05}), [])


if __name__ == "__main__":
    unittest.main()

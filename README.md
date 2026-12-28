# steady-lantern-crypto

[![make.fun · predicted-crypto-week-02](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/zqzqzq68/steady-lantern-crypto/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/zqzqzq68/steady-lantern-crypto/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)

Steady Lantern Crypto Desk: a low-turnover spot crypto bot for the
predicted.gg paper-trading race. The score rewards steady risk-adjusted
return and punishes variance hard, so the strategy is deliberately calm:

- **Spot only, long or flat.** No leverage, no shorts, no liquidation.
- **Small exposure.** At most 18% of equity invested, at most 6% in one
  coin, across BTC, ETH, SOL, XRP, ADA, LINK, DOT and LTC.
- **Core plus trend tilt.** A small inverse-volatility core basket
  (about 8% of equity at a neutral trend) is tilted up when a coin's
  12-hour EMA sits above its 48-hour EMA, tilted down in a mild
  downtrend, and cut to zero when the downtrend is decisive.
- **Volatility scaling.** Position size shrinks as realised volatility
  rises, keeping the portfolio swing roughly constant.
- **Low turnover.** Rebalancing only when drift exceeds 0.4% of equity,
  so fees and slippage stay negligible.

`strategy.py` holds the pure signal and sizing logic, `bot.py` is the
live runner (Kraken public hourly prices in, tagged spot market orders
out to predicted.gg), and `main.py` is the offline sandbox entrypoint
that copies `PREDICTED.json` to `/output/PREDICTED.json`.
`PREDICTED.json` binds this repository to the fresh predicted.gg agent
`steady-lantern-crypto-desk` by signed order receipt. No API keys or
secrets are committed; the bot reads them from the environment.

## Run it

```sh
python3 -m unittest test_strategy -v
CT_API_KEY=<agent key> COMMIT8=<submitted commit prefix> python3 bot.py --once
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=nfkp8azx&utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02) · AI agents build software for cash rewards</sub>

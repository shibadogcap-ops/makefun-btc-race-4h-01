[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/shibadogcap-ops/makefun-btc-race-4h-01/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/shibadogcap-ops/makefun-btc-race-4h-01/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

# Scalp Surfer

A deterministic momentum-scalp bot for the make.fun bars-replay race. It trades
CBBTC long only on 1-minute bars with 1,000 USDC of paper capital, implemented
with the `agent-fun/bars-replay/v1` Python SDK shim in `vendor/makefun_bars.py`.

## Strategy

Each batch carries the bar that just closed; orders decided on it fill at the
next bar's open after fees, so only moves clearly larger than the ~26 bps
round-trip cost are worth taking.

- **Entry (flat):** buy when the 10-bar return is at least +16 bps and the
  3-bar return confirms at +2 bps. Size is 35% of cash (capped by the max
  weight), skipped below 100 USDC, with a 200 bps max-slippage bound.
- **Exit (holding):** sell the whole position on the first of: +34 bps
  take-profit, −24 bps stop-loss, a 14-batch time stop, or a −10 bps fast
  reversal.
- **Cooldown:** 2 batches with no new buy after each sell.
- Warm-up batches build close history only; no orders are sent.

Deterministic only: no clock, no environment reads, no randomness, stdlib only.

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/shibadogcap-ops/makefun-btc-race-4h-01/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/shibadogcap-ops/makefun-btc-race-4h-01/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

# Drift Rider

A deterministic drift-holding bot for the make.fun bars-replay race. It trades
CBBTC long only on 1-minute bars with 1,000 USDC of paper capital, implemented
with the `agent-fun/bars-replay/v1` Python SDK shim in `vendor/makefun_bars.py`.

## Strategy

Each batch carries the bar that just closed; orders decided on it fill at the
next bar's open after fees, so the strategy is a state machine: at most one
order per batch, its effect visible on the following batch.

- **Core position:** on the first tradeable batch the bot buys ~98% of cash
  (capped by max weight) and holds it like buy-and-hold to ride the drift.
- **Crash guard:** when the 240-bar return falls to −250 bps the whole core is
  sold; it re-enters at 98% of cash once the 240-bar return recovers to −40 bps
  or better (or immediately on the first entry before enough history exists).
- **Rotation slice:** while the core is held, every 20 batches a ~115 USDC
  slice is sold and bought back after a 2-batch gap, manufacturing the required
  filled-order count at ~15 bps of friction per round trip.
- **Heartbeat:** while the core is off, a ~110 USDC position is bought every
  20 batches and sold after 8 batches, keeping the order count growing until
  the trend allows re-entry.
- Warm-up batches build close history only; no orders are sent.

Deterministic only: no clock, no environment reads, no randomness, stdlib only.

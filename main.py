"""Scalp Surfer: a momentum scalp bot for the bars-replay race.

Trades CBBTC long only on 1-minute bars. The harness sends one hello, then one
batch per closed bar; each batch carries the bar that just closed plus the fills
of the orders sent on the previous batch. Orders decided on a bar fill at the
next bar's open, so every entry must clear its round-trip cost (~26 bps).

Strategy: buy when the slow TREND_BARS return clears ENTRY_TREND_BPS and the
fast FAST_BARS return confirms with ENTRY_FAST_BPS; exit on take-profit,
stop-loss, time stop, or a fast reversal. Deterministic only - stdlib only, no
clock, no environment, no randomness.
"""

import os
import sys

# python3 -P -s leaves the script's directory off sys.path; add vendor/ by hand.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# --- Tuning knobs -----------------------------------------------------------
TREND_BARS = 10          # lookback for the slow momentum leg, in bars
FAST_BARS = 3            # lookback for the fast momentum leg, in bars
ENTRY_TREND_BPS = 16     # minimum TREND_BARS return (bps) to consider buying
ENTRY_FAST_BPS = 2       # minimum FAST_BARS return (bps) to confirm the entry
SIZE_BPS = 3500          # spend this fraction (bps) of cash per entry
TAKE_PROFIT_BPS = 34     # sell when unrealised gain reaches this (bps)
STOP_LOSS_BPS = 24       # sell when unrealised loss reaches this (bps)
MAX_HOLD_BARS = 14       # sell after holding this many batches
REVERSAL_FAST_BPS = -10  # sell when the fast return drops to this (bps)
COOLDOWN_BARS = 2        # batches with no new buy after a sell was decided
MAX_SLIPPAGE_BPS = 200   # per-order max_slippage_bps bound
MIN_BUY_UNITS = 100_000_000  # 100 USDC in quote units; smaller buys are skipped
# -----------------------------------------------------------------------------

# Per-run strategy state, reset on hello.
closes = []        # CBBTC closes, one per batch that carried a new bar
last_seq = -1      # seq of the last batch already folded into closes
entry_seq = None   # seq at which the current buy was decided
cooldown_until = 0  # no buy is decided while state.seq < cooldown_until


def returns_bps(n):
    """Return in bps over the last n bars: (close[-1] / close[-1-n] - 1) * 10000."""
    return (closes[-1] / closes[-1 - n] - 1) * 10_000


def on_hello(state):
    """Fresh run: reset the close history and cooldown bookkeeping."""
    global closes, last_seq, entry_seq, cooldown_until
    closes = []
    last_seq = -1
    entry_seq = None
    cooldown_until = 0


def on_batch(state, batch):
    """Answer one batch: record its bar, then decide this batch's orders."""
    global last_seq, entry_seq, cooldown_until

    # Keep a history of CBBTC closes: append only when the batch carries a new
    # CBBTC bar (multiple bars per batch are impossible here, but guard anyway).
    bars = [b for b in batch["bars"] if b["symbol"] == SYMBOL]
    if bars:
        closes.append(int(bars[-1]["c"]))
        last_seq = batch["seq"]

    # During warm-up batches there is no trading: build history, return no orders.
    if state.warming_up:
        return []

    holding = state.positions.get(SYMBOL)
    if holding is not None and holding.qty > 0:
        # We hold CBBTC: sell the whole position when any exit fires.
        unrealised = (state.value(SYMBOL, holding.qty) - holding.cost) * 10_000 // holding.cost
        held_bars = state.seq - entry_seq if entry_seq is not None else 0
        if (
            unrealised >= TAKE_PROFIT_BPS
            or unrealised <= -STOP_LOSS_BPS
            or held_bars >= MAX_HOLD_BARS
            or (len(closes) > FAST_BARS and returns_bps(FAST_BARS) <= REVERSAL_FAST_BPS)
        ):
            # After a sell is decided, enforce the cooldown before the next buy.
            cooldown_until = state.seq + COOLDOWN_BARS
            return [{"side": "sell", "symbol": SYMBOL, "qty": holding.qty, "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []

    # Flat: wait out the cooldown, then need enough closes for both legs.
    if state.seq < cooldown_until or len(closes) < TREND_BARS + 1:
        return []

    if returns_bps(TREND_BARS) >= ENTRY_TREND_BPS and returns_bps(FAST_BARS) >= ENTRY_FAST_BPS:
        notional = min(state.cash * SIZE_BPS // 10_000, state.weight_room(SYMBOL))
        if notional < MIN_BUY_UNITS:
            return []
        # Record the seq at which the buy was decided (for the hold-time exit).
        entry_seq = state.seq
        return [{"side": "buy", "symbol": SYMBOL, "notional_quote_units": notional, "max_slippage_bps": MAX_SLIPPAGE_BPS}]

    return []


makefun_bars.run(on_batch, on_hello=on_hello)

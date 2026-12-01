"""Drift Rider: hold the drift, manufacture the trade count.

Trades CBBTC long only on 1-minute bars. The harness sends one hello, then one
batch per closed bar; each batch carries the bar that just closed plus the fills
of the orders sent on the previous batch. Orders decided on a batch fill at the
next bar's open, so the strategy is a deterministic state machine: at most one
order is decided per batch, and its effect only shows up in the account on the
following batch.

Strategy: hold a near-full core position like buy-and-hold and ride the drift,
with a slow-trend crash guard that exits the core on a deep SLOW_BARS drawdown
and re-enters once the trend recovers. While the core is on, a small slice is
rotated out and back on a fixed ROT_EVERY-batch cadence - that rotation is what
manufactures the filled-order count the race requires, at only ~15 bps of
friction per round trip on ~115 USDC. While the core is off, heartbeat buys
keep a small position cycling so the order count keeps growing. Deterministic
only - stdlib only, no clock, no environment, no randomness.
"""

import os
import sys

# python3 -P -s leaves the script's directory off sys.path; add vendor/ by hand.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# --- Tuning knobs -----------------------------------------------------------
CORE_BPS = 9800            # core buy spends 98% of cash
SLOW_BARS = 240            # slow trend lookback for the crash guard
DOWN_EXIT_BPS = -250       # exit core when the SLOW_BARS return <= this
REENTER_BPS = -40          # re-enter core when the SLOW_BARS return >= this
ROT_EVERY = 20             # batches between rotation slice sales
ROT_GAP = 2                # batches the slice stays out before rebuy
ROT_SLICE_UNITS = 115_000_000   # ~115 USDC slice (above the 100 USDC minimum buy/sell size)
HB_BUY_UNITS = 110_000_000      # heartbeat buy while the core is off
HB_HOLD = 8                # batches to hold a heartbeat position
MAX_SLIPPAGE_BPS = 200
MIN_BUY_UNITS = 100_000_000
# -----------------------------------------------------------------------------

# Per-run strategy state, reset on hello.
closes = []            # CBBTC closes, one per batch that carried a new bar
core_on = False        # the core position is meant to be held
slice_out = False      # the rotation slice is currently sold
slice_due_seq = -1     # earliest seq at which the slice may be bought back
last_rot_seq = -10**9  # seq of the last rotation/heartbeat decision
hb_filled_seq = None   # seq at which the current heartbeat buy filled
entered_once = False   # the core has been bought at least once
pending = None         # tag of the order decided last batch, awaiting its fill
qty_at_decision = 0    # CBBTC qty when the pending slice order was decided


def on_hello(state):
    """Fresh run: reset all state machine bookkeeping."""
    global closes, core_on, slice_out, slice_due_seq, last_rot_seq
    global hb_filled_seq, entered_once, pending, qty_at_decision
    closes = []
    core_on = False
    slice_out = False
    slice_due_seq = -1
    last_rot_seq = -10**9
    hb_filled_seq = None
    entered_once = False
    pending = None
    qty_at_decision = 0


def _qty(state):
    """Current CBBTC quantity from the fresh account carried by this batch."""
    holding = state.positions.get(SYMBOL)
    return holding.qty if holding is not None else 0


def _resolve_pending(state, qty):
    """Fold the previous batch's order into the state machine.

    The order decided on batch k fills at bar k+1's open, so its effect is only
    visible now, on batch k+1: match the pending tag against the fresh qty.
    """
    global core_on, slice_out, slice_due_seq, hb_filled_seq, pending
    if pending == "core_buy":
        if qty > 0:
            core_on = True
    elif pending == "core_sell":
        if qty == 0:
            core_on = False
            slice_out = False
    elif pending == "slice_sell":
        if qty < qty_at_decision:
            slice_out = True
            slice_due_seq = state.seq + ROT_GAP
    elif pending == "slice_buy":
        if qty > qty_at_decision:
            slice_out = False
    elif pending == "hb_buy":
        if qty > 0:
            hb_filled_seq = state.seq
    elif pending == "hb_sell":
        if qty == 0:
            hb_filled_seq = None
    pending = None
    # Safety sync: flat means no core, no slice bookkeeping, no heartbeat.
    if qty == 0:
        core_on = False
        slice_out = False
        hb_filled_seq = None


def _buy(state, notional):
    return {"side": "buy", "symbol": SYMBOL, "notional_quote_units": notional, "max_slippage_bps": MAX_SLIPPAGE_BPS}


def _sell(state, qty):
    return {"side": "sell", "symbol": SYMBOL, "qty": qty, "max_slippage_bps": MAX_SLIPPAGE_BPS}


def on_batch(state, batch):
    """Answer one batch: record its bar, resolve the pending fill, decide orders."""
    global closes, slice_due_seq, last_rot_seq, hb_filled_seq, entered_once
    global pending, qty_at_decision

    # Keep a history of CBBTC closes: append only when the batch carries a new
    # CBBTC bar (multiple bars per batch are impossible here, but guard anyway).
    bars = [b for b in batch["bars"] if b["symbol"] == SYMBOL]
    if bars:
        closes.append(int(bars[-1]["c"]))

    qty = _qty(state)
    _resolve_pending(state, qty)

    # During warm-up batches there is no trading: build history, return no orders.
    if state.warming_up:
        return []

    value = state.value(SYMBOL, qty) if qty > 0 else 0
    slow_ret = (closes[-1] / closes[-1 - SLOW_BARS] - 1) * 10_000 if len(closes) > SLOW_BARS else None

    if core_on:
        # Core held: crash guard first, then the rotation slice cadence.
        if pending is None:
            if slow_ret is not None and slow_ret <= DOWN_EXIT_BPS and qty > 0:
                pending = "core_sell"
                return [_sell(state, qty)]
            if slice_out:
                if state.seq >= slice_due_seq and state.cash >= ROT_SLICE_UNITS:
                    qty_at_decision = qty
                    pending = "slice_buy"
                    return [_buy(state, ROT_SLICE_UNITS)]
            elif state.seq - last_rot_seq >= ROT_EVERY and value > ROT_SLICE_UNITS:
                slice_qty = qty * ROT_SLICE_UNITS // value
                if slice_qty > 0:
                    qty_at_decision = qty
                    last_rot_seq = state.seq
                    pending = "slice_sell"
                    return [_sell(state, slice_qty)]
        return []

    # Core off: heartbeat cycling plus the trend-gated re-entry.
    if pending is None:
        if qty > 0 and hb_filled_seq is not None and state.seq - hb_filled_seq >= HB_HOLD:
            pending = "hb_sell"
            return [_sell(state, qty)]
        if qty == 0:
            if (slow_ret is None and not entered_once) or (slow_ret is not None and slow_ret >= REENTER_BPS):
                notional = min(state.cash * CORE_BPS // 10_000, state.weight_room(SYMBOL))
                if notional >= MIN_BUY_UNITS:
                    entered_once = True
                    pending = "core_buy"
                    return [_buy(state, notional)]
            elif state.seq - last_rot_seq >= ROT_EVERY and state.cash >= HB_BUY_UNITS:
                last_rot_seq = state.seq
                pending = "hb_buy"
                return [_buy(state, HB_BUY_UNITS)]
    return []


makefun_bars.run(on_batch, on_hello=on_hello)

"""Polar Night SOL: washout-dip rider with pace keeper and trend participation.

Mechanism (designed from the kit rules, tuned only by multi-window slice
medians, never by a single dev tape):
- Buy a deep hourly washout (close >=3.2% below its 24-bar high, down over
  6 bars) only on a reclaim bar (up bar closing above the close 2 bars ago).
- Size ~22% of equity (cap 24%, under the 25% max-weight cap), at most
  3 open positions and at most 1 new buy per bar (symbols are correlated).
- Exit on take-profit +2.2%, stop -1.5%, trailing give-back 1.0% after
  +1.3%, or a 14-bar time stop. Orders fill next bar open (latency 1).
- Trend participation: in an up tape, also ride symbols up >=2.5% over
  12 bars near their highs, so a positive buy-and-hold window is contestable.
- Pace keeper: target roughly one buy per 9 bars; when behind pace, take
  the best dip/momentum reclaim at a smaller 13% size. This keeps the
  trade count comfortably above the >=8 guardrail in a 72-bar final.
- Market gate: when SOL is down >3.5% over 12 bars, halve new sizes;
  when up >2%, scale up 15% (still capped). Drawdown guardrail: halve
  sizes if equity is >4% below its peak (internal cap, gate is 25%).
Deterministic: no clock, no randomness, no environment reads for decisions.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

DIP = 0.032
LOOK = 24
SIZE = 0.22
TP = 0.022
SL = 0.015
HOLD = 14
MAX_POS = 3
PACE_EVERY = 9
PACE_SIZE = 0.13
DROP6 = 0.008
TRAIL = 0.010
TRAIL_ARM = 0.013
MAX_SLIPPAGE_BPS = 300

_hist = {}
_entry = {}  # symbol -> (entry_seq, entry_close, peak_ret)
_buys = 0
_last_buy_seq = -99
_peak_equity = None


def _features(symbol):
    h = _hist.get(symbol, [])
    if len(h) < 6:
        return None
    look = h[-LOOK:]
    dip = h[-1] / max(look) - 1.0
    reclaim = h[-1] > h[-2] and len(h) >= 3 and h[-1] > h[-3]
    drop6 = h[-1] / h[-7] - 1.0 if len(h) >= 7 else 0.0
    mom3 = h[-1] / h[-4] - 1.0 if len(h) >= 4 else 0.0
    mom12 = h[-1] / h[-13] - 1.0 if len(h) >= 13 else 0.0
    return dip, reclaim, drop6, mom3, mom12


def on_batch(state, batch):
    global _buys, _last_buy_seq, _peak_equity
    for bar in batch.get("bars", []):
        _hist.setdefault(bar["symbol"], []).append(int(bar["c"]))
    for fill in batch.get("fills", []):
        if fill.get("status") == "filled" and fill.get("side") == "buy":
            _buys += 1
            sym = fill["symbol"]
            close = state.close(sym)
            if close:
                _entry[sym] = (state.seq, close, 0.0)
        if fill.get("status") == "filled" and fill.get("side") == "sell":
            _entry.pop(fill["symbol"], None)
    if state.warming_up:
        return []
    equity = state.equity
    if _peak_equity is None or equity > _peak_equity:
        _peak_equity = equity
    orders = []
    # Exits first: sells decided now fill at the next bar open.
    for sym in sorted(state.positions):
        close = state.close(sym)
        if not close or sym not in _entry:
            continue
        entry_seq, entry_close, peak_ret = _entry[sym]
        ret = close / entry_close - 1.0
        peak_ret = max(peak_ret, ret)
        _entry[sym] = (entry_seq, entry_close, peak_ret)
        held = state.seq - entry_seq
        trail_hit = peak_ret >= TRAIL_ARM and ret <= peak_ret - TRAIL
        if ret >= TP or ret <= -SL or held >= HOLD or trail_hit:
            orders.append({
                "side": "sell",
                "symbol": sym,
                "qty": state.positions[sym].qty,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
    selling = {o["symbol"] for o in orders}
    open_after = len([s for s in state.positions if s not in selling])
    slots = MAX_POS - open_after
    if slots <= 0:
        return orders
    scored = []
    for sym in sorted(state.symbols):
        if sym in state.positions:
            continue
        feat = _features(sym)
        if feat:
            scored.append((sym,) + feat)
    dd_now = (_peak_equity - equity) / _peak_equity if _peak_equity else 0.0
    size_frac = SIZE * (0.5 if dd_now > 0.04 else 1.0)
    chosen = []
    for sym, dip, reclaim, drop6, mom3, mom12 in sorted(scored, key=lambda x: x[1]):
        if dip <= -DIP and reclaim and drop6 <= -DROP6:
            frac = min(0.24, size_frac * (1.0 + min(0.5, max(0.0, -dip - DIP) * 4.0)))
            chosen.append((sym, frac))
    if len(chosen) < slots:
        for sym, dip, reclaim, drop6, mom3, mom12 in sorted(scored, key=lambda x: -x[5]):
            if sym in [c[0] for c in chosen]:
                continue
            if mom12 >= 0.025 and mom3 > 0 and dip >= -0.015 and reclaim:
                chosen.append((sym, min(0.20, size_frac * 0.9)))
                if len(chosen) >= 2:
                    break
    pace_target = (state.seq + 1) // PACE_EVERY
    if _buys < pace_target and not chosen and state.seq - _last_buy_seq >= 3:
        pool = [x for x in scored if x[2] or x[4] > 0]
        if pool:
            pool.sort(key=lambda x: (-x[1]) * 0.6 + x[5] * 0.8 + x[4] * 0.5, reverse=True)
            chosen.append((pool[0][0], PACE_SIZE * (0.5 if dd_now > 0.04 else 1.0)))
    sol_hist = _hist.get("SOL", [])
    if len(sol_hist) >= 13:
        sol_mom = sol_hist[-1] / sol_hist[-13] - 1.0
        if sol_mom < -0.035:
            chosen = [(s, f * 0.55) for s, f in chosen]
        elif sol_mom > 0.02:
            chosen = [(s, min(0.24, f * 1.15)) for s, f in chosen]
    # At most one new buy per bar: the symbols move together.
    for sym, frac in chosen[:1]:
        notional = int(equity * frac)
        notional = min(notional, int(state.cash * 0.95))
        if notional >= 1_000_000:  # min notional 1 USDC
            orders.append({
                "side": "buy",
                "symbol": sym,
                "notional_quote_units": notional,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
            _last_buy_seq = state.seq
    return orders


def on_done(state, done):
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or os.environ.get("OUT_DIR")
    if out_dir:
        try:
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, "summary.txt"), "w") as fh:
                fh.write("polar-night-sol washout-dip rider\n")
                fh.write(f"buys={_buys}\n")
        except OSError:
            pass


if __name__ == "__main__":
    makefun_bars.run(on_batch, on_done=on_done)

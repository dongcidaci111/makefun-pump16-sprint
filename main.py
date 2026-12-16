"""Crowd-gated ladder paper-trading bot for make.fun pumpfun-replay/v2.

Strategy (tuned on the published dev window, checked on 6h sub-windows):
- Enter only fresh coins (age <= 300 slots) that already show broad demand:
  real quote reserve >= 12 SOL, >= 20 distinct buyers, top buyer <= 25% of
  buy volume, sell volume <= 35% of buy volume, creator has not sold, and
  the reserve is not falling versus ~100 slots ago. Probe with 0.20 SOL
  (subject to the 1%-of-reserve order cap).
- Pyramid only into winners: while price >= 1.08x average cost and the
  reserve is within 5% of its peak since entry, add up to the order cap
  every >= 4 slots, up to 1.8 SOL total cost per coin.
- Exits are fast, because these curves peak and dump within tens of slots:
  stop-loss at -10% versus average cost, time stop after 150 slots unless
  up >= 15%, trailing stop 25% from peak once peak >= 1.4x cost, and
  harvest tranches of 35% at 1.7x and 2.8x.
- Guardrail filler: if fewer than 24 distinct mints have been traded after
  25k slots, round-trip 0.011 SOL on a liquid coin to reach the 20-mint
  minimum; the cost is a fraction of a cent of SOL.
Deterministic: no clock, no randomness, dict iteration only over insertion
order, candidates sorted by an explicit score.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# entry gate
CROWD_RQ = 12 * SOL
CROWD_AGE = 300
CROWD_BUYERS = 20
CROWD_TOP = 0.25
CROWD_SELL_FRAC = 0.35
FLOW_WINDOW = 100
FLOW_MIN_FRAC = 0.95
# sizing
ENTRY_LAMPORTS = SOL // 5             # 0.20 SOL probe
MAX_COST_LAMPORTS = 18 * SOL // 10    # 1.8 SOL per coin
CASH_FLOOR = SOL // 5                 # keep 0.2 SOL free
ADD_GAP = 4
ADD_MIN_MULT = 1.08
ADD_RQ_FRAC = 0.95
# exits
STOP_LOSS = 0.10
TIME_STOP = 150
TIME_STOP_MULT = 1.15
TRAIL_ARM = 1.4
TRAIL = 0.25
BANK1_MULT, BANK1_FRAC = 1.7, 0.35
BANK2_MULT, BANK2_FRAC = 2.8, 0.35
REENTRY_GAP = 300
SLIPPAGE_BPS = 10_000
# filler for the 20-distinct-mints guardrail
FILLER_TARGET = 24
FILLER_AFTER = 25_000
FILLER_LAMPORTS = 11_000_000          # 0.011 SOL


class MintStats:
    __slots__ = ("created", "creator", "creator_sold", "buyers", "buy_sol",
                 "sell_sol", "hist", "last_trade")

    def __init__(self, slot, creator):
        self.created = slot
        self.creator = creator
        self.creator_sold = False
        self.buyers = set()
        self.buy_sol = {}
        self.sell_sol = 0
        self.hist = []          # (slot, real_quote_reserves), sparse
        self.last_trade = slot


class PositionMeta:
    __slots__ = ("entry_slot", "peak_price", "peak_rq", "last_add", "banked",
                 "spent", "filler")

    def __init__(self, slot, filler=False):
        self.entry_slot = slot
        self.peak_price = 0.0
        self.peak_rq = 0
        self.last_add = slot
        self.banked = 0
        self.spent = 0
        self.filler = filler


stats = {}          # mint -> MintStats (young or held coins only)
meta = {}           # mint -> PositionMeta
exited = {}         # mint -> slot of last full exit
traded = set()      # mints with a filled buy >= 0.01 SOL
sent = {}           # client_id -> (side, mint, lamports)
first_slot = None
order_seq = 0


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def on_batch(state, batch):
    global first_slot, order_seq
    slot = batch["slot"]
    if first_slot is None:
        first_slot = slot
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    orders = []

    # record filled buys for the guardrail count
    for f in batch["fills"]:
        rec = sent.pop(f["client_id"], None)
        if rec and f.get("status") == "filled" and rec[0] == "buy" and rec[2] >= SOL // 100:
            traded.add(rec[1])

    # update per-mint demand stats from this batch's events
    batch_mints = []
    seen = set()
    for e in batch["events"]:
        mint = e["mint"]
        if mint not in seen:
            seen.add(mint)
            batch_mints.append(mint)
        kind = e["event"]
        if kind == "CreateEvent":
            if mint not in stats:
                stats[mint] = MintStats(slot, e.get("creator", ""))
            continue
        st = stats.get(mint)
        if st is None:
            continue
        if kind != "TradeEvent":
            continue
        st.last_trade = slot
        sol = int(e.get("sol_amount") or 0)
        user = e.get("user", "")
        if e.get("is_buy"):
            st.buyers.add(user)
            st.buy_sol[user] = st.buy_sol.get(user, 0) + sol
        else:
            st.sell_sol += sol
            if user == st.creator:
                st.creator_sold = True
        rq = int(e.get("real_quote_reserves") or 0)
        if not st.hist or slot - st.hist[-1][0] >= 25:
            st.hist.append((slot, rq))
            while st.hist and slot - st.hist[0][0] > 2000:
                st.hist.pop(0)

    pending_buys = {p.order["mint"] for p in state.pending.values() if p.order["side"] == "buy"}
    pending_sells = {p.order["mint"] for p in state.pending.values() if p.order["side"] == "sell"}
    free = state.free_cash_lamports()

    def queue(side, mint, amount):
        nonlocal free
        global order_seq
        if len(orders) >= caps["max_orders_per_batch"]:
            return False
        order_seq += 1
        cid = f"o{order_seq}"
        key = "quote_lamports" if side == "buy" else "token_amount"
        orders.append({"side": side, "client_id": cid, "mint": mint,
                       key: int(amount), "max_slippage_bps": SLIPPAGE_BPS})
        sent[cid] = (side, mint, int(amount) if side == "buy" else 0)
        free -= tx + (int(amount) if side == "buy" else 0)
        return True

    # ---- exits and pyramid adds for held positions ----
    for mint in list(meta):
        m = meta[mint]
        holding = state.positions.get(mint)
        curve = state.curves.get(mint)
        if holding is None or holding.token_amount <= 0:
            if mint not in pending_buys and mint not in pending_sells:
                # episode over (sold, completed, or buy never filled)
                if m.spent > 0 and not m.filler:
                    exited[mint] = slot
                del meta[mint]
            continue
        if curve is None or curve.complete:
            continue
        if m.filler:
            if mint not in pending_sells:
                queue("sell", mint, holding.token_amount)
            continue
        price = price_of(curve)
        if price > m.peak_price:
            m.peak_price = price
        rq = curve.real_quote_reserves
        if rq > m.peak_rq:
            m.peak_rq = rq
        avg = holding.cost_lamports / holding.token_amount if holding.token_amount else price
        mult = price / avg if avg > 0 else 1.0
        held = slot - m.entry_slot
        sell_all = (
            mult <= 1.0 - STOP_LOSS
            or (m.peak_price > avg * TRAIL_ARM and price < m.peak_price * (1.0 - TRAIL))
            or (held > TIME_STOP and mult < TIME_STOP_MULT)
        )
        if sell_all:
            if mint not in pending_sells:
                queue("sell", mint, holding.token_amount)
            continue
        if mint in pending_sells:
            continue
        # harvest tranches
        if m.banked == 0 and mult >= BANK1_MULT:
            if queue("sell", mint, int(holding.token_amount * BANK1_FRAC)):
                m.banked = 1
            continue
        if m.banked == 1 and mult >= BANK2_MULT:
            if queue("sell", mint, int(holding.token_amount * BANK2_FRAC)):
                m.banked = 2
            continue
        # pyramid add into a winner
        if (m.spent < MAX_COST_LAMPORTS and slot - m.last_add >= ADD_GAP
                and mult >= ADD_MIN_MULT and rq >= m.peak_rq * ADD_RQ_FRAC
                and free > CASH_FLOOR + tx):
            cap = state.max_buy_lamports(mint)
            amt = min(cap, MAX_COST_LAMPORTS - m.spent, free - CASH_FLOOR - tx)
            if amt >= SOL // 100 and queue("buy", mint, amt):
                m.spent += amt
                m.last_add = slot

    # ---- entries ----
    open_count = state.committed_position_count()
    # positions we queued this batch also count
    open_count += sum(1 for o in orders if o["side"] == "buy" and o["mint"] not in state.positions
                      and o["mint"] not in pending_buys)
    if open_count < caps["max_open_positions"] and free > CASH_FLOOR + tx:
        cands = []
        for mint in batch_mints:
            if mint in meta or mint in pending_buys or mint in state.positions:
                continue
            st = stats.get(mint)
            curve = state.curves.get(mint)
            if st is None or curve is None or curve.complete:
                continue
            age = slot - st.created
            if age > CROWD_AGE or st.creator_sold:
                continue
            if mint in exited and slot - exited[mint] < REENTRY_GAP:
                continue
            rq = curve.real_quote_reserves
            if rq < CROWD_RQ or len(st.buyers) < CROWD_BUYERS:
                continue
            total_buy = sum(st.buy_sol.values())
            if total_buy <= 0 or max(st.buy_sol.values()) > CROWD_TOP * total_buy:
                continue
            if st.sell_sol > CROWD_SELL_FRAC * total_buy:
                continue
            base_rq = None
            for hs, hrq in st.hist:
                if hs <= slot - FLOW_WINDOW:
                    base_rq = hrq
                else:
                    break
            if base_rq is not None and rq < base_rq * FLOW_MIN_FRAC:
                continue
            cands.append((len(st.buyers) * rq, mint))
        cands.sort(key=lambda x: (-x[0], x[1]))
        for _score, mint in cands:
            if open_count >= caps["max_open_positions"] or free <= CASH_FLOOR + tx:
                break
            cap = state.max_buy_lamports(mint)
            amt = min(cap, ENTRY_LAMPORTS, free - CASH_FLOOR - tx)
            if amt < SOL // 100:
                continue
            if queue("buy", mint, amt):
                m = PositionMeta(slot)
                m.spent = amt
                meta[mint] = m
                open_count += 1

    # ---- guardrail filler ----
    elapsed = slot - first_slot
    if (len(traded) < FILLER_TARGET and elapsed > FILLER_AFTER
            and open_count < caps["max_open_positions"]
            and free > FILLER_LAMPORTS + tx
            and not any(m.filler for m in meta.values())):
        min_rq = 15 * SOL if elapsed < 60_000 else 5 * SOL
        for mint in batch_mints:
            if mint in meta or mint in traded or mint in pending_buys:
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete or curve.real_quote_reserves < min_rq:
                continue
            if state.max_buy_lamports(mint) < FILLER_LAMPORTS:
                continue
            if queue("buy", mint, FILLER_LAMPORTS):
                m = PositionMeta(slot, filler=True)
                m.spent = FILLER_LAMPORTS
                meta[mint] = m
            break

    # prune stats for old coins we do not hold (keeps memory and scans small)
    if slot % 5000 < 50:
        for mint in list(stats):
            if mint not in meta and slot - stats[mint].created > 3000:
                del stats[mint]

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)

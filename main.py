"""Hourly paper-trading bot for agent-fun/bars-replay/v1 (hello / batch / orders).

Strategy, in one paragraph: every third hourly bar, once twelve bars of history
exist, each symbol gets two volatility-normalised trend scores -- a 12-bar
momentum z-score and a 24-bar z-score (each trailing log return divided by the
hourly volatility over the same span, scaled by sqrt(span)). The median 24-bar
score across the universe names the market regime. In an up regime
(median > 0.3) the bot holds the strongest 12-bar momentum names at 24% of
equity each, because beating buy-and-hold there means participating. In a down
regime (median < -0.3) it only buys names whose 12-bar momentum is strong
relative to their 24-bar fall -- a dip that has started to turn -- at 18% each,
and otherwise sits in cash. In between it uses the same blend score with a
lower bar at 20% each. At most four positions are held (the 25% weight cap
makes four the smallest full book), positions are kept for at least twelve
bars unless their score collapses, a challenger must beat the weakest held
name by a full z point to force a swap, and positions are only ever bought or
sold whole -- never resized -- so turnover stays low against the 15 bps
per-side fee-plus-slippage and pool-impact cost. A late-window insurance rule
guarantees the eight-trade guardrail: from bar 54, if fewer than ten orders
have been sent, the best-scoring unheld names are bought small regardless of
the entry threshold. Everything is deterministic: no clock, no randomness, no
environment reads; the same bars always produce the same orders.
"""

import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- Tunable constants (chosen on the dev window, kept deliberately plain) ---
START_BAR = 12          # first bar with enough history to score
EVAL_EVERY = 3          # re-evaluate the book every third hourly bar
MIN_HOLD_BARS = 12      # a position is not sold for score alone before this
MAX_POSITIONS = 4       # 4 x 24% is a full book under the 25% weight cap
SWAP_MARGIN = 1.0       # z-points a challenger must beat the weakest held by
MAX_SLIPPAGE_BPS = 400  # bound the fill move from the latest close
INSURANCE_BAR = 54      # late-window guardrail insurance starts here
INSURANCE_ORDERS = 10   # orders sent by then, else buy best names small
INSURANCE_WEIGHT = 0.12

# Regime table: (score kind, entry threshold, exit threshold, position weight)
UP_REGIME = ("momentum", -0.2, -0.8, 0.24)
MID_REGIME = ("blend", 0.6, 0.1, 0.20)
DOWN_REGIME = ("blend", 0.8, 0.2, 0.18)

# --- Mutable run state (one process, one replay) ---
closes = {}       # symbol -> list of closes, one per batch seen
entered_at = {}   # symbol -> seq when the current position was first seen
orders_sent = 0   # orders returned so far, for the trade-count guardrail


def z_score(history, span):
    """Trailing log return over `span` bars, in units of its own volatility."""
    span = min(span, len(history) - 1)
    if span < 3:
        return 0.0
    window = history[-span - 1:]
    hourly = [math.log(window[i] / window[i - 1]) for i in range(1, len(window))]
    vol = statistics.pstdev(hourly)
    if vol <= 0.0:
        return 0.0
    return math.log(window[-1] / window[0]) / (vol * math.sqrt(span))


def score_book(symbols):
    """Return (scores, entry, exit, weight) for the current market regime."""
    momentum = {s: z_score(closes[s], 12) for s in symbols}
    trend = {s: z_score(closes[s], 24) for s in symbols}
    market = statistics.median(trend.values())
    if market > 0.3:
        kind, entry, exit_, weight = UP_REGIME
    elif market < -0.3:
        kind, entry, exit_, weight = DOWN_REGIME
    else:
        kind, entry, exit_, weight = MID_REGIME
    if kind == "momentum":
        scores = momentum
    else:
        # Dip-turn blend: recent strength minus the longer fall it reverses.
        scores = {s: 0.7 * momentum[s] - 0.7 * trend[s] for s in symbols}
    return scores, entry, exit_, weight


def choose_book(state, scores, entry, exit_):
    """The set of symbols to hold after this evaluation.

    Held names survive while their score stays above the exit line or while
    they are younger than MIN_HOLD_BARS; free slots go to the best-scoring
    names above the entry line; a strong challenger can still force out the
    weakest mature holding when it beats it by SWAP_MARGIN.
    """
    held = set(state.positions)
    ranked = sorted(scores, key=lambda s: (-scores[s], s))
    chosen = set()
    for symbol in held:
        young = state.seq - entered_at.get(symbol, state.seq) < MIN_HOLD_BARS
        if scores[symbol] > exit_ or young:
            chosen.add(symbol)
    for symbol in ranked:
        if len(chosen) >= MAX_POSITIONS:
            break
        if symbol not in chosen and scores[symbol] > entry:
            chosen.add(symbol)
    if len(chosen) >= MAX_POSITIONS:
        for symbol in ranked:
            if symbol in chosen or scores[symbol] <= entry:
                continue
            mature = [h for h in chosen
                      if h in held and state.seq - entered_at.get(h, state.seq) >= MIN_HOLD_BARS]
            if not mature:
                break
            weakest = min(mature, key=lambda h: scores[h])
            if scores[symbol] > scores[weakest] + SWAP_MARGIN:
                chosen.discard(weakest)
                chosen.add(symbol)
    return chosen


def orders_for(state, chosen, weight):
    """Whole-position orders moving the book to `chosen` at `weight` each.

    Sells go out in the same reply as buys; the harness fills sells first at
    the next open, but a sell's proceeds never fund a same-reply buy, so each
    buy is sized against cash on hand and the weight cap room, and skipped
    when the remaining cash cannot fund a minimum-notional order.
    """
    global orders_sent
    held = set(state.positions)
    orders = []
    for symbol in sorted(held - chosen):
        orders.append({
            "side": "sell",
            "symbol": symbol,
            "qty": state.positions[symbol].qty,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        })
    cash = state.cash
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    for symbol in sorted(chosen - held):
        room = state.weight_room(symbol)
        budget = min(int(weight * state.equity), room, cash)
        if budget < min_notional:
            continue
        orders.append({
            "side": "buy",
            "symbol": symbol,
            "notional_quote_units": budget,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        })
        cash -= budget
    orders_sent += len(orders)
    return orders


def on_batch(state, batch):
    """One batch of hourly bars in, the orders decided on it out."""
    symbols = [entry["symbol"] for entry in state.hello["symbols"]]
    for symbol in symbols:
        close = state.close(symbol)
        if close is not None:
            closes.setdefault(symbol, []).append(close)
    for symbol in state.positions:
        entered_at.setdefault(symbol, state.seq)
    for symbol in list(entered_at):
        if symbol not in state.positions:
            del entered_at[symbol]
    if state.warming_up or state.seq < START_BAR:
        return []
    if any(len(closes.get(s, [])) < START_BAR for s in symbols):
        return []
    scores, entry, exit_, weight = score_book(symbols)
    # Guardrail insurance: never finish a window under the trade minimum.
    if state.seq >= INSURANCE_BAR and orders_sent < INSURANCE_ORDERS:
        ranked = sorted(scores, key=lambda s: (-scores[s], s))
        chosen = set(state.positions)
        for symbol in ranked:
            if len(chosen) >= MAX_POSITIONS or orders_sent + len(chosen) >= INSURANCE_ORDERS + 4:
                break
            chosen.add(symbol)
        if chosen != set(state.positions):
            return orders_for(state, chosen, INSURANCE_WEIGHT)
        # Already holding a full book but still short of trades: rotate the
        # weakest holding into the best unheld name once.
        unheld = [s for s in ranked if s not in chosen]
        if unheld and chosen:
            weakest = min(chosen, key=lambda s: scores[s])
            chosen.discard(weakest)
            chosen.add(unheld[0])
            return orders_for(state, chosen, INSURANCE_WEIGHT)
        return []
    if state.seq % EVAL_EVERY != 0:
        return []
    chosen = choose_book(state, scores, entry, exit_)
    if chosen == set(state.positions):
        return []
    return orders_for(state, chosen, weight)


if __name__ == "__main__":
    makefun_bars.run(on_batch)

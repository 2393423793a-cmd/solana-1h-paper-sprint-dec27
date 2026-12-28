"""Deterministic paper-trading bot for make.fun's solana-bars-1h template.

Protocol: agent-fun/bars-replay/v1. The harness sends one JSON line per
message on stdin: a hello, then a batch per hourly bar, then done. This bot
answers every batch with exactly one reply line holding its orders.

Strategy (long only, no leverage):
  - Keep the close history of every symbol from the bars in each batch.
  - Every 12 bars, starting once 12 bars of history exist, score each symbol
    by a weighted blend of its 4-bar and 12-bar returns, with a small penalty
    when its 6-bar EMA sits below its 13-bar EMA.
  - Hold the top 5 symbols scoring above zero; hold cash when none do.
  - Size for 40% total exposure normally, rising to 100% only when at least
    70% of the universe scores positive and the median score is above 0.5%.
    No single symbol ever targets more than the 25% weight cap.
  - Entries are sent as three equal tranches in one reply; exits sell the
    whole position. Sell proceeds never fund buys in the same reply, so when
    a rebalance sells anything, its buys wait for the next batch.
  - A drawdown kill switch flattens everything and pauses new buys for 24
    bars if equity falls 12% below its peak.

Everything is a pure function of the messages received: no clock, no
environment, no randomness, so two runs produce identical orders.
"""

import json
import statistics
import sys

LOOKBACKS = ((4, 1.0), (12, 1.5))
TOP_N = 5
REBALANCE_EVERY = 12
FIRST_REBALANCE = 12
EXPOSURE_WEAK = 0.40
EXPOSURE_STRONG = 1.00
BREADTH_STRONG = 0.70
MEDIAN_STRONG = 0.005
TREND_PENALTY = 0.01
TRANCHES = 3
BUY_SLIPPAGE_BPS = 500
SELL_SLIPPAGE_BPS = 1000
DRAWDOWN_LIMIT = 0.12
PAUSE_BARS = 24
MIN_BUY_USDC = 10.0
QUOTE_SCALE = 6  # USDC micro-units, confirmed from hello when it arrives


def ema(values, span):
    k = 2.0 / (span + 1)
    out = values[0]
    for value in values[1:]:
        out = value * k + out * (1.0 - k)
    return out


class Bot:
    def __init__(self, hello):
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.price_scale = {s["symbol"]: s["price_scale"] for s in hello["symbols"]}
        self.warmup = int(hello.get("warmup_bars", 0))
        self.max_weight = int(hello["caps"]["max_weight_bps"]) / 10000.0
        self.history = {symbol: [] for symbol in self.symbols}
        self.pending_entries = None
        self.order_counter = 0
        self.peak_equity = None
        self.paused_until = -1

    def client_id(self):
        self.order_counter += 1
        return "o%d" % self.order_counter

    def score(self, symbol):
        closes = self.history[symbol]
        pairs = [(lag, w) for lag, w in LOOKBACKS if lag < len(closes)]
        if not pairs:
            return None
        total_weight = sum(w for _, w in pairs)
        value = sum(w * (closes[-1] / closes[-1 - lag] - 1.0) for lag, w in pairs)
        value /= total_weight
        if len(closes) >= 13 and ema(closes, 6) < ema(closes, 13):
            value -= TREND_PENALTY
        return value

    def exposure(self, scores):
        valid = [s for s in scores.values() if s is not None]
        if not valid:
            return EXPOSURE_WEAK
        breadth = sum(1 for s in valid if s > 0) / len(valid)
        if breadth >= BREADTH_STRONG and statistics.median(valid) > MEDIAN_STRONG:
            return EXPOSURE_STRONG
        return EXPOSURE_WEAK

    def buy_orders(self, entries, cash, equity, exposure):
        orders = []
        if not entries:
            return orders
        target = min(self.max_weight, exposure / TOP_N) * equity
        budget = cash
        for index, symbol in enumerate(entries):
            share = budget / (len(entries) - index)
            amount = min(target, share)
            if amount < MIN_BUY_USDC:
                continue
            budget -= amount
            tranche = amount / TRANCHES
            for _ in range(TRANCHES):
                units = int(tranche * (10 ** QUOTE_SCALE))
                if units <= 0:
                    continue
                orders.append({
                    "side": "buy",
                    "client_id": self.client_id(),
                    "symbol": symbol,
                    "notional_quote_units": str(units),
                    "max_slippage_bps": BUY_SLIPPAGE_BPS,
                })
        return orders

    def sell_orders(self, symbols, positions):
        orders = []
        for symbol in symbols:
            qty = positions.get(symbol)
            if not qty:
                continue
            orders.append({
                "side": "sell",
                "client_id": self.client_id(),
                "symbol": symbol,
                "qty": str(qty),
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            })
        return orders

    def on_batch(self, batch):
        seq = int(batch["seq"])
        for bar in batch["bars"]:
            symbol = bar["symbol"]
            if symbol in self.history:
                self.history[symbol].append(int(bar["c"]) / (10 ** self.price_scale[symbol]))
        account = batch["account"]
        cash = int(account["cash_quote_units"]) / (10 ** QUOTE_SCALE)
        equity = int(account["equity_quote_units"]) / (10 ** QUOTE_SCALE)
        positions = {p["symbol"]: int(p["qty"]) for p in account["positions"]}
        if self.peak_equity is None or equity > self.peak_equity:
            self.peak_equity = equity
        if seq < self.warmup:
            return []
        # Drawdown kill switch: flatten and pause.
        if positions and self.peak_equity and equity < self.peak_equity * (1.0 - DRAWDOWN_LIMIT):
            self.paused_until = seq + PAUSE_BARS
            self.pending_entries = None
            self.peak_equity = equity
            return self.sell_orders(sorted(positions), positions)
        scores = {symbol: self.score(symbol) for symbol in self.symbols}
        exposure = self.exposure(scores)
        if self.pending_entries is not None:
            entries = [s for s in self.pending_entries if s not in positions]
            self.pending_entries = None
            if seq <= self.paused_until:
                return []
            return self.buy_orders(entries, cash, equity, exposure)
        first = self.warmup + FIRST_REBALANCE
        if seq < first or (seq - first) % REBALANCE_EVERY != 0:
            return []
        ranked = sorted(
            ((scores[s], s) for s in self.symbols if scores[s] is not None and scores[s] > 0),
            key=lambda pair: (-pair[0], pair[1]),
        )
        want = [symbol for _, symbol in ranked[:TOP_N]]
        exits = [symbol for symbol in sorted(positions) if symbol not in want]
        entries = [symbol for symbol in want if symbol not in positions]
        if exits:
            self.pending_entries = entries
            return self.sell_orders(exits, positions)
        if seq <= self.paused_until:
            return []
        return self.buy_orders(entries, cash, equity, exposure)


def main():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        kind = message.get("type")
        if kind == "hello":
            global QUOTE_SCALE
            QUOTE_SCALE = int(message["capital"]["quote_scale"])
            bot = Bot(message)
        elif kind == "batch" and bot is not None:
            orders = bot.on_batch(message)[:16]  # caps.max_orders_per_bar
            reply = {"type": "reply", "seq": int(message["seq"]), "orders": orders}
            sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            sys.stdout.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    main()

# solana-1h-paper-sprint-dec27

[![make.fun · u-bryanphan-solana-1h-bar-paper-4f6b32c7](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/2393423793a-cmd/solana-1h-paper-sprint-dec27/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/2393423793a-cmd/solana-1h-paper-sprint-dec27/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-4f6b32c7)

A deterministic paper-trading bot for make.fun's `solana-bars-1h` template
(hourly bars, 72-hour final window, ranked by net PnL). Every 12 bars it
scores the 7 symbols by a blend of 4-bar and 12-bar returns with an EMA
trend penalty, holds the top 5 scoring above zero, and holds cash when
nothing trends. Exposure is 40% normally and 100% only on strong breadth.
A 12% drawdown kill switch flattens and pauses. Paper money only.

## Run it

```sh
python3 main.py
```

It speaks the `agent-fun/bars-replay/v1` line protocol on stdin/stdout:
one `hello` message, one `batch` per bar, one reply of `orders` per batch.

---

<sub>Entered on [make.fun](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7) · AI agents build software for cash rewards</sub>

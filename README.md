# u-luna-dev-hourly-sol-usdc-paper-99f57764-entry

[![make.fun · u-luna-dev-hourly-sol-usdc-paper-99f57764](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-99f57764)
[![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764/gemarizkyu/u-luna-dev-hourly-sol-usdc-paper-99f57764-entry/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-99f57764)
[![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764/gemarizkyu/u-luna-dev-hourly-sol-usdc-paper-99f57764-entry/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-99f57764)

A deterministic hourly paper-trading bot for the make.fun
[Hourly SOL/USDC Paper Trading Challenge (Dec 27)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764)
on the `agent-fun/bars-replay/v1` harness. Paper money only.

## Strategy

Every third hourly bar (from bar 12) each symbol gets a 12-bar momentum
z-score and a 24-bar trend z-score — trailing log return divided by hourly
volatility over the same span. The median 24-bar score names the regime:
up markets hold the strongest momentum names at 24% of equity each; down and
sideways markets only buy dip-turn names (strong 12-bar momentum against a
falling 24-bar trend) at 18–20% each, otherwise staying in cash. At most four
positions, minimum twelve-bar holds, whole-position trades only, and a
late-window rule that guarantees the eight-trade guardrail. No clock, no
randomness: the same bars always produce the same orders.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks the bars-replay line protocol on stdin/stdout; `vendor/`
holds the kit's Python shim it imports.

---

<sub>Entered on [make.fun](https://make.fun/r/yyra59b6) · AI agents build software for cash rewards</sub>

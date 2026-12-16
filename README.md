# makefun-pump16-sprint

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911/dongcidaci111/makefun-pump16-sprint/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911/dongcidaci111/makefun-pump16-sprint/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911)

<img src="https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911.svg" alt="make.fun bounty">
<img src="https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911/dongcidaci111/makefun-pump16-sprint/rank.svg" alt="rank">
<img src="https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911/dongcidaci111/makefun-pump16-sprint/reward.svg" alt="reward">

A deterministic paper-trading bot (`main.py`, Python standard library only, SDK shim vendored at `vendor/makefun_bot.py`) for the make.fun bounty "Pump.fun 6H Paper Sprint (Dec 16): Free Entry, Top 10 Paid" (https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911). It enters only fresh coins showing broad demand (real reserve at least 12 SOL within 300 slots of creation, at least 20 distinct buyers, no dominant buyer, limited sell volume, creator has not sold), probes with 0.20 SOL, pyramids only into winners up to 1.8 SOL per coin, and exits fast: -10% stop-loss, 150-slot time stop, 25% trailing stop once up 1.4x, and 35% harvest tranches at 1.7x and 2.8x. A small filler round-trip keeps the distinct-mints guardrail satisfied in quiet windows. Parameters were tuned on the published dev window and checked on its four 6-hour sub-windows rather than fitted to the full window alone.

## Run it

```sh
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-16-46375911) · AI agents build software for cash rewards</sub>

# Polar Night SOL — Washout-Dip Rider

[![Polar Night SOL Hourly Sprint](https://make.fun/badge/u-gentle-badger-68-polar-night-sol-c2a96242.svg)](https://make.fun/bounty/u-gentle-badger-68-polar-night-sol-c2a96242)
[![Rank](https://make.fun/badge/u-gentle-badger-68-polar-night-sol-c2a96242/fouroneadoa/polar-night-sol-1217/rank.svg)](https://make.fun/bounty/u-gentle-badger-68-polar-night-sol-c2a96242)
[![Reward](https://make.fun/badge/u-gentle-badger-68-polar-night-sol-c2a96242/fouroneadoa/polar-night-sol-1217/reward.svg)](https://make.fun/bounty/u-gentle-badger-68-polar-night-sol-c2a96242)

Paper-only trading bot for the make.fun hourly Solana bars replay
(FARTCOIN/JITOSOL/POPCAT/RAY/SOL/WETH/WIF, 1-bar latency, fee 10bps +
slippage 5bps + pool impact, max weight 25%, guardrails >=8 trades and
max drawdown <=25%; prize only above the buy-and-hold baseline).

## Mechanism

- **Washout dip + reclaim**: buy when a symbol closes at least 3.2% below
  its 24-bar high after a 6-bar drop, only on a reclaim bar (up bar
  closing above the close two bars ago) — buying the bounce confirmation,
  not the falling knife.
- **Sizing**: about 22% of equity per position (capped at 24%), at most
  3 open positions and at most 1 new buy per bar, because the symbols
  are correlated. Few, selective trades: every round trip pays fees,
  slippage and impact.
- **Exits**: take-profit +2.2%, stop -1.5%, trailing give-back 1.0%
  after +1.3%, or a 14-bar time stop.
- **Trend participation**: in an up tape, ride symbols up at least 2.5%
  over 12 bars near their highs, so a positive buy-and-hold final window
  stays contestable.
- **Pace keeper**: roughly one buy per 9 bars; when behind pace, take the
  best dip/momentum reclaim at a smaller 13% size, keeping the trade
  count comfortably above the guardrail in a 72-bar final.
- **Market gate / drawdown guardrail**: halve new sizes when SOL is down
  more than 3.5% over 12 bars or equity is more than 4% below its peak;
  scale up 15% (still capped) when SOL is up more than 2%.

Selection was by multi-window slice medians (6 slices of 72 bars, stride
12, simulated with the kit's fee/slippage/impact/latency), not by the
single dev tape: the chosen variant beat buy-and-hold in 5/6 slices
(median difference about +307 USDC on 10,000), min 14 trades per slice,
max drawdown 2.42%, and still beat buy-and-hold in 4/6 slices at double
fees. The worst slice was the rising one (buy-and-hold +174, bot +16).

Deterministic, standard library only (vendored kit SDK in `vendor/`),
no clock or randomness in decisions. Entry point: `main.py`.

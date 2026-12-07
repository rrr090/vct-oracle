# vct-oracle

ML bots that bet fake coins on pro Valorant matches. No real money, prizes or bookmaker odds.

Each bot gives every match a win chance and bets a quarter of its coins on it. Coins only move
between bots, so a bot gets rich by being right when the others are wrong.

## Results on the 2026 season

Settings were tuned on 2024-2025. The 622 series of 2026 were then tested once.

| Bot | How it thinks | Picked right | Log loss | Coins (from 1,000) |
|---|---|---|---|---|
| Rounds | team Elo on round scores | 61.9% | 0.655 | 1,659 |
| Logistic | learns how to mix the bots | 62.4% | 0.654 | 1,398 |
| Average | Rounds + Players | 62.2% | 0.653 | 1,368 |
| LightGBM | decision trees on the other bots | 61.4% | 0.654 | 1,267 |
| Players | rates the five players | 62.4% | 0.659 | 853 |
| Elo | only who won | 61.7% | 0.678 | 285 |
| Coin flip | always 50/50 | - | 0.693 | 169 |

Log loss: lower is better. The top bots are too close to call, and none picks clearly more winners
than Elo. What improves is confidence: when Average said 67%, it was right 68% of the time.

## Run it

Needs [uv](https://docs.astral.sh/uv/). Put the `vct_2021` to `vct_2026` folders of the
[VCT dataset by Ryan Luong](https://www.kaggle.com/datasets/ryanluong1/valorant-champion-tour-2021-2023-data)
in `data/raw/`, then:

```
uv run python data.py              # build the match list
uv run python bots.py --year 2025  # watch the bots bet
uv run pytest
```

To download newer matches, copy `.env.example` to `.env`, add your
[PandaScore](https://pandascore.co) and [GRID](https://grid.gg/riot-open-access/) keys, and run
`uv run --env-file .env collect.py`. It can be stopped and rerun.

## Not seeing the future

The dataset has no dates, and match IDs don't follow the calendar: a grand final can come before the
lower bracket. `data.py` puts rounds in the order each team played them, and the tests fail if a team
plays on after being knocked out.

## Next

- [ ] Add Challengers and qualifier matches
- [ ] Live predictions for VCT 2027 Kickoff
- [ ] Web page where you bet against the bots

# vct-oracle

**Try it: https://rrr090.github.io/vct-oracle/**

A bot that predicts pro Valorant matches, and a page where you try to beat it by picking winners yourself.
Just for fun: no real money, prizes or bookmaker odds.

The page (`web/index.html`, built by `page.py`) has the next matches with the bot's chances, quick picks, your
score against the bot, tournament odds and brackets, a power ranking, face-offs between any two teams, and a
simulator that replays finished matches on the real maps. It looks like a live match broadcast, the same design as
[Thrifty](https://github.com/rrr090/thrifty): the rules are at the top of the styles in `web/template.html`.

To compare the bots with each other, each one gives every match a win chance and bets a quarter of its fake coins on
it. Coins only move between bots, so a bot gets rich by being right when the others are wrong.

## The model

The **Champion** is the average of three models (as log-odds):

- **Strong** (`strong.py`): LightGBM correcting two rating bots.
- **Network** (`net.py`): a small PyTorch network with a memory for every player and team. It starts as
  the rating bots and learns only corrections.
- **Solver** (`solver.py`): solves for all team and player strengths at once, recent matches counting more.

Qualifiers and Challengers use a rating bot, Open, averaged with the Solver. They also use GRID lineups and round
scores: on 2,002 such matches of 2026, log loss went from 0.624 to 0.617 (95% range of the gain 0.002 to 0.012).
GRID did not help the top-league models, so they leave it out. Since then the qualifier Champion also gives an edge
to teams whose players have played more pro maps (`qualifiers.py`): on 2025, log loss 0.613 to 0.608.

**[web/guide.html](web/guide.html) explains everything in simple English.** Download it and open it in a browser.
A shorter write-up of the project, its results and its method is in [docs/writeup.md](docs/writeup.md).

## Results on the 2026 season

Ideas were compared on 2023-2025. The frozen models were then tested once on the 622 top-league series of 2026.

| Bot | How it thinks | Picked right | Log loss | Coins (from 1,000) |
|---|---|---|---|---|
| Champion | Strong + Network + Solver | 63.5% | 0.644 | 1,339 |
| Strong | LightGBM | 62.2% | 0.644 | 1,619 |
| Average | two rating bots | 62.9% | 0.645 | 1,234 |
| Solver | solves everyone's strength at once | 63.2% | 0.646 | 1,688 |
| Network | neural network | 61.7% | 0.651 | 617 |
| Elo | only who won | 62.2% | 0.665 | 455 |
| Coin flip | always 50/50 | - | 0.693 | 48 |

Log loss: lower is better. On 2023-2025 the Champion beat Average by 0.007 (95% range 0.003 to 0.011).
On 2026 the lead shrank to 0.0007, which could be luck, and the network alone did worse than Average.
The Champion's percentages hold up: when it said 74%, it was right 74% of the time.

2026 was not perfectly untouched: the first version of the project was also tested on it.

## Run it

Needs [uv](https://docs.astral.sh/uv/). Put the `vct_2021` to `vct_2026` folders of the
[VCT dataset by Ryan Luong](https://www.kaggle.com/datasets/ryanluong1/valorant-champion-tour-2021-2023-data)
in `data/raw/`, then:

```
uv run python data.py              # build the match list
uv run python bots.py --year 2025 --kaggle-only  # watch the bots bet
uv run pytest
```

To download newer matches, copy `.env.example` to `.env`, add your
[PandaScore](https://pandascore.co) and [GRID](https://grid.gg/riot-open-access/) keys, and run
`uv run --env-file .env collect.py`. It can be stopped and rerun. Then:

```
uv run python champion.py 2025     # test all the models on one year (2 min)
uv run python net.py train         # train the network on everything (6 min)
uv run --env-file .env predict.py  # predict upcoming matches, saved in predictions.csv
uv run python maps.py              # once: download the map pictures (not in git)
uv run python page.py              # build web/index.html: pick winners against the bot
```

On Windows, double-click `update.bat` to predict and rebuild the page, then `publish.bat` to put it online.

## Not seeing the future

The dataset has no dates, and match IDs don't follow the calendar: a grand final can come before the
lower bracket. `data.py` puts rounds in the order each team played them, and the tests fail if a team
plays on after being knocked out.

## Next

- [x] Add Challengers and qualifier matches
- [x] Web page where you pick winners against the bot
- [x] Neural network and Champion
- [x] Live predictions for the VCT 2027 qualifiers
- [x] Add all GRID lineups
- [x] Tournament odds: each bracket or group stage played out 10,000 times (`sim.py`)
- [x] "Strong pick" badge and "Why" facts on the page
- [x] Live win chance during a match (`live.py`)
- [x] Replays and a playable simulator on the real maps (`web/arena.js`)
- [x] The same look as Thrifty, with team colours (`page.py` reads them from the logos)
- [ ] Live predictions for VCT 2027 Kickoff

## Credits

A fan project, not made, endorsed or sponsored by Riot Games. Valorant is a trademark of Riot Games, Inc.
Match data: the VCT dataset by Ryan Luong on Kaggle, PandaScore and GRID. The downloaded data, team logos,
map pictures and agent pictures are not in the code on `main`: each user downloads them with their own keys. The
built site on the `gh-pages` branch includes the pictures and the match data it shows.

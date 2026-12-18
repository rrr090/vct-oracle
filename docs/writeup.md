# VCT Oracle: predicting pro Valorant matches

## Summary

VCT Oracle gives a win chance for every pro Valorant (VCT) match before it starts. A group of bots then bet
fake coins against each other with these chances. No real money is involved, and the data providers' terms
also forbid that use. The main model, the Champion, is an average of three models. I tested it once on all 622
top-league series of 2026, after all choices were made. It had a log loss of 0.644 and picked the winner 63.5%
of the time. Plain Elo had 0.665. For qualifiers and Challengers, adding GRID lineups improved log loss from
0.624 to 0.617 on 2,002 matches of 2026. When that model gave a team 80% or more, it was right 84% of the time.
A later change, an edge for teams with more experienced players, improved 2025 qualifiers from 0.6133 to 0.6084.

| Exam (2026) | Matches | Model | Log loss | Picked right |
|---|---|---|---|---|
| Top leagues | 622 | Champion | 0.644 | 63.5% |
| | | Average of two rating bots | 0.645 | 62.9% |
| | | Plain Elo | 0.665 | 62.2% |
| | | Coin flip | 0.693 | 50% |
| Qualifiers | 2,002 | Without GRID lineups | 0.624 | 64.3% |
| | | With GRID lineups | 0.617 | 65.2% |

Log loss measures how good the percentages are. Lower is better.

## Data

| Source | What it gives | What it lacks |
|---|---|---|
| Kaggle VCT dataset (from VLR.gg) | 12,725 matches with players, kills, damage, agents, round scores | Dates. After 2022, only the top leagues |
| PandaScore API | About 18,500 results with exact dates, the schedule, current rosters | Round scores and player stats |
| GRID Open Access | Round scores and lineups for up to 7,199 matches, many from Challengers | Combat score and damage |

`history.py` joins the three sources into one list in date order. The hard part is names. One source says
"Mega Minors" where another says "NRG", and a player can be "cryocells" or "cryo". Matches are joined by team
names, winner, event and date. Every top-league match from 2024 to 2026 was found. This plain step helped more
than the complex models: with real dates and the extra matches, the Average bot on 2026 went from 0.653 to 0.645.

The main rule is that a model never sees the future. Every prediction uses earlier matches
only (a walk-forward test). One test changes a match's result and checks that the prediction for that match
does not move. The years also have fixed jobs: earlier years for training, 2023 to 2025 for choosing ideas and
settings, and 2026 as a final exam, looked at once.

## Models

- **Rating bots** (`ratings.py`). Elo looks only at who won. Rounds also uses the round score. Players gives
  each player a rating, and a team is the average of its five. Average is the mean of Rounds and Players.
- **Solver** (`solver.py`). On each match day it finds the strengths of all teams and players at once that best
  explain every past result (scipy optimization). A match's weight halves every 280 days, and every strength
  is pulled a little towards average. So it can re-judge an old win when the opponent later turns out
  strong, which Elo cannot do.
- **Strong** (`strong.py`). LightGBM that corrects two rating bots.
- **Network** (`net.py`). A small PyTorch model with 2,263 parameters. Each player has a memory of 8 numbers and
  each team 4. It starts as the Average bot and learns only corrections, which begin at zero. It also predicts
  maps, rounds and player stats. Five copies are trained and averaged.
- **Champion**. The average of Strong, Network and Solver in log-odds. Strong and Network agree closely
  (correlation 0.98), and the Solver less so (about 0.9), which is why adding the Solver helps.

Qualifiers use a separate model (`qualifiers.py`): the Open rating bot (Rounds tuned for smaller leagues) and
the Solver, averaged, with GRID lineups. The ratings treat a new player as average, which is too kind in
smaller leagues. So the model adds an edge for the team whose five players have played more pro maps. The
edge stops growing at about 20 maps against none. On 2025, refitted each quarter on earlier matches only, log
loss went from 0.6133 to 0.6084 (95% range of the gain: 0.0021 to 0.0077). In 2024 it did nothing, because that
was the first year with player data.

## Method

All ideas were compared on 2023 to 2025. There the Champion beat Average by 0.007 (95% range 0.003 to 0.011).
On the 2026 exam the lead shrank to 0.0007, which could be luck, and the network alone (0.651) did worse than
Average. The 95% ranges come from a bootstrap: the matches are resampled 4,000 times and the middle 95% of
the gains is kept. A gain under about 0.003 is treated as probably luck. The percentages hold up well: when the Champion said 70 to 80% (74% on average), it was right 74% of the time.

Many ideas did not work:

| Idea | Result |
|---|---|
| Lower a team's rating when it changes players | Worse in 2024 and 2025 |
| 30 extra LightGBM inputs (form, map strength, rest days) | Worse: too many inputs for too few matches |
| 60 checks for patterns in the Champion's mistakes | None stood out; luck alone gives about 3 false alarms |
| GRID lineups for the top-league models | Slightly worse on 2025 |
| Momentum, win streaks, rest days, LAN, playoffs | No change, LAN worse |
| Whole-History Rating | As good as the Solver, but slower |
| Training on the GPU | Nearly 3 times slower |
| Qualifiers: trust a team's old rating less after a roster change or a break of 45+ days | About 0.001 better, within luck; worse in the 2025-26 offseason |
| Qualifiers: a separate, less sure scale for October to January | Better in 2024-25, worse in 2025-26 and 2026-27 |
| Solver: a team that swaps 3 or more players at once starts as a new team | Worse in every year from 2023 to 2026, most at Kickoff |
| Solver: a strength for each region, added to each team's | Worse on the 179 international matches of 2023-25 |
| Champion: weights or a confidence scale fitted on earlier years, also separate ones for Kickoff or best-of-5 | No better than equal weights; the Kickoff weights were worse |
| Qualifiers: player form from GRID damage and kill-death difference per round | About 0.001 better, within luck; worse from October to January |
| Qualifiers: other Solver settings for smaller leagues (half-life 140 or 560 days, other pulls) | All within 0.001 of the current settings |
| 14 round habits from GRID, for top leagues and qualifiers: pistol rounds, rounds after the first kill (won or lost), post-plant, retakes, attack side, coming back from behind at half, close maps, how much the top fragger carries, multi-kill rounds, headshot rate, damage per kill, consistency | None helped by more than 0.0012; all together made things worse. Most of them measure team strength again (correlation with the model's opinion up to 0.7) |
| The map veto from the Kaggle draft data: which maps, who picked them, and each team's record on them | A team's past record on a map did not predict its results there (the weight turned negative in 2025 and 2026). The team that picked a map won 52.6% of those maps, but in a best-of-3 each team picks one, so it cancels out. No allowed source gives the veto before a match anyway |
| Pick and ban habits, as a sign of what teams know from practice | No effect on single maps or deciders |
| Player age, from PandaScore birthdays (average and youngest of the five) | Younger teams did better than expected in 2023 and 2024 but not in 2025. Fitted on earlier years: 0.003 better in 2024, 0.001 worse in 2025 |
| Shared nationality or language in the five, from PandaScore | No steady link with the Champion's mistakes; slightly worse in both test years |
| Less (or more) confidence in the weeks after a new patch, from PandaScore's patch for each match | The fitted change flips from year to year; no gain |
| Main agents in the patch's meta: each player's agents over their last 20 maps, against how often pros picked each agent earlier on the same patch. Tried as the five's average fit, the worst player's fit, players whose top agent is picked under 10% of the time, and how much the fit fell since the meta two months before | None helped: 0.002 to 0.005 worse in 2024, within 0.0004 in 2025, no better at Kickoff. Meta fit alone hardly goes with winning (correlation -0.06 to +0.05). Pros follow the meta: only 35% have the same top agent as four months before, so a team with mains out of meta is rare |
| Kickoff: give players promoted from Challengers their GRID rating (Solver with GRID lineups inside the Champion) | No change: +0.0002 in 2024, +0.0001 in 2025, Kickoff alike. Only 14 of 220 (2024) and 20 of 248 (2025) Kickoff players had never played in a top league, and GRID knew few of them well (0 and 8). The Kickoff problem is known players in new teams, not unknown players |

I list these because a reader can only judge the gains if they know how many ideas were tried. When many
ideas are tested, a few will look good by chance.

## Extras

- **Tournament simulator** (`sim.py`). It plays the rest of each bracket or group stage 10,000 times, using the
  Champion's chance for every match. It handles brackets linked by PandaScore, round robin, Swiss and GSL
  groups. While adding group stages I found a bug: the upper-final winner of a triple-elimination bracket
  came out 10th. Teams that leave a bracket by winning are now ranked by who needed the fewest rounds.
- **Live win chance** (`live.py`). It turns the pre-match chance into a chance to win one round, then counts
  what is left: the rest of this map (with overtime), then the next maps. Rounds already played count a
  little as today's form. It reads the score from GRID every 30 seconds.
- **Web page** (`page.py`). Upcoming matches, a slider to bet fake coins against the bots, tournament odds and
  a "Strong pick" badge for 80% or more.
- **Real maps** (`maps.py`). Each map's minimap picture (Riot's, from valorant-api.com) is turned into a floor plan:
  walls, boxes and bomb sites, read from the colours. All 13 maps work, and all 163 recorded player positions I
  checked on Abyss landed on the floor.
- **Map simulator and game** (`web/arena.js`). Ten bots play a match round by round on the real maps. Where they
  gather, hold and plant is worked out from the floor plan by walking distance and lines of sight. A team that aims
  better wins more rounds; I measured how much over 12,000 simulated rounds, so each team's aim can be set to give
  the bot's chance for the match. Attack wins about 52% between equal teams. The same engine runs a small game where
  you play one of the five. Ramps, heights, ropes, teleporters and agents' abilities are left out.
- **Real replays.** Two kinds of round. If `record.py` was running during the match, the round shows where the players
  really were, about every four seconds; between two recordings the path is a guess. If not, the round is searched for
  among simulated rounds until one ends like the real one (GRID has the winner, how it ended, the plant, the kills and
  the first kill): 348 of 374 real rounds were matched exactly and 366 within one kill. There the movement is made up.

## What I learned and the limits

- The results seem close to the limit of public data. Very different methods end at almost the same score.
  When two top-league teams met again within 30 days, the same team won only 52% of the time (207 rematches
  since 2023). Things like practice results or illness are not in the data.
- With little data, a neural network should start from a model that works. My first version learned from
  zero and overfitted. It needed three versions to beat the Average bot in both test years.
- 2026 was not fully untouched, because an early version was also tested on it. The experience edge has not
  had a fresh test yet. The 2027 Kickoff, expected to start on January 14, will be the first. Every prediction is saved
  with its time in `predictions.csv`.
- Lineups matter a little. With the five who really played instead of the team's last five, the Solver was 0.0012
  better over all 2025-26 top-league series and 0.007 better on the one in five where the lineup had changed. The
  page uses each day's PandaScore roster; GRID shows the real five only once a match is live. So when a match goes
  live, `record.py` and `live.py` read the five from GRID. If it is not the five the bot expected, they run the bot
  again and move its chance by the difference (`lineup.py`, saved in `lineups.csv`). The live win chance and the
  match page use the new number. The saved prediction and the bot's record do not change. Matching GRID's spellings
  to the roster was the hard part: on the first 10 matches checked, three "changes" were really the same player
  spelled two ways ('Lazz' and 'laz', 'n1a' and 'nia', 'papii' and 'papichulo'). The five real changes left are too
  few to show whether it helps; the 0.007 above is the evidence for now.
- Kickoff is the weak spot. On the 164 Kickoff series of 2024-25 the Champion had a log loss of 0.659 and was right
  58.5% of the time while it said 63%; the rest of the season was 0.613 to 0.618 and about 65%. A separate Kickoff
  scale did not fix it, so what is missing is probably offseason news (new coaches, roles, signings), not a setting.
- Coins are a noisy score. The Solver ended 2026 with the most coins (1,688) without the best log loss.

## Skills shown

- Python, pandas and numpy for data cleaning and joining messy sources
- scipy optimization with sparse matrices, time weights and regularization
- LightGBM and scikit-learn logistic regression
- PyTorch: a custom network, multi-task loss, ensembles
- REST and GraphQL APIs (PandaScore, GRID) with resumable downloads
- Testing with pytest, including tests against data leakage
- Experiment design: walk-forward tests, a held-out exam, bootstrap ranges, reporting negative results

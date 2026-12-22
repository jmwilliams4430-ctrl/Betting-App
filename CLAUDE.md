# Prop Streaks: notes for Claude

Static ES-module site (no build step), deployed by GitHub Pages from `claude/keen-hypatia-jlpx2l`.
`scripts/build-data.mjs` (run by `.github/workflows/pages.yml`) fetches ESPN, Kalshi and Polymarket US
on a schedule (hourly 10am-11pm ET, every 20 min 4-9pm ET, every 4h overnight) and publishes `data/*.json` to https://jmwilliams4430-ctrl.github.io/Betting-App/data/.
Run `node --test test/*.test.mjs` before pushing.

## Giving picks ("give me picks for tonight")

1. Refresh the data: `gh api repos/jmwilliams4430-ctrl/Betting-App/actions/workflows/pages.yml/dispatches -X POST -f ref=claude/keen-hypatia-jlpx2l`,
   then wait for the run to complete (until-loop on its status). The job log also has `Matchups <LEAGUE>`
   groups with injuries and defense-vs-position, useful for the "why".
2. `python3 tools/screen.py nba YYYY-MM-DD` (US Eastern date of the games; also `nfl`). It ranks props by
   edge = trust x (model chance - cheaper venue's cost). Check injuries (DTD = avoid) before using a pick.
   Its L10 lists run oldest -> newest. NFL has no usage-trend adjustment yet, so the biggest NFL "edges"
   are often players whose role just shrank (12/20: Kyren Williams 4 and 6 carries last two games, priced
   23%). Check the last 2-3 games and the team's injury line (QB out?) before trusting a big NFL edge.
   **Star-teammate-out boost (NBA):** the screen prints which 18+ ppg players are OUT/DTD today and adds
   pts +7, PRA +9, pts+reb/pts+ast +7, ast +6 points to teammates' props (★ tag) when the absence is new
   (star played 6+ of the teammate's last 10). DTD stars are only flagged (☆) - re-check near tip.
   `--boosted` lists just those props. Backtest: `tools/backtest_teammate.py` (+9 to +12 actual vs model
   for new absences; long absences and reb/3PM show nothing). The market prices news it already has
   (12/21: KAT 15+ pts at 93% with Brunson out), so the edge is in news that breaks late: run the build
   and `--boosted` again 60-90 min before tip, after injury reports update.
3. Give a table: bet, venue (cheaper one), units, stake, payout if it hits. The user's unit is **$3** (was $5 through 12/18).
   Default shape: ~75-80% singles at the listed lines, one 2-3 leg combo (each leg 70%+ calibrated model,
   different games) for ~20-25%. Don't stack two bets on the same game unless they're the best by far.
4. **Log every recommended bet in `tools/picks.json`** (stake, price, p_model = the screen's calibrated "model",
   p_raw = its "raw" number, combo legs with both) and commit it.
   That's how the picks get graded and the model learns.

## My picks tab and phone alerts

- The site's **My picks** tab reads `tools/picks.json` (today's bets with stake and payout, past days, record)
  and `data/alerts.json`. Pushing picks.json redeploys the site, so log picks before giving the table.
- `tools/alerts.py` runs in the build after the data refresh (every 20 min 4-9pm ET, hourly otherwise). It pushes
  to the user's phone via ntfy (repo secret `NTFY_TOPIC`; without it, alerts only show on the tab):
  an 18+ ppg star newly ruled OUT since the previous build (with up to 3 teammates' boosted props, edge 3%+),
  and "Today's picks are up" when picks.json gains bets for today. Outs known before today show on the tab
  marked "likely priced in" but don't buzz the phone.
  Outs also come from faster sources than ESPN's injury list (`tools/injury_news.py`): ESPN news headlines
  ("X ruled out Monday for rest") and the NBA's official injury report PDF. `.github/workflows/alerts.yml`
  checks them every 10 min 11am-11pm ET, pushes a fresh out at once (last published prices, even when no prop
  clears the bar) and starts a full build. The build writes `data/<league>-news.json`; screen.py treats those
  players as OUT and prints a `news:` line. Neither job repeats an alert (it checks the ntfy topic's last 12h). Dry run: `ALERTS_DATA=<dir with nba*.json> ALERTS_NOW=<iso> python3 tools/alerts.py`.

## After the games ("how did we do")

`python3 tools/grade.py --learn` grades `tools/picks.json` from the site's box scores, prints the record
(overall, per night, singles vs combos, by stat and price band) and refreshes `tools/adjust.json`:
- `trust`: how much the model's disagreement with the market has paid off (starts 0.5, shrunk toward it).
- `calib`: overall pull toward 50% fitted on every graded leg (slope through 50%, 30 legs' weight on 1 = none).
  model.prob() returns the calibrated chance (info['raw'] is the uncalibrated one). 12/22: 0.755, so raw 75% -> 69%.
- `<league>:<stat>`: per-stat correction on the calibrated scale, only after 30+ graded legs, max +/-5 points.
- **Closing line:** every build snapshots each logged pick's prices until its game starts (`data/closing.json`,
  alerts.py); grade.py stores `close` on each bet and prints how our price compared with the close. Beating the
  close over 40-60 bets is the earliest real sign of an edge; the win-loss record takes hundreds.
Commit the updated picks.json and adjust.json.

## What the data has shown so far

- 12/22: the trust fit's raw slope is 0 (bets where the model disagreed with the price more did no better), so
  trust 0.25 is just the prior. Until closing-line data says otherwise, treat the market price as the anchor.
- After 34 bets (12/21): 19-15, +$1.61. Legs hit 63% vs model 75%; trust 0.25. Combos 3-2 (+$25), singles
  -$24. 12/21 went 2-2, +$2.89: Edgecombe 5 ast (4+ hit, 6+ missed by 1); Black 4 ast in 28 min. The Wemby
  news was priced within ~5 min (Harper 20+ pts 53 -> 59c), so late news only pays if acted on at once.
- The approach after 30 bets (17-13, -$1): public stats (L10, matchups, DvP) are priced in, so bet on
  things the price may not have caught yet: late injury news (teammate boost), minutes jumps, the cheaper
  venue. Fewer bets: 3-4 on nights with a real reason, none on nights without.

- Last-10 hit rates overstate: "10 of 10" hits ~83% when the line is near the player's average (the
  backtest, `tools/backtest.py`). The model blends the last 20 games and shrinks toward 50%.
- Rising minutes (last 3 vs last 10) add ~+4.6 points; falling minutes about -2. Matchup rank barely
  matters once the model is used (+/-1 point). Home is ~+1.
- First 13 bets (12/17-12/18): 8-5, +$6. Model averaged 68% on them, the market 59%, actual 62%: the
  market knows things the box scores don't (minutes, rotations), hence `trust`.
- Losses so far: foul trouble (Diabate, 16 min on 12/18), a line landing 1 short (McCaffrey 39 rush yds).
  Foul trouble is mostly bad luck, not a sign the pick was wrong. Game logs now keep fouls (`pf`); the
  screen tags foul-prone players (3.5+ fouls a game over the last 10) and grade.py lists 5+ foul misses.
  Once there's a season of `pf` data, backtest whether foul-prone bigs miss more than the model says.
- 12/19: Swift 12+ carries missed (9): CHI trailed and threw 36 times, and Monangai split carries 9-9.
  RB volume props are game-script bets; avoid them on underdogs and in two-back committees.
- 12/20: Woody Marks 40+ rush yds got 4 carries (7 yds) in a 16-10 loss. NFL RB rushing props are 1-4
  (only a QB's rush attempts hit): skip RB rushing yards/carries unless the case is overwhelming.
- After 27 bets: 16-11, -$9.78. Hit rate 59% vs average price 58%: no edge over the market yet, and the
  model runs ~9 points hot (legs 66% vs 75%); trust is 0.28.
- After 21 bets: 13-8, about break-even (-$2). Legs hit 67% vs model 75%, so the model still runs hot;
  `trust` is down to 0.31. Singles beat their prices (67% vs 62%); combos are 1-2.

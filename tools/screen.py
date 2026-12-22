"""Rank tonight's player props by model edge.

    python3 tools/screen.py nba 2026-12-19          # props for that US Eastern date
    python3 tools/screen.py nfl 2026-12-20 --top 40

Reads the data the site build publishes (run the Pages workflow first for fresh prices).
Edge = trust x (model chance - the cheaper venue's cost, fee included). `trust` starts at 0.5
and grade.py --learn moves it toward what the results show.
"""
import argparse, collections
from model import load, name_key, played, prob, adjustments, LABEL, et_date, stars_out, new_absence, STAR_BOOST

ap = argparse.ArgumentParser()
ap.add_argument('league')
ap.add_argument('date')
ap.add_argument('--top', type=int, default=25)
ap.add_argument('--local')
ap.add_argument('--boosted', action='store_true', help='only props boosted by a star teammate being out')
a = ap.parse_args()

data = load(a.league, a.local)
odds = load(f'{a.league}-odds', a.local)
try:
    inj = {name_key(x['name']): x for x in load(f'{a.league}-injuries', a.local).get('list', [])}
except Exception:
    inj = {}
# Outs from ESPN news / the NBA's official report that the injury list hasn't caught up with (alerts.py writes it).
try:
    for o in load(f'{a.league}-news', a.local).get('outs', []):
        if (inj.get(name_key(o['name'])) or {}).get('level') != 'out':
            inj[name_key(o['name'])] = dict(name=o['name'], status=f"Out ({o['source']})", level='out')
            print(f"news: {o['name']} OUT - {o['text']} ({o['source']})")
except Exception:
    pass
adj = adjustments()
# How far to trust the model over the market price (grade.py --learn fits it; 0.5 until there is data).
trust = adj.get('trust', 0.5)
players = {name_key(p['name']): p for p in data['players']}
sched = data.get('schedule') or {}
out_by_team = stars_out(data['players'], inj, a.league) if a.league in ('nba', 'wnba') else {}
for team, ss in sorted(out_by_team.items()):
    print(f"star {'OUT' if any(l == 'out' for _, l in ss) else 'DTD'}: {team} " + ', '.join(f"{p['name']} ({l})" for p, l in ss))
print(f"trust {trust}  data {data.get('generatedAt')}  odds {odds.get('generatedAt')}  venues {odds.get('venues')}")

best = {}
both = collections.defaultdict(dict)
for q in odds['quotes']:
    # Skip other dates and settled or one-sided books.
    if q.get('date') != a.date or q['m'] not in LABEL or not 0.15 <= q['price'] <= 0.93:
        continue
    k = (name_key(q['name']), q['m'], q['line'])
    both[k][q['v']] = q['price']
    if k not in best or q['cost'] < best[k]['cost']:
        best[k] = q

rows = []
for (nk, m, line), q in best.items():
    p = players.get(nk)
    if not p:
        continue
    games = played(p, a.league)
    if games and et_date(games[-1]['t']) >= a.date:
        continue  # already played (or playing) on this date
    # Boost when a star teammate is out today and that absence is new (DTD: flag only, re-check at tip).
    boost, star_tag = 0.0, ''
    for star, lvl in out_by_team.get(p['team'], []):
        if star['id'] == p['id'] or not new_absence(star, games, a.league):
            continue
        if lvl == 'out':
            boost = max(boost, STAR_BOOST.get(m, 0.0))
            star_tag = f" ★{star['name'].split()[-1]} out"
        elif not star_tag:
            star_tag = f" ☆{star['name'].split()[-1]} DTD"
    if a.boosted and not boost:
        continue
    pr, info = prob(games, m, line, a.league, adj, boost)
    if pr is None:
        continue
    i = inj.get(nk)
    if i and i.get('level') == 'out':
        continue
    s = sched.get(p['team']) or {}
    game = f"{p['team']} {s.get('h', '')} {s.get('opp', '?')}"
    tag = f" [{i['status']}]" if i else ''
    tr = info['trend']
    pfs = [g.get('pf') for g in games[-10:] if g.get('pf') is not None]
    foul = ' fouls' if len(pfs) >= 5 and sum(pfs) / len(pfs) >= 3.5 else ''  # foul-prone: minutes can vanish
    trs = foul + ('' if tr is None else (' min↑' if tr > 1.05 else ' min↓' if tr < 0.85 else ''))
    venues = ' '.join(f"{v} {round(x * 100)}" for v, x in sorted(both[(nk, m, line)].items()))
    rows.append(dict(edge=trust * (pr - q['cost']), p=pr, q=q, p_name=p['name'], m=m, line=line, game=game,
                     txt=f"{p['name']} {line}+ {LABEL[m]}{tag}{star_tag}{trs} | {game} | {venues} | model {pr * 100:.0f}% (raw {info['raw'] * 100:.0f}) | L10 {info['hits10']}/10 {info['l10']}"))

def show(title, rs):
    print(f'\n== {title} ==')
    for r in rs[:a.top]:
        print(f"edge {r['edge'] * 100:+5.1f}  {r['txt']}")

rows.sort(key=lambda r: -r['edge'])
show('Best value (edge, any price)', [r for r in rows if r['p'] >= 0.5])
# The model is calibrated now (adjust.json `calib`), so 70% here is about what 77% raw used to be.
show('Combo legs (model 70%+, edge > 0)', [r for r in rows if r['p'] >= 0.70 and r['edge'] > 0])

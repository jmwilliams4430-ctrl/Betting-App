"""Grade logged picks against the box scores the site build saved, then report what's working.

    python3 tools/grade.py            # grade anything new, print the record and breakdowns
    python3 tools/grade.py --learn    # also refresh tools/adjust.json from the results

picks.json holds every bet I recommend: singles and combos (with legs). Results are written back
into it, so it is the running record.
"""
import argparse, collections, json, os
from model import load, name_key, played, STATS, LABEL, et_date, HERE

ap = argparse.ArgumentParser()
ap.add_argument('--learn', action='store_true')
ap.add_argument('--local')
a = ap.parse_args()
path = os.path.join(HERE, 'picks.json')
book = json.load(open(path))
cache = {}

def actual(league, player, m, slate):
    # Returns (value, game) or 'dnp' or None.
    if league not in cache:
        cache[league] = {name_key(p['name']): p for p in load(league, a.local)['players']}
    p = cache[league].get(name_key(player))
    if not p:
        return None
    for g in p['games']:
        if et_date(g['t']) == slate:
            if league in ('nba', 'wnba') and not g.get('min'):
                return 'dnp', g
            return STATS[m](g), g
    return None

def grade_leg(leg, slate):
    if leg.get('result') in ('hit', 'miss', 'void'):
        return leg['result']
    got = actual(leg['league'], leg['player'], leg['m'], slate)
    if got is None:
        return None
    v, g = got
    if g.get('min') is not None:
        leg['min'] = g['min']
    if g.get('pf') is not None:
        leg['pf'] = g['pf']
    if v == 'dnp':
        leg['actual'], leg['result'] = None, 'void'
    else:
        leg['actual'], leg['result'] = v, 'hit' if v >= leg['line'] else 'miss'
    return leg['result']

for b in book['bets']:
    legs = b['legs'] if b['type'] == 'combo' else [b]
    rs = [grade_leg(l, b['slate']) for l in legs]
    if b['type'] == 'combo':
        live = [r for r in rs if r != 'void']
        b['result'] = 'miss' if 'miss' in live else ('hit' if live and None not in live else None)
    if b.get('result') == 'hit':
        b['net'] = round(b['stake'] / b['price'] - b['stake'], 2)
    elif b.get('result') == 'miss':
        b['net'] = -b['stake']
    elif b.get('result') == 'void':
        b['net'] = 0
json.dump(book, open(path, 'w'), indent=1)

done = [b for b in book['bets'] if b.get('result') in ('hit', 'miss')]
def summary(title, bs):
    if not bs:
        return
    w = sum(b['result'] == 'hit' for b in bs)
    st = sum(b['stake'] for b in bs); net = sum(b['net'] for b in bs)
    exp = sum(b.get('p_model') or b['price'] for b in bs) / len(bs)
    pr = sum(b['price'] for b in bs) / len(bs)
    print(f"{title:28s} {w}-{len(bs) - w}  hit {w / len(bs) * 100:3.0f}%  (price avg {pr * 100:.0f}%, model {exp * 100:.0f}%)  staked ${st:.0f}  net ${net:+.2f}  ROI {net / st * 100:+.0f}%")

print(f'Graded {len(done)} bets ({sum(1 for b in book["bets"] if b.get("result") is None)} waiting)\n')
summary('ALL', done)
for s in sorted({b['slate'] for b in done}):
    summary(f'  {s}', [b for b in done if b['slate'] == s])
summary('Singles', [b for b in done if b['type'] == 'single'])
summary('Combos', [b for b in done if b['type'] == 'combo'])
by = collections.defaultdict(list)
for b in done:
    if b['type'] == 'single':
        by[f"{b['league']}:{b['m']}"].append(b)
        band = '<55%' if b['price'] < .55 else '55-65%' if b['price'] < .65 else '65-75%' if b['price'] < .75 else '75%+'
        by[f'price {band}'].append(b)
print()
for k in sorted(by):
    summary(k, by[k])

# Leg-level calibration: every single and every combo leg, model chance vs what happened.
legs = [l for b in book['bets'] for l in (b['legs'] if b['type'] == 'combo' else [b]) if l.get('result') in ('hit', 'miss') and l.get('p_model')]
if legs:
    hit = sum(l['result'] == 'hit' for l in legs) / len(legs); pm = sum(l['p_model'] for l in legs) / len(legs)
    print(f'\nLegs {len(legs)}: hit {hit * 100:.0f}% vs model {pm * 100:.0f}%')
    close = [l for l in legs if l['result'] == 'miss' and isinstance(l.get('actual'), (int, float)) and l['line'] - l['actual'] <= max(1, l['line'] * 0.05)]
    if close:
        print('Near misses:', ', '.join(f"{l['player']} {l['line']}+ {LABEL[l['m']]} ({l['actual']})" for l in close))

fouled = [l for l in legs if l['result'] == 'miss' and (l.get('pf') or 0) >= 5]
if fouled:
    print('Foul trouble (5+ fouls):', ', '.join(f"{l['player']} ({l['pf']} PF, {l.get('min')} min)" for l in fouled))

if a.learn:
    # Only adjust a stat once it has 30+ graded legs, and by at most 5 points, half the gap.
    groups = collections.defaultdict(list)
    for l in legs:
        groups[f"{l['league']}:{l['m']}"].append(l)
    adj = {}
    for k, ls in groups.items():
        if len(ls) >= 30:
            gap = sum((l['result'] == 'hit') - l['p_model'] for l in ls) / len(ls)
            adj[k] = round(max(-0.05, min(0.05, gap / 2)), 3)
    # Trust: do bets where the model beat the price by more actually do better than the price?
    # Least-squares slope of (result - price) on (model - price), shrunk toward 0.5 with 30 bets' weight.
    singles = [b for b in done if b['type'] == 'single' and b.get('p_model')]
    xs = [(b['p_model'] - b['price'], (b['result'] == 'hit') - b['price']) for b in singles]
    sxx = sum(x * x for x, _ in xs)
    est = max(0.0, min(1.0, sum(x * y for x, y in xs) / sxx)) if sxx else 0.5
    n = len(xs)
    adj['trust'] = round((n * est + 30 * 0.5) / (n + 30), 3)
    adj['trust_bets'] = n
    json.dump(adj, open(os.path.join(HERE, 'adjust.json'), 'w'), indent=1)
    print('\nadjust.json:', adj)

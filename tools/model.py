"""Shared helpers for the pick tools: site data, name matching, and the hit-probability model.

The model was fit on this season's game logs (see backtest.py). Last-10 hit rates run hot:
"10 of 10" hits about 83% when the line is close to the player's average, not 92%. So the estimate
blends two views of the last 20 games (share of games over the line, and a normal curve through
their average and spread), pulls the result toward 50%, then nudges it for a minutes trend.
"""
import json, math, os, re, unicodedata, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

SITE = 'https://jmwilliams4430-ctrl.github.io/Betting-App/data/'
ET = ZoneInfo('America/New_York')
HERE = os.path.dirname(os.path.abspath(__file__))

STATS = {
    'pts': lambda g: g.get('pts'), 'reb': lambda g: g.get('reb'), 'ast': lambda g: g.get('ast'),
    'tpm': lambda g: g.get('tpm'), 'stl': lambda g: g.get('stl'), 'blk': lambda g: g.get('blk'),
    'pra': lambda g: _sum(g, 'pts', 'reb', 'ast'), 'pr': lambda g: _sum(g, 'pts', 'reb'),
    'pa': lambda g: _sum(g, 'pts', 'ast'), 'ra': lambda g: _sum(g, 'reb', 'ast'),
    'passYds': lambda g: g.get('passYds'), 'passTd': lambda g: g.get('passTd'), 'cmp': lambda g: g.get('cmp'),
    'int': lambda g: g.get('int'), 'rushYds': lambda g: g.get('rushYds'), 'rushAtt': lambda g: g.get('rushAtt'),
    'rec': lambda g: g.get('rec'), 'recYds': lambda g: g.get('recYds'),
    'rushRecYds': lambda g: (g.get('rushYds') or 0) + (g.get('recYds') or 0),
    'anyTd': lambda g: (g.get('rushTd') or 0) + (g.get('recTd') or 0),
}
LABEL = {'pts': 'pts', 'reb': 'reb', 'ast': 'ast', 'tpm': 'threes', 'stl': 'steals', 'blk': 'blocks', 'pra': 'PRA',
         'pr': 'pts+reb', 'pa': 'pts+ast', 'ra': 'reb+ast', 'passYds': 'pass yds', 'passTd': 'pass TD', 'cmp': 'completions',
         'int': 'INT thrown', 'rushYds': 'rush yds', 'rushAtt': 'rush att', 'rec': 'receptions', 'recYds': 'rec yds',
         'rushRecYds': 'rush+rec yds', 'anyTd': 'anytime TD'}
# Small yes/no counts: a normal curve fits them badly, so only the share of games is used.
COUNTY = {'anyTd', 'int', 'stl', 'blk', 'passTd'}


def _sum(g, *ks):
    vals = [g.get(k) for k in ks]
    return None if any(v is None for v in vals) else sum(vals)


def name_key(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\b(jr|sr|ii|iii|iv)\b\.?', '', s)
    return re.sub(r'[^a-z]', '', s)


def load(name, local=None):
    if local:
        with open(os.path.join(local, f'{name}.json')) as f:
            return json.load(f)
    req = urllib.request.Request(SITE + f'{name}.json', headers={'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def et_date(t):
    return datetime.fromisoformat(t.replace('Z', '+00:00')).astimezone(ET).strftime('%Y-%m-%d')


def played(player, league, before=None):
    """The player's games in order, oldest first, regular season and (NBA) only games he got minutes."""
    gs = [g for g in player['games'] if not g.get('p')]
    if league in ('nba', 'wnba'):
        gs = [g for g in gs if (g.get('min') or 0) > 0]
    if before:
        gs = [g for g in gs if g['t'] < before]
    return sorted(gs, key=lambda g: g['t'])


def ncdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def adjustments():
    try:
        with open(os.path.join(HERE, 'adjust.json')) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def prob(games, m, line, league, adj=None):
    """Chance the next game reaches `line`, from up to the last 20 games. Returns (p, info)."""
    vals = [STATS[m](g) for g in games[-20:]]
    vals = [v for v in vals if v is not None]
    if len(vals) < 8:
        return None, None
    share = (sum(v >= line for v in vals) + 1) / (len(vals) + 2)
    if m in COUNTY:
        raw = share
    else:
        mu = sum(vals) / len(vals)
        sd = max((sum((v - mu) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5, 1.0)
        raw = 0.5 * share + 0.5 * ncdf((mu - (line - 0.5)) / sd)
    p = 0.5 + 0.85 * (raw - 0.5)
    trend = None
    if league in ('nba', 'wnba') and len(games) >= 10:
        m3 = sum(g.get('min') or 0 for g in games[-3:]) / 3
        m10 = sum(g.get('min') or 0 for g in games[-10:]) / 10
        trend = m3 / m10 if m10 else None
        if trend is not None:
            p += 0.04 if trend > 1.05 else -0.02 if trend < 0.85 else 0
    # What graded picks have taught us so far (written by grade.py once a group has enough results).
    a = (adj or {}).get(f'{league}:{m}')
    if isinstance(a, (int, float)):
        p += a
    p = min(max(p, 0.02), 0.97)
    l10 = [STATS[m](g) for g in games[-10:]]
    return p, {'l10': l10, 'hits10': sum((v or 0) >= line for v in l10), 'trend': trend}

"""Live alerts, run by the site build after the data refresh.

    python3 tools/alerts.py            # reads ./data, writes data/alerts.json, notifies if NTFY_TOPIC is set
    python3 tools/alerts.py --quick    # news check between builds (alerts.yml): published data + fresh news

1. Star out: when an 18+ ppg NBA/WNBA player is listed OUT for a game that hasn't started, find his
   teammates' props that the boosted model likes (see model.STAR_BOOST) and alert once per star per day.
2. New picks: when tools/picks.json gains bets for today, say so.

Notifications go to ntfy (https://ntfy.sh/<NTFY_TOPIC>); the phone app subscribes to the same topic.
Outs come from ESPN's injury list plus faster sources (tools/injury_news.py: ESPN news headlines and the
NBA's official injury report). State (what was already sent) lives in the published data/alerts.json and in
the topic's own recent messages, so the quick check and the full build don't send the same alert twice.
"""
import json, os, sys, tempfile, urllib.request
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model import (name_key, played, prob, adjustments, et_date, stars_out, new_absence,
                   STAR_BOOST, SITE, LABEL, ET, close_key)
import injury_news

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('ALERTS_DATA') or os.path.join(ROOT, 'data')
SITE_ROOT = SITE.rsplit('data/', 1)[0]
MIN_EDGE, MIN_P, MAX_PRICE = 0.03, 0.55, 0.88


def published(name, default=None):
    """The copy of data/<name>.json the live site has now (this build hasn't deployed yet)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(SITE + f'{name}.json', headers={'Cache-Control': 'no-cache'}), timeout=30) as r:
            return json.load(r)
    except Exception:
        return default


def was_out(league):
    """Names listed OUT in the previous build, or None if it can't be read (then every out counts as news)."""
    prev = published(f'{league}-injuries')
    if not prev or not prev.get('ok'):
        return None
    return {name_key(x['name']) for x in prev.get('list', []) if x.get('level') == 'out'}


def local(name):
    try:
        with open(os.path.join(DATA, f'{name}.json')) as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def star_alerts(league, today, now, sent, trust, adj, before, fast):
    data, odds, injf = local(league), local(f'{league}-odds'), local(f'{league}-injuries')
    if not data or not odds or not injf or not injf.get('ok'):
        return []
    inj = {name_key(x['name']): x for x in injf.get('list', [])}
    for k, v in fast.items():  # news the injury list hasn't caught up with
        if (inj.get(k) or {}).get('level') != 'out':
            inj[k] = dict(name=v['name'], status='Out', level='out', source=v['source'], text=v['text'])
    sched = data.get('schedule') or {}
    quotes = {}
    for q in odds.get('quotes', []):
        if q.get('date') != today or q['m'] not in STAR_BOOST or not 0.15 <= q['price'] <= MAX_PRICE:
            continue
        k = (name_key(q['name']), q['m'], q['line'])
        if k not in quotes or q['cost'] < quotes[k]['cost']:
            quotes[k] = q
    by_player = {}
    for (nk, m, line), q in quotes.items():
        by_player.setdefault(nk, []).append(q)
    out = []
    for team, stars in stars_out(data['players'], inj, league).items():
        g = sched.get(team) or {}
        if not g.get('t') or et_date(g['t']) != today:
            continue
        start = datetime.fromisoformat(g['t'].replace('Z', '+00:00'))
        if start - now < timedelta(minutes=10):
            continue  # started or about to
        for star, lvl in stars:
            if lvl != 'out' or (today, star['name']) in sent:
                continue
            props = []
            for p in data['players']:
                if p['team'] != team or p['id'] == star['id']:
                    continue
                games = played(p, league)
                if not games or et_date(games[-1]['t']) >= today or not new_absence(star, games, league):
                    continue
                i = inj.get(name_key(p['name']))
                if i and i.get('level') in ('out', 'dtd'):
                    continue
                for q in by_player.get(name_key(p['name']), []):
                    pr, _ = prob(games, q['m'], q['line'], league, adj, STAR_BOOST[q['m']])
                    if pr is None:
                        continue
                    edge = trust * (pr - q['cost'])
                    if pr >= MIN_P and edge >= MIN_EDGE:
                        props.append(dict(player=p['name'], m=q['m'], line=q['line'], league=league,
                                          venue={'K': 'Kalshi', 'P': 'Polymarket'}.get(q['v'], q['v']),
                                          price=q['price'], p=round(pr, 3), edge=round(edge, 3)))
            # News = he wasn't OUT an hour ago. Outs known since yesterday are shown on the site, not pushed.
            news = before is None or name_key(star['name']) not in before
            if props or news:  # breaking news is worth a ping even when no prop clears the bar
                props.sort(key=lambda x: -x['edge'])
                # One prop per teammate, best three.
                seen, best = set(), []
                for x in props:
                    if x['player'] not in seen:
                        seen.add(x['player']); best.append(x)
                src = inj.get(name_key(star['name'])) or {}
                out.append(dict(date=today, at=now.strftime('%Y-%m-%dT%H:%M:%SZ'), league=league, team=team,
                                star=star['name'], tip=g['t'], news=news, props=best[:3],
                                source=src.get('source', 'ESPN injuries'), text=src.get('text'),
                                prices_at=odds.get('generatedAt')))
    return out


def notify(topic, title, body, tags='basketball'):
    req = urllib.request.Request(f'https://ntfy.sh/{topic}', data=body.encode(), method='POST', headers={
        'Title': title, 'Tags': tags, 'Priority': 'high', 'Click': SITE_ROOT})
    try:
        urllib.request.urlopen(req, timeout=20).read()
        return True
    except Exception as e:
        print('ntfy failed:', e)
        return False


def snapshot_closing(book, now, today):
    """Each logged pick's prices, refreshed every build until its game starts: the last one is the close.
    Kept in data/closing.json (merged with the published copy, 7 days); grade.py compares it to our price."""
    prev = published('closing', {}) or {}
    keep = et_date((now - timedelta(days=7)).isoformat())
    prices = {k: v for k, v in (prev.get('prices') or {}).items() if k.split('|')[0] >= keep}
    cache, n = {}, 0
    for b in book.get('bets', []):
        if b.get('slate', '') < today:
            continue
        for l in (b['legs'] if b['type'] == 'combo' else [b]):
            league = l.get('league') or b.get('league')
            if league not in cache:
                d, o = local(league), local(f'{league}-odds')
                cache[league] = (d and {name_key(p['name']): p for p in d['players']}, (d or {}).get('schedule') or {}, o)
            players, sched, odds = cache[league]
            if not players or not odds:
                continue
            nk = name_key(l['player'])
            tip = (sched.get((players.get(nk) or {}).get('team')) or {}).get('t')
            if tip and now >= datetime.fromisoformat(tip.replace('Z', '+00:00')):
                continue  # started: keep the last pre-game prices
            qs = {q['v']: q['price'] for q in odds.get('quotes', []) if q.get('date') == b['slate']
                  and q['m'] == l['m'] and q['line'] == l['line'] and name_key(q['name']) == nk}
            if qs:
                prices[close_key(b['slate'], l['player'], l['m'], l['line'])] = dict(qs, at=now.strftime('%Y-%m-%dT%H:%M:%SZ'))
                n += 1
    with open(os.path.join(DATA, 'closing.json'), 'w') as f:
        json.dump({'generatedAt': now.isoformat(), 'prices': prices}, f)
    print(f'closing: {n} pick prices updated, {len(prices)} kept')


def pushed_titles(topic):
    """Titles sent to the topic in the last 12 hours (ntfy keeps them), so neither job repeats the other."""
    try:
        with urllib.request.urlopen(f'https://ntfy.sh/{topic}/json?poll=1&since=12h', timeout=20) as r:
            return [json.loads(l).get('title', '') for l in r.read().decode().splitlines() if l.strip()]
    except Exception as e:
        print('ntfy poll failed:', e)
        return []


def fetch_published(names):
    """Quick mode: the live site's data files, into a temp dir."""
    d = tempfile.mkdtemp()
    for n in names:
        j = published(n)
        if j is not None:
            with open(os.path.join(d, f'{n}.json'), 'w') as f:
                json.dump(j, f)
    return d


def main():
    global DATA
    quick = '--quick' in sys.argv
    if quick:
        DATA = fetch_published([x for l in ('nba', 'wnba') for x in (l, f'{l}-odds', f'{l}-injuries')])
    now = datetime.fromisoformat(os.environ['ALERTS_NOW']) if os.environ.get('ALERTS_NOW') else datetime.now(timezone.utc)
    today = et_date(now.isoformat())
    prev = published('alerts', {'alerts': [], 'picks': {}})
    keep_from = et_date((now - timedelta(days=3)).isoformat())
    alerts = [a for a in prev.get('alerts', []) if a.get('date', '') >= keep_from]
    picks_sent = {d: n for d, n in (prev.get('picks') or {}).items() if d >= keep_from}
    sent = {(a['date'], a['star']) for a in alerts}
    adj = adjustments()
    trust = adj.get('trust', 0.5)
    topic = os.environ.get('NTFY_TOPIC', '').strip()
    if os.environ.get('ALERTS_TEST') == 'true':
        print('test notification:', 'sent' if topic and notify(topic, 'Prop Streaks test',
              'Alerts are working. You will get one when a star is ruled out or picks go up.', tags='white_check_mark')
              else 'not sent (no NTFY_TOPIC)')

    titles = pushed_titles(topic) if topic else []
    new, fired = [], 0
    for league in ('nba', 'wnba'):
        data = local(league)
        log = []
        fast = injury_news.outs(league, data['players'], now, log) if data else {}
        print(f'{league} fast sources: ' + '; '.join(log) + (' | ' + ', '.join(f"{v['name']} ({v['source']})" for v in fast.values()) if fast else ''))
        if not quick and data:
            with open(os.path.join(DATA, f'{league}-news.json'), 'w') as f:
                json.dump({'generatedAt': now.isoformat(), 'outs': list(fast.values())}, f)
        before = was_out(league)
        for a in star_alerts(league, today, now, sent, trust, adj, before, fast):
            if quick and not a['news']:
                continue
            new.append(a)
    for a in new:
        lines = [f"{x['player']} {x['line']}+ {LABEL[x['m']]}: {x['venue']} {round(x['price'] * 100)}¢ (model {round(x['p'] * 100)}%)" for x in a['props']]
        tip = datetime.fromisoformat(a['tip'].replace('Z', '+00:00')).astimezone(ET).strftime('%-I:%M %p ET')
        title = f"{a['star']} OUT — {a['team']} props to check"
        dup = any(t.startswith(f"{a['star']} OUT") for t in titles)
        print(f"ALERT{' (news)' if a['news'] else ''}{' (already sent)' if dup else ''} {a['star']} out ({a['team']}, tip {tip}, {a['source']}): " + '; '.join(lines))
        if topic and a['news'] and not dup:
            when = datetime.fromisoformat(a['prices_at'].replace('Z', '+00:00')).astimezone(ET).strftime('%-I:%M') if a.get('prices_at') else '?'
            head = f"{a['text']} ({a['source']})" if a.get('text') else a['source']
            body = f"Prices as of {when}:\n" + '\n'.join(lines) if lines else "No teammate prop clears the model's bar yet: check the lines."
            if notify(topic, title, f"{head}\nTip {tip}. {body}"):
                fired += 1
    if quick:
        # Refresh prices with a full build when there's news; it records the alert on the site.
        if fired and os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
                f.write('fired=true\n')
        print(f'quick: {len(new)} news alerts, {fired} sent')
        return
    alerts += new

    try:
        book = json.load(open(os.path.join(ROOT, 'tools', 'picks.json')))
    except Exception:
        book = {'bets': []}
    todays = [b for b in book.get('bets', []) if b.get('slate') == today]
    try:
        snapshot_closing(book, now, today)
    except Exception as e:
        print('closing snapshot failed:', e)
    if len(todays) > picks_sent.get(today, 0):
        stake = sum(b['stake'] for b in todays)
        msg = f"{len(todays)} bets, ${stake:.0f} total. Open My picks for the list."
        print('PICKS', msg)
        if topic and notify(topic, "Today's picks are up", msg, tags='moneybag'):
            picks_sent[today] = len(todays)
        elif not topic:
            picks_sent[today] = len(todays)

    with open(os.path.join(DATA, 'alerts.json'), 'w') as f:
        json.dump({'generatedAt': now.isoformat(), 'alerts': alerts, 'picks': picks_sent}, f)
    print(f'alerts: {len(new)} new, {len(alerts)} kept; notify {"on" if topic else "off"}')


if __name__ == '__main__':
    main()

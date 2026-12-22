"""Faster injury news than ESPN's injury list, which can lag the news by an hour or more
(12/21: "Wembanyama ruled out for rest" was out at 12:54 ET, still not on the list at 1:05).

Two sources, both read only from GitHub Actions (the dev container can't reach them):
- ESPN's news feed: headlines like "Victor Wembanyama ruled out Monday for rest", tagged with the athlete id.
- The NBA's official injury report (PDF, updated through the day): "Wembanyama, Victor  Out  Rest".

outs(league, players, now) -> {name_key: {name, source, text, at}} for players these sources call OUT.
"""
import io, json, re, urllib.request
from datetime import datetime, timedelta

from model import name_key, ET

UA = {'User-Agent': 'Mozilla/5.0 (prop-streaks build)'}
OUT_RE = re.compile(
    r"\b(ruled out|won'?t play|will not play|not playing|will miss|to miss|miss(es)? (monday|tuesday|wednesday|thursday|"
    r"friday|saturday|sunday|tonight|today)|sit(ting)? out|resting|for rest|sidelined|inactive|scratched|"
    r"out (for|against|vs\.?|at|tonight|today|monday|tuesday|wednesday|thursday|friday|saturday|sunday|indefinitely))\b", re.I)
# A headline with any of these is about something else (a return, a game-time call), so skip it.
NOT_RE = re.compile(r"\b(questionable|probable|doubtful|game-time|upgraded|cleared|returns?|returning|back in|"
                    r"will play|expected to play|available|active)\b", re.I)


def _get(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


DAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')


def is_today(text, pub, now):
    """About today's game: a named weekday must be today's; otherwise it was posted today (ET)."""
    if now - pub > timedelta(hours=16) or pub - now > timedelta(hours=1):
        return False
    today = now.astimezone(ET)
    named = [d for d in DAYS if re.search(rf'\b{d}\b', text, re.I)]
    if named:
        return DAYS[today.weekday()] in named
    return pub.astimezone(ET).date() == today.date()


def espn_news(league, players, now, log):
    sport = {'nba': 'nba', 'wnba': 'wnba'}[league]
    try:
        feed = json.loads(_get(f'https://site.api.espn.com/apis/site/v2/sports/basketball/{sport}/news?limit=100'))
    except Exception as e:
        log.append(f'espn news: {e}')
        return {}
    by_id = {str(p['id']): p for p in players}
    by_name = {name_key(p['name']): p for p in players}
    found, n = {}, 0
    for a in feed.get('articles', []):
        n += 1
        head = a.get('headline') or ''
        try:
            pub = datetime.fromisoformat(a['published'].replace('Z', '+00:00'))
        except Exception:
            continue
        text = f"{head}. {a.get('description') or ''}"
        if not is_today(text, pub, now) or not OUT_RE.search(text) or NOT_RE.search(head):
            continue
        who = [by_id[str(c.get('athleteId'))] for c in a.get('categories', [])
               if c.get('type') == 'athlete' and str(c.get('athleteId')) in by_id]
        if not who:  # untagged: the headline starts with the player's name
            who = [p for k, p in by_name.items() if head.lower().startswith(p['name'].lower())]
        for p in who[:1]:  # the first athlete is the subject
            found[name_key(p['name'])] = dict(name=p['name'], source='ESPN news', text=head, at=a['published'])
    log.append(f'espn news: {n} articles, {len(found)} outs')
    return found


def _report_urls(now):
    """Newest first: the official report is posted every 15 minutes (older seasons: hourly)."""
    t = now.astimezone(ET).replace(second=0, microsecond=0)
    t -= timedelta(minutes=t.minute % 15)
    for i in range(0, 4 * 8):  # back 8 hours
        s = t - timedelta(minutes=15 * i)
        d, h, m, ap = s.strftime('%Y-%m-%d'), s.strftime('%I'), s.strftime('%M'), s.strftime('%p')
        yield s, f'https://ak-static.cms.nba.com/referee/injury/Injury-Report_{d}_{h}_{m}{ap}.pdf'
        if m == '00':
            yield s, f'https://ak-static.cms.nba.com/referee/injury/Injury-Report_{d}_{h}{ap}.pdf'


def nba_report(players, now, log):
    try:
        from pypdf import PdfReader
    except ImportError:
        log.append('nba report: pypdf not installed')
        return {}
    pdf = when = url = None
    for s, u in _report_urls(now):
        try:
            pdf, when, url = _get(u, timeout=10), s, u
            break
        except Exception:
            continue
    if not pdf:
        log.append('nba report: none found in the last 8 hours')
        return {}
    try:
        text = ' '.join(pg.extract_text() or '' for pg in PdfReader(io.BytesIO(pdf)).pages)
    except Exception as e:
        log.append(f'nba report: {url.rsplit("/", 1)[-1]} unreadable ({e})')
        return {}
    found = parse_report(text, players, when)
    log.append(f'nba report: {url.rsplit("/", 1)[-1]}, {len(found)} outs')
    return found


def parse_report(text, players, when):
    text = re.sub(r'\s+', ' ', text)
    found = {}
    for p in players:
        parts = p['name'].split()
        if len(parts) < 2:
            continue
        # "Jaren Jackson Jr." is listed as "Jackson Jr., Jaren".
        listed = f"{' '.join(parts[1:])}, {parts[0]}"
        m = re.search(re.escape(listed) + r'\s+(Out|Doubtful|Questionable|Probable|Available)\b', text)
        if m and m.group(1) == 'Out':
            found[name_key(p['name'])] = dict(name=p['name'], source='NBA injury report',
                                              text=f"{listed} Out ({when.strftime('%-I:%M %p')} report)",
                                              at=when.isoformat())
    return found


def outs(league, players, now, log=None):
    log = [] if log is None else log
    found = espn_news(league, players, now, log)
    if league == 'nba':
        for k, v in nba_report(players, now, log).items():
            found.setdefault(k, v)
    return found

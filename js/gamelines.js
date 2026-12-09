// Game lines: Kalshi winner / spread / total markets next to a simple scoring model built from
// each team's recent final scores (team data `results`). Browser + Node.
//
// Kalshi market shapes (public trade API):
//   KXNBAGAME-26DEC14NOPLAL-LAL     yes_sub_title "Los Angeles L"                      -> moneyline
//   KXNBASPREAD-26DEC10TORMIL-TOR9  "Toronto wins by over 8.5 points", floor_strike 8.5  -> spread
//   KXNBATOTAL-26DEC10TORMIL-253    "Over 252.5 points", floor_strike 252.5              -> total
// The event code is the away team's code followed by the home team's (TOR @ MIL -> TORMIL).
import { defaultFetchJson } from './espn.js';
import { kalshiFee } from './odds.js';

const KALSHI = 'https://api.elections.kalshi.com/trade-api/v2';
const MONTHS = { JAN: 1, FEB: 2, MAR: 3, APR: 4, MAY: 5, JUN: 6, JUL: 7, AUG: 8, SEP: 9, OCT: 10, NOV: 11, DEC: 12 };
const EVENT = /-(\d{2})([A-Z]{3})(\d{2})([A-Z]+)$/;

function num(v) {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

export function parseGameLine(m, kind) {
  if (m.status && !['active', 'open'].includes(m.status)) return null;
  const ev = EVENT.exec(m.event_ticker || '');
  if (!ev || !MONTHS[ev[2]]) return null;
  const ask = num(m.yes_ask_dollars) ?? (num(m.yes_ask) !== null ? num(m.yes_ask) / 100 : null);
  const bid = num(m.yes_bid_dollars) ?? (num(m.yes_bid) !== null ? num(m.yes_bid) / 100 : null);
  if (!(ask > 0 && ask < 1)) return null;
  const sub = String(m.yes_sub_title || m.title || '').trim();
  const suffix = String(m.ticker || '').split('-').pop() || '';
  const out = {
    kind,
    event: ev[4],
    date: `20${ev[1]}-${String(MONTHS[ev[2]]).padStart(2, '0')}-${ev[3]}`,
    ask,
    bid,
  };
  if (kind === 'ml') {
    out.team = sub.replace(/\s+wins?\??$/i, '').trim();
    out.code = suffix;
  } else if (kind === 'spread') {
    const s = /^(.+?) wins by over ([\d.]+)/i.exec(sub);
    if (!s) return null;
    out.team = s[1].trim();
    out.code = suffix.replace(/\d+$/, '');
    out.line = num(m.floor_strike) ?? Number(s[2]);
  } else {
    const t = /over ([\d.]+)/i.exec(sub);
    if (!t) return null;
    out.line = num(m.floor_strike) ?? Number(t[1]);
  }
  return out;
}

/** Every open winner / spread / total market for the league. Never throws; check `ok`. */
export async function fetchGameLines(cfg, { fetchJson = defaultFetchJson, pace = 0 } = {}) {
  const log = [];
  const lines = [];
  let ok = false;
  for (const [kind, series] of Object.entries(cfg.kalshiGames || {})) {
    let cursor = '';
    try {
      for (let page = 0; page < 10; page++) {
        if (pace) await new Promise((r) => setTimeout(r, pace));
        const json = await fetchJson(`${KALSHI}/markets?series_ticker=${series}&status=open&limit=1000${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`, { timeoutMs: 10000, retries: 0 });
        ok = true;
        for (const m of json.markets || []) {
          const q = parseGameLine(m, kind);
          if (q) lines.push(q);
        }
        cursor = json.cursor || '';
        if (!cursor || !(json.markets || []).length) break;
      }
    } catch (err) {
      log.push(`kalshi ${series}: ${err.message}`);
    }
  }
  return { ok, lines, log };
}

// ---------- the model ----------

// Standard normal CDF (Abramowitz-Stegun 7.1.26, error < 1.5e-7).
export function normCdf(x) {
  const t = 1 / (1 + 0.3275911 * Math.abs(x) / Math.SQRT2);
  const y = 1 - ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-(x * x) / 2);
  return x >= 0 ? (1 + y) / 2 : (1 - y) / 2;
}

const mean = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : 0);

/**
 * Power rating per team: average margin (home edge removed) adjusted for the opponents' ratings,
 * then points scored / allowed on a neutral floor. Everything is shrunk toward an average team
 * by n / (n + model.shrink), so 5 games don't look like a season.
 */
export function teamRatings(teamsData, model) {
  const teams = (teamsData && teamsData.teams) || {};
  const list = Object.values(teams).filter((t) => (t.results || []).length);
  const home = (g) => (g.home ? 1 : -1);
  const lg = mean(list.flatMap((t) => t.results.map((g) => g.pf)));
  let r = Object.fromEntries(list.map((t) => [t.abbr, 0]));
  for (let i = 0; i < 40; i++) {
    const next = {};
    for (const t of list) next[t.abbr] = mean(t.results.map((g) => g.pf - g.pa - model.hfa * home(g) + (r[g.opp] || 0)));
    const c = mean(Object.values(next));
    for (const k of Object.keys(next)) next[k] -= c;
    r = next;
  }
  const out = {};
  for (const t of list) {
    const n = t.results.length;
    const w = n / (n + model.shrink);
    out[t.abbr] = {
      abbr: t.abbr,
      name: t.name,
      n,
      rating: r[t.abbr] * w,
      off: lg + (mean(t.results.map((g) => g.pf - (model.hfa / 2) * home(g))) - lg) * w,
      def: lg + (mean(t.results.map((g) => g.pa + (model.hfa / 2) * home(g))) - lg) * w,
    };
  }
  return out;
}

/** Expected home-minus-away margin and total for away @ home. */
export function predictGame(ratings, away, home, model) {
  const a = ratings[away];
  const h = ratings[home];
  if (!a || !h) return null;
  const margin = h.rating - a.rating + model.hfa;
  const total = (h.off + a.def) / 2 + (a.off + h.def) / 2;
  return { margin, total, pHome: normCdf(margin / model.marginSd) };
}

// Kalshi names are city + a letter when a city has two teams ("Los Angeles L"); ESPN says "LA Clippers".
const norm = (s) => String(s || '').toLowerCase().replace(/^la /, 'los angeles ').replace(/[^a-z ]/g, '').replace(/\s+/g, ' ').trim();

export function teamByName(name, teams) {
  const key = norm(name);
  if (!key) return null;
  const hits = Object.values(teams || {}).filter((t) => norm(t.name).startsWith(key));
  return hits.length === 1 ? hits[0].abbr : null;
}

/**
 * Join Kalshi lines to games and score every side. -> games sorted by their best edge:
 * [{ event, date, away, home, pred, bets: [{ kind, label, side, price, model, edge }], best }]
 * YES costs the ask; NO costs 1 - bid; both plus Kalshi's fee. Books wider than 12c are skipped.
 *
 * A dozen or so final scores know far less than the market does (injuries, rest, lineups), so
 * the model only pulls the market's mid price `model.weight` of the way toward its own number,
 * and spreads / totals use just the main line (mid nearest 50%), not the far rungs where a
 * normal curve is least trustworthy.
 */
export function gameLineRows(lines, teamsData, cfg) {
  const model = cfg.lineModel;
  const teams = (teamsData && teamsData.teams) || {};
  const ratings = teamRatings(teamsData, model);
  // Kalshi team code -> our abbreviation, from the named winner / spread markets.
  const codeToAbbr = {};
  for (const l of lines) if (l.code && l.team && !codeToAbbr[l.code]) codeToAbbr[l.code] = teamByName(l.team, teams);
  const events = new Map();
  for (const l of lines) {
    const key = `${l.date}:${l.event}`;
    if (!events.has(key)) events.set(key, { event: l.event, date: l.date, lines: [] });
    events.get(key).lines.push(l);
  }
  const codes = Object.keys(codeToAbbr).sort((x, y) => y.length - x.length);
  const out = [];
  for (const e of events.values()) {
    const awayCode = codes.find((c) => e.event.startsWith(c) && codes.includes(e.event.slice(c.length)));
    if (!awayCode) continue;
    const homeCode = e.event.slice(awayCode.length);
    const away = codeToAbbr[awayCode];
    const home = codeToAbbr[homeCode];
    const pred = away && home ? predictGame(ratings, away, home, model) : null;
    if (!pred) continue;
    const bets = [];
    const usable = e.lines.filter((l) => l.bid !== null && l.bid > 0 && l.ask - l.bid <= 0.12);
    const main = {};
    for (const l of usable) {
      if (l.kind === 'ml') continue;
      const off = Math.abs((l.ask + l.bid) / 2 - 0.5);
      if (!main[l.kind] || off < main[l.kind].off) main[l.kind] = { l, off };
    }
    for (const l of usable) {
      if (l.kind !== 'ml' && main[l.kind].l !== l) continue;
      let p;
      let yes;
      let no;
      const abbr = l.code ? codeToAbbr[l.code] : null;
      if (l.kind === 'ml') {
        if (!abbr) continue;
        p = abbr === home ? pred.pHome : 1 - pred.pHome;
        yes = `${abbr} to win`;
        no = `${abbr === home ? away : home} to win (No on ${abbr})`;
      } else if (l.kind === 'spread') {
        if (!abbr) continue;
        const m = abbr === home ? pred.margin : -pred.margin;
        p = 1 - normCdf((l.line - m) / model.marginSd);
        yes = `${abbr} by ${Math.ceil(l.line)}+`;
        no = `${abbr === home ? away : home} +${l.line} (No on ${abbr} by ${Math.ceil(l.line)}+)`;
      } else {
        p = 1 - normCdf((l.line - pred.total) / model.totalSd);
        yes = `Over ${l.line}`;
        no = `Under ${l.line}`;
      }
      const mid = (l.ask + l.bid) / 2;
      p = mid + (model.weight ?? 1) * (p - mid);
      const yesCost = l.ask + kalshiFee(l.ask);
      bets.push({ kind: l.kind, label: yes, side: 'YES', price: l.ask, model: p, edge: p - yesCost });
      const noPrice = 1 - l.bid;
      bets.push({ kind: l.kind, label: no, side: 'NO', price: noPrice, model: 1 - p, edge: 1 - p - (noPrice + kalshiFee(noPrice)) });
    }
    if (!bets.length) continue;
    // Best side per bet type, so the list shows one winner / spread / total pick per game.
    const byKind = {};
    for (const b of bets) if (!byKind[b.kind] || b.edge > byKind[b.kind].edge) byKind[b.kind] = b;
    const picks = ['ml', 'spread', 'total'].map((k) => byKind[k]).filter(Boolean);
    out.push({ event: e.event, date: e.date, away, home, pred, ratings: { away: ratings[away], home: ratings[home] }, bets: picks, best: Math.max(...picks.map((b) => b.edge)) });
  }
  return out.sort((a, b) => b.best - a.best);
}

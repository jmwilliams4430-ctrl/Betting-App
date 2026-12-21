// "My picks" tab: the bets Claude recommended (tools/picks.json) and the build's live alerts
// (data/alerts.json). Pure helpers here; app.js renders them.

export const STAT_LABEL = {
  pts: 'pts', reb: 'reb', ast: 'ast', tpm: 'threes', stl: 'steals', blk: 'blocks', pra: 'PRA',
  pr: 'pts+reb', pa: 'pts+ast', ra: 'reb+ast', passYds: 'pass yds', passTd: 'pass TD', cmp: 'completions',
  int: 'INT thrown', rushYds: 'rush yds', rushAtt: 'rush att', rec: 'receptions', recYds: 'rec yds',
  rushRecYds: 'rush+rec yds', anyTd: 'anytime TD',
};

// The US Eastern calendar date, which is how slates are dated.
export function etDate(now = new Date()) {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(now);
}

export function legLabel(l) {
  return `${l.player} ${l.line}+ ${STAT_LABEL[l.m] || l.m}`;
}

export const payout = (b) => (b.price > 0 ? b.stake / b.price : 0);

// The unit a bet was sized in: its own, else $5 through 12/18 and the book's unit after.
export function unitOf(b, book) {
  if (b.unit) return b.unit;
  return b.slate <= '2026-12-18' ? 5 : book.unit || 3;
}

export function record(bets) {
  const done = bets.filter((b) => b.result === 'hit' || b.result === 'miss');
  const w = done.filter((b) => b.result === 'hit').length;
  const staked = done.reduce((a, b) => a + b.stake, 0);
  const net = done.reduce((a, b) => a + (b.net ?? 0), 0);
  return { w, l: done.length - w, staked, net, roi: staked ? net / staked : 0, pending: bets.length - done.length };
}

// Slates newest first, each with its bets and record.
export function bySlate(bets) {
  const m = new Map();
  for (const b of bets) {
    if (!m.has(b.slate)) m.set(b.slate, []);
    m.get(b.slate).push(b);
  }
  return [...m.entries()].sort((a, b) => (a[0] < b[0] ? 1 : -1)).map(([slate, list]) => ({ slate, bets: list, rec: record(list) }));
}

// Today's alerts from the build, newest first.
export function todaysAlerts(alerts, today) {
  return ((alerts && alerts.alerts) || []).filter((a) => a.date === today).sort((a, b) => (a.at < b.at ? 1 : -1));
}

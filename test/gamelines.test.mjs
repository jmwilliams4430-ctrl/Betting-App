import { test } from 'node:test';
import assert from 'node:assert/strict';
import { LEAGUES } from '../js/config.js';
import { parseGameLine, teamRatings, predictGame, teamByName, gameLineRows, normCdf } from '../js/gamelines.js';

// Market shapes as Kalshi lists them (from the live API).
const ml = (code, team, ask, bid, ev = 'KXNBAGAME-26DEC10TORMIL') => ({ ticker: `${ev}-${code}`, event_ticker: ev, yes_sub_title: team, strike_type: 'structured', yes_ask_dollars: String(ask), yes_bid_dollars: String(bid) });
const spread = (code, team, line, ask, bid) => ({ ticker: `KXNBASPREAD-26DEC10TORMIL-${code}${Math.ceil(line)}`, event_ticker: 'KXNBASPREAD-26DEC10TORMIL', yes_sub_title: `${team} wins by over ${line} points`, strike_type: 'greater', floor_strike: line, yes_ask_dollars: String(ask), yes_bid_dollars: String(bid) });
const total = (line, ask, bid) => ({ ticker: `KXNBATOTAL-26DEC10TORMIL-${Math.ceil(line)}`, event_ticker: 'KXNBATOTAL-26DEC10TORMIL', yes_sub_title: `Over ${line} points`, strike_type: 'greater', floor_strike: line, yes_ask_dollars: String(ask), yes_bid_dollars: String(bid) });

test('parses Kalshi winner, spread and total markets', () => {
  assert.deepEqual(parseGameLine(ml('LAL', 'Los Angeles L', 0.78, 0.72, 'KXNBAGAME-26DEC14NOPLAL'), 'ml'), { kind: 'ml', event: 'NOPLAL', date: '2026-12-14', ask: 0.78, bid: 0.72, team: 'Los Angeles L', code: 'LAL' });
  const s = parseGameLine(spread('TOR', 'Toronto', 8.5, 0.54, 0.37), 'spread');
  assert.deepEqual([s.team, s.code, s.line, s.event], ['Toronto', 'TOR', 8.5, 'TORMIL']);
  assert.equal(parseGameLine(total(252.5, 0.42, 0.02), 'total').line, 252.5);
});

test('ESPN names match Kalshi city names, including two-team cities', () => {
  const teams = { LAL: { abbr: 'LAL', name: 'Los Angeles Lakers' }, LAC: { abbr: 'LAC', name: 'LA Clippers' }, NO: { abbr: 'NO', name: 'New Orleans Pelicans' } };
  assert.equal(teamByName('Los Angeles L', teams), 'LAL');
  assert.equal(teamByName('Los Angeles C', teams), 'LAC');
  assert.equal(teamByName('New Orleans', teams), 'NO');
  assert.equal(teamByName('Los Angeles', teams), null, 'ambiguous');
});

// Three teams, two games each: MIL beats everyone by 10 at home and away, TOR is average, X is bad.
const results = (rows) => rows.map(([opp, pf, pa, home]) => ({ d: '2026-12-01', opp, pf, pa, home }));
const teamsData = {
  teams: {
    MIL: { abbr: 'MIL', name: 'Milwaukee Bucks', results: results([['TOR', 120, 110, 1], ['X', 125, 105, 0], ['TOR', 118, 112, 0], ['X', 121, 103, 1]]) },
    TOR: { abbr: 'TOR', name: 'Toronto Raptors', results: results([['MIL', 110, 120, 0], ['X', 115, 108, 1], ['MIL', 112, 118, 1], ['X', 113, 109, 0]]) },
    X: { abbr: 'X', name: 'Xavier Team', results: results([['MIL', 105, 125, 1], ['TOR', 108, 115, 0], ['MIL', 103, 121, 0], ['TOR', 109, 113, 1]]) },
  },
};

test('ratings order teams by adjusted margin and shrink small samples', () => {
  const model = LEAGUES.nba.lineModel;
  const r = teamRatings(teamsData, model);
  assert.ok(r.MIL.rating > r.TOR.rating && r.TOR.rating > r.X.rating);
  const raw = teamRatings(teamsData, { ...model, shrink: 0 });
  assert.ok(Math.abs(r.MIL.rating) < Math.abs(raw.MIL.rating), 'shrunk toward average');
  const p = predictGame(r, 'TOR', 'MIL', model);
  assert.ok(p.margin > model.hfa && p.pHome > 0.6);
  assert.ok(p.total > 215 && p.total < 245);
  assert.ok(Math.abs(normCdf(0) - 0.5) < 1e-9 && Math.abs(normCdf(1.96) - 0.975) < 1e-3);
});

test('gameLineRows maps away/home from the event code and picks the better side', () => {
  const lines = [
    parseGameLine(ml('TOR', 'Toronto', 0.5, 0.48), 'ml'),
    parseGameLine(ml('MIL', 'Milwaukee', 0.52, 0.5), 'ml'),
    parseGameLine(spread('TOR', 'Toronto', 5.5, 0.3, 0.27), 'spread'),
    parseGameLine(spread('TOR', 'Toronto', 12.5, 0.1, 0.07), 'spread'), // far rung: ignored, the 5.5 is nearer 50/50
    parseGameLine(total(300.5, 0.5, 0.45), 'total'),
    parseGameLine(total(250.5, 0.42, 0.02), 'total'), // 40c-wide book: skipped
  ];
  const [g] = gameLineRows(lines, teamsData, LEAGUES.nba);
  assert.deepEqual([g.away, g.home], ['TOR', 'MIL']);
  const byKind = Object.fromEntries(g.bets.map((b) => [b.kind, b]));
  assert.match(byKind.ml.label, /^MIL to win/); // YES on MIL or NO on TOR: same bet
  assert.ok(byKind.ml.edge > 0.02, 'model likes the better team at a coin-flip price');
  // Only pulled 30% of the way from the market mid toward the raw model.
  const raw = teamRatings(teamsData, LEAGUES.nba.lineModel);
  const pHome = predictGame(raw, 'TOR', 'MIL', LEAGUES.nba.lineModel).pHome;
  const mid = (0.52 + 0.5) / 2;
  assert.ok(Math.abs(byKind.ml.model - (mid + 0.3 * (pHome - mid))) < 1e-9 || Math.abs(byKind.ml.model - (1 - ((0.5 + 0.48) / 2 + 0.3 * (1 - pHome - 0.49)))) < 1e-9);
  assert.equal(byKind.spread.side, 'NO');
  assert.match(byKind.spread.label, /^MIL \+5\.5/);
  assert.equal(byKind.total.label, 'Under 300.5');
  assert.equal(g.best, Math.max(...g.bets.map((b) => b.edge)));
});

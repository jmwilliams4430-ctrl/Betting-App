import { test } from 'node:test';
import assert from 'node:assert/strict';
import { LEAGUES } from '../js/config.js';
import { parseKalshiMarket, parsePolyUsMarket, fetchMarketQuotes, nameKey, kalshiFee, polyFee } from '../js/odds.js';
import { bestBets } from '../js/props.js';

test('Kalshi rung "Player: 250+" parses to a 250+ quote with fee in the cost', () => {
  const q = parseKalshiMarket(
    { event_ticker: 'KXNFLPASSYDS-26OCT12HOUBUF', yes_sub_title: 'C.J. Stroud: 250+', floor_strike: 249.5, strike_type: 'greater', yes_ask_dollars: '0.6400', yes_bid_dollars: '0.6200', status: 'active' },
    'passYds',
    'KXNFLPASSYDS',
  );
  assert.equal(q.name, 'C.J. Stroud');
  assert.equal(q.line, 250);
  assert.equal(q.date, '2026-10-12');
  assert.equal(q.price, 0.64);
  assert.ok(Math.abs(q.cost - (0.64 + kalshiFee(0.64))) < 1e-12);
});

test('Kalshi markets with no real price or a huge spread are dropped', () => {
  const base = { event_ticker: 'KXNBAPTS-26OCT21LALGSW', yes_sub_title: 'LeBron James: 25+', strike_type: 'greater' };
  assert.equal(parseKalshiMarket({ ...base, yes_ask_dollars: '0.9900' }, 'pts', 'KXNBAPTS'), null);
  assert.equal(parseKalshiMarket({ ...base, yes_ask_dollars: '0.6000', yes_bid_dollars: '0.3000' }, 'pts', 'KXNBAPTS'), null);
});

test('nameKey matches across punctuation, accents and suffixes', () => {
  assert.equal(nameKey('C.J. Stroud'), nameKey('CJ Stroud'));
  assert.equal(nameKey('Michael Pittman Jr.'), nameKey('Michael Pittman'));
  assert.equal(nameKey('Luka Dončić'), nameKey('Luka Doncic'));
});

test('fetchMarketQuotes reports Kalshi as unavailable instead of throwing', async () => {
  const fetchJson = async () => {
    throw new Error('Failed to fetch');
  };
  const r = await fetchMarketQuotes(LEAGUES.nfl, { fetchJson, now: new Date('2026-10-11T12:00:00Z') });
  assert.equal(r.venues.K, false);
  assert.deepEqual(r.quotes, []);
  assert.ok(r.log[0].includes('Failed to fetch'));
});

test('fetchMarketQuotes collects Kalshi rungs across series', async () => {
  const fetchJson = async (url) => {
    const ticker = /series_ticker=(\w+)/.exec(url)[1];
    if (ticker !== 'KXNFLPASSYDS') return { markets: [] };
    return { markets: [{ event_ticker: 'KXNFLPASSYDS-26OCT15SEADEN', yes_sub_title: 'Bo Nix: 225+', strike_type: 'greater', yes_ask_dollars: '0.3000', yes_bid_dollars: '0.2800' }] };
  };
  const r = await fetchMarketQuotes(LEAGUES.nfl, { fetchJson, now: new Date('2026-10-14T12:00:00Z') });
  assert.equal(r.venues.K, true);
  assert.deepEqual(r.quotes.map((q) => [q.name, q.m, q.line, q.price]), [['Bo Nix', 'passYds', 225, 0.3]]);
});

test('CFB has no prediction-market lookups', () => {
  assert.equal(LEAGUES.cfb.kalshiSeries, undefined);
});

test('bestBets ranks by hit rate minus the cheapest price', () => {
  const games = [260, 240, 255, 230, 280, 210, 250, 245, 300, 235].map((y) => ({ att: 33, passYds: y, s: 2026 }));
  const players = [{ id: '1', name: 'C.J. Stroud', games }];
  const quotes = [
    { v: 'K', name: 'C.J. Stroud', m: 'passYds', line: 225, price: 0.6, cost: 0.62, date: '2026-10-12' },
    { v: 'P', name: 'CJ Stroud', m: 'passYds', line: 225, price: 0.65, cost: 0.65, date: '2026-10-12' },
    { v: 'K', name: 'C.J. Stroud', m: 'passYds', line: 275, price: 0.5, cost: 0.52, date: '2026-10-12' },
    { v: 'K', name: 'Someone Else', m: 'passYds', line: 200, price: 0.5, cost: 0.52, date: '2026-10-12' },
  ];
  const rows = bestBets(players, LEAGUES.nfl.markets, quotes, nameKey, { window: 10, minRate: 0.8, minGames: 5 });
  assert.equal(rows.length, 2);
  const top = rows[0];
  assert.equal(top.line, 225); // 9/10 -> 10/12 = .833 vs .62
  assert.equal(top.best.v, 'K');
  assert.equal(top.quotes.length, 2);
  assert.ok(Math.abs(top.edge - (10 / 12 - 0.62)) < 1e-9);
  assert.ok(rows[1].edge < 0); // 275+: 2/10 -> 3/12 = .25 vs .52
});

test('Polymarket US "250+" market uses the app price, with the fee only in the cost', () => {
  const q = parsePolyUsMarket(
    {
      sportsMarketType: 'football_player_passing_yards',
      line: 250,
      title: 'C.J. Stroud 250+ Passing Yards',
      subject: { name: 'C.J. Stroud' },
      bestAskQuote: { value: '0.64', currency: 'USD' },
      bestBidQuote: { value: '0.62', currency: 'USD' },
      status: 'MARKET_STATUS_OPEN',
    },
    'football',
    'nfl-hou-buf-2026-10-12',
    '2026-10-12',
  );
  assert.deepEqual([q.v, q.name, q.m, q.line, q.price], ['P', 'C.J. Stroud', 'passYds', 250, 0.64]);
  assert.ok(Math.abs(q.cost - (0.64 + polyFee(0.64))) < 1e-12);
  assert.equal(q.url, 'https://polymarket.us/event/nfl-hou-buf-2026-10-12');
});

test('Polymarket US: closed, one-sided and non-player markets dropped; combos map first', () => {
  const base = { sportsMarketType: 'football_player_rushing_yards', line: 60, title: 'Josh Allen 60+ Rushing Yards', bestAskQuote: { value: '0.30' } };
  assert.equal(parsePolyUsMarket(base, 'football', 's', 'd').name, 'Josh Allen');
  assert.equal(parsePolyUsMarket({ ...base, status: 'MARKET_STATUS_CLOSED' }, 'football', 's', 'd'), null);
  assert.equal(parsePolyUsMarket({ ...base, bestBidQuote: { value: '0.05' } }, 'football', 's', 'd'), null);
  assert.equal(parsePolyUsMarket({ ...base, sportsMarketType: 'football_game_moneyline' }, 'football', 's', 'd'), null);
  const mk = (type) => parsePolyUsMarket({ sportsMarketType: `basketball_player_${type}`, line: 30, subject: { name: 'Nikola Jokic' }, bestAskQuote: { value: '0.5' } }, 'basketball', 's', 'd')?.m;
  assert.equal(mk('points_rebounds_assists'), 'pra');
  assert.equal(mk('points'), 'pts');
  assert.equal(mk('three_pointers_made'), 'tpm');
});

test('both venues are quoted, and Best Bets prices each prop at the cheaper one', async () => {
  const fetchJson = async (url) => {
    if (url.includes('gateway.polymarket.us')) {
      return { events: [{ slug: 'nfl-hou-buf-2026-10-12', markets: [{ sportsMarketType: 'football_player_passing_yards', line: 250, subject: { name: 'C.J. Stroud' }, bestAskQuote: { value: '0.55' }, bestBidQuote: { value: '0.53' } }] }] };
    }
    const ticker = /series_ticker=(\w+)/.exec(url)[1];
    if (ticker !== 'KXNFLPASSYDS') return { markets: [] };
    return { markets: [{ event_ticker: 'KXNFLPASSYDS-26OCT12HOUBUF', yes_sub_title: 'C.J. Stroud: 250+', strike_type: 'greater', yes_ask_dollars: '0.6000', yes_bid_dollars: '0.5800' }] };
  };
  const r = await fetchMarketQuotes(LEAGUES.nfl, { fetchJson, now: new Date('2026-10-11T12:00:00Z') });
  assert.deepEqual(r.venues, { K: true, P: true });
  assert.deepEqual(r.quotes.map((q) => q.v).sort(), ['K', 'P']);
  const games = Array.from({ length: 10 }, () => ({ att: 33, passYds: 270, s: 2026 }));
  const [row] = bestBets([{ id: '1', name: 'C.J. Stroud', games }], LEAGUES.nfl.markets, r.quotes, nameKey, { window: 10, minGames: 5 });
  assert.equal(row.best.v, 'P');
  assert.equal(row.quotes.length, 2);
});

test('a Polymarket outage leaves Kalshi working', async () => {
  const fetchJson = async (url) => {
    if (url.includes('polymarket')) throw new Error('HTTP 403');
    return { markets: [] };
  };
  const r = await fetchMarketQuotes(LEAGUES.nba, { fetchJson });
  assert.deepEqual(r.venues, { K: true, P: false });
  assert.ok(r.log.some((l) => l.includes('polymarket')));
});

test('Polymarket US props come from each game page; far-off games and the browser skip it', async () => {
  const urls = [];
  const fetchJson = async (url) => {
    urls.push(url);
    if (url.includes('/events/slug/nba-was-bos-2026-12-16')) {
      return { event: { markets: [{ sportsMarketType: 'basketball_player_assists', line: 2, question: 'Will Jayson Tatum record at least 2 assists in WAS Wizards vs. BOS Celtics?', bestAskQuote: { value: '0.9' }, bestBidQuote: { value: '0.88' } }] } };
    }
    if (url.includes('gateway.polymarket.us')) {
      const winner = { sportsMarketType: 'basketball_team_full_game_winner', bestAskQuote: { value: '0.6' } };
      return { events: [{ slug: 'nba-was-bos-2026-12-16', markets: [winner] }, { slug: 'nba-lal-gsw-2026-12-25', markets: [winner] }] };
    }
    return { markets: [] };
  };
  const now = new Date('2026-12-16T15:00:00Z');
  const r = await fetchMarketQuotes(LEAGUES.nba, { fetchJson, now });
  const poly = r.quotes.filter((q) => q.v === 'P');
  assert.equal(poly.length, 1);
  assert.equal(poly[0].name, 'Jayson Tatum');
  assert.equal(poly[0].line, 2);
  assert.ok(!urls.some((u) => u.includes('lal-gsw')));
  urls.length = 0;
  const b = await fetchMarketQuotes(LEAGUES.nba, { fetchJson, now, polymarket: false });
  assert.equal(b.venues.P, false);
  assert.ok(!urls.some((u) => u.includes('polymarket')));
});

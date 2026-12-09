// One-off: list Kalshi series and sample markets for NBA/NFL game lines (moneyline, spread, total).
const KALSHI = 'https://api.elections.kalshi.com/trade-api/v2';
const get = async (u) => (await fetch(u)).json();
try {
  const s = await get(`${KALSHI}/series?category=Sports`);
  const tickers = (s.series || []).map((x) => x.ticker).filter((t) => /^KX(NBA|NFL)/.test(t) && !/(PTS|REB|AST|3PT|STL|BLK|PRA|PR$|PA$|RA$|YDS|TDS|TD$|COMP|INT|ATT|REC|LADDER|ESCALATOR|FFPTS)/.test(t));
  console.log('series:', tickers.join(' '));
} catch (e) { console.log('series list failed', e.message); }
for (const t of ['KXNBAGAME', 'KXNBASPREAD', 'KXNBATOTAL', 'KXNFLGAME', 'KXNFLSPREAD', 'KXNFLTOTAL']) {
  try {
    const j = await get(`${KALSHI}/markets?series_ticker=${t}&status=open&limit=6`);
    console.log(`${t}: ${(j.markets || []).length} open`);
    for (const m of (j.markets || []).slice(0, 4)) {
      console.log(`  ${m.ticker} | event ${m.event_ticker} | title "${m.title}" | yes "${m.yes_sub_title}" | no "${m.no_sub_title}" | strike ${m.strike_type} ${m.floor_strike ?? ''} | ask ${m.yes_ask_dollars} bid ${m.yes_bid_dollars} | ${m.expected_expiration_time || m.close_time}`);
    }
  } catch (e) { console.log(`${t} failed`, e.message); }
}

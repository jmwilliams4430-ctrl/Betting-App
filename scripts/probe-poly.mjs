// One-off: what Polymarket US returns for player props now.
const PMUS = 'https://gateway.polymarket.us/v1';
const get = async (u) => { const r = await fetch(u); const t = await r.text(); try { return { status: r.status, json: JSON.parse(t) }; } catch { return { status: r.status, text: t.slice(0, 300) }; } };
for (const tag of ['nba', 'nfl']) {
  const now = new Date();
  const day = (o) => new Date(now.getTime() + o * 86400000).toISOString().slice(0, 10);
  for (const url of [
    `${PMUS}/events?tagSlug=${tag}&active=true&closed=false&startDateMin=${day(-1)}T00:00:00Z&startDateMax=${day(9)}T00:00:00Z&limit=100`,
    `${PMUS}/events?tagSlug=${tag}&active=true&closed=false&limit=20`,
  ]) {
    const r = await get(url);
    const list = r.json ? (r.json.events || (Array.isArray(r.json) ? r.json : [])) : [];
    console.log(`${tag} ${r.status} ${url.slice(PMUS.length)} -> ${list.length} events ${r.text || ''} keys ${r.json ? Object.keys(r.json).join(',') : ''}`);
    for (const ev of list.slice(0, 4)) {
      const ms = ev.markets || [];
      const types = [...new Set(ms.map((m) => m.sportsMarketType))].slice(0, 12);
      console.log(`   slug ${ev.slug} | markets ${ms.length} | types ${types.join(' ')}`);
      const pm = ms.find((m) => String(m.sportsMarketType || '').includes('player'));
      if (pm) console.log('   sample ' + JSON.stringify(pm).slice(0, 700));
    }
    if (list[0] && /\d{4}-\d{2}-\d{2}$/.test(list[0].slug)) {
      const full = await get(`${PMUS}/events/slug/${encodeURIComponent(list[0].slug)}`);
      const ev = full.json ? (full.json.event || full.json) : {};
      const ms = ev.markets || [];
      console.log(`   detail ${full.status} markets ${ms.length} types ${[...new Set(ms.map((m) => m.sportsMarketType))].slice(0, 15).join(' ')}`);
      const pm = ms.find((m) => String(m.sportsMarketType || '').includes('player'));
      if (pm) {
        const { description, ...rest } = pm;
        console.log('   detail keys of player market: ' + Object.keys(pm).join(','));
        console.log('   detail sample (no description) ' + JSON.stringify(rest).slice(0, 1800));
      }
      console.log('   detail keys ' + Object.keys(full.json || {}).join(',') + ' | event keys ' + Object.keys(ev).join(','));
      for (const extra of [`${PMUS}/markets?eventSlug=${encodeURIComponent(list[0].slug)}&limit=200`, `${PMUS}/events/slug/${encodeURIComponent(list[0].slug)}/markets`]) {
        const x = await get(extra);
        const arr = x.json ? (x.json.markets || (Array.isArray(x.json) ? x.json : [])) : [];
        console.log(`   try ${extra.slice(PMUS.length)} -> ${x.status} ${arr.length} markets ${[...new Set(arr.map((m) => m.sportsMarketType))].slice(0, 12).join(' ')} ${x.text || ''}`);
      }
    }
  }
}

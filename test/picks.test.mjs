import { test } from 'node:test';
import assert from 'node:assert/strict';
import { etDate, legLabel, payout, unitOf, record, bySlate, todaysAlerts } from '../js/picks.js';

test('etDate uses the US Eastern date', () => {
  assert.equal(etDate(new Date('2026-12-21T03:30:00Z')), '2026-12-20'); // 10:30 PM ET
  assert.equal(etDate(new Date('2026-12-21T15:00:00Z')), '2026-12-21');
});

test('labels, payout and units', () => {
  assert.equal(legLabel({ player: 'Zion Williamson', line: 20, m: 'pts' }), 'Zion Williamson 20+ pts');
  assert.ok(Math.abs(payout({ stake: 9, price: 0.45 }) - 20) < 1e-9);
  assert.equal(unitOf({ slate: '2026-12-18' }, { unit: 3 }), 5);
  assert.equal(unitOf({ slate: '2026-12-19' }, { unit: 3 }), 3);
  assert.equal(unitOf({ slate: '2026-12-19', unit: 2 }, { unit: 3 }), 2);
});

test('record counts settled bets only; slates come newest first', () => {
  const bets = [
    { slate: '2026-12-19', stake: 9, result: 'hit', net: 11 },
    { slate: '2026-12-19', stake: 6, result: 'miss', net: -6 },
    { slate: '2026-12-20', stake: 6, result: null },
  ];
  const r = record(bets);
  assert.deepEqual([r.w, r.l, r.staked, r.net, r.pending], [1, 1, 15, 5, 1]);
  assert.deepEqual(bySlate(bets).map((s) => s.slate), ['2026-12-20', '2026-12-19']);
});

test('todaysAlerts keeps today only, newest first', () => {
  const a = { alerts: [{ date: '2026-12-21', at: '2026-12-21T22:17Z' }, { date: '2026-12-20', at: 'x' }, { date: '2026-12-21', at: '2026-12-21T23:17Z' }] };
  assert.deepEqual(todaysAlerts(a, '2026-12-21').map((x) => x.at), ['2026-12-21T23:17Z', '2026-12-21T22:17Z']);
  assert.deepEqual(todaysAlerts(null, '2026-12-21'), []);
});

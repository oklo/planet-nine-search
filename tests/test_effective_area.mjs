import assert from 'node:assert/strict';
import test from 'node:test';
import {effectiveAreas} from '../coordinator/coordination/effective-area.mjs';

function footprint(ra, dec) {
  const rad = Math.PI / 180, a = ra * rad, d = dec * rad;
  function sky(x, y) {
    const east = (x - 0.5) * rad, north = (y - 0.5) * rad;
    const xx = Math.cos(a) * Math.cos(d) - east * Math.sin(a) - north * Math.cos(a) * Math.sin(d);
    const yy = Math.sin(a) * Math.cos(d) + east * Math.cos(a) - north * Math.sin(a) * Math.sin(d);
    const zz = Math.sin(d) + north * Math.cos(d);
    return [(Math.atan2(yy, xx) / rad + 360) % 360, Math.atan2(zz, Math.hypot(xx, yy)) / rad];
  }
  const edge = Array.from({length: 17}, (_, i) => i / 16);
  return [...edge.map(t => sky(t, 0)), ...edge.map(t => sky(1, t)),
    ...edge.map(t => sky(1 - t, 1)), ...edge.map(t => sky(0, 1 - t))];
}
const layers = [700, 1000].map(distance_au => ({distance_au, rows: Array(7).fill('1111111')}));
const geometry = {reference_sector: 2, layers};
function field(id, ra = 0, dec = 0, recovered = true, bright_stars = 100) {
  return {task_id: id, state: 'complete', sectors: [1, 2, 3],
    quality: [1, 2, 3].map(() => ({difficulty: {bright_stars}})),
    footprints: [{sector: 1, ra_dec_deg: footprint(ra + 4, dec)}, {sector: 2, ra_dec_deg: footprint(ra, dec)}],
    injections: [{reference_index: null, V: 20, assessed: true, recovered},
      {reference_index: null, V: 21, assessed: true, recovered: false}]};
}
function benchmark(fields, legacy) {
  return effectiveAreas(fields, legacy).find(r => r.magnitude === 20 && r.distance === 700);
}

test('square degrees on both hemispheres, across RA zero, and around the pole', () => {
  for (const [ra, dec] of [[0, 0], [5, 45], [359.99, -38], [110, 89.95]]) {
    const score = benchmark([field('a', ra, dec)], {a: geometry});
    assert.ok(Math.abs(score.area - 1) < .003, String(score.area));
  }
});

test('pool comparable recoveries, count overlapping sky once and keep the stronger measurement', () => {
  const a = field('a'), b = field('b', 0, 0, false), c = field('c', 0, 0, true, 900);
  const legacy = {a: geometry, b: geometry, c: geometry};
  const pooled = benchmark([a, b, a], legacy);
  assert.equal(pooled.tested, 2);
  assert.ok(Math.abs(pooled.area - .5) < .002);
  assert.ok(Math.abs(benchmark([a, b, c], legacy).area - 1) < .003);
  b.footprints[1].ra_dec_deg = footprint(.5, 0);
  assert.ok(Math.abs(benchmark([a, b], legacy).area - .75) < .003);
});

test('use only supported reference cells and distinguish missing assessments from measured zero', () => {
  const a = field('a');
  const mask = {reference_sector: 2, layers: [{distance_au: 700, rows: Array(7).fill('1000000')}]};
  const area = benchmark([a], {a: mask}).area;
  assert.ok(Math.abs(area - 1 / 7) < .002, String(area));
  a.injections[0].recovered = false;
  assert.equal(benchmark([a], {a: mask}).area, 0);
  a.injections[0].assessed = false;
  assert.equal(benchmark([a], {a: mask}).area, null);
  a.injections[0].assessed = true;
  a.injections[0].reference_index = 17;
  assert.equal(benchmark([a], {a: mask}).area, null);
});

test('eight-source fields use their published geometry and actual magnitude and distance', () => {
  const a = field('new');
  a.injection_geometry = geometry;
  a.injections = [700, 1000].flatMap(distance_au => [19.5, 19.5, 20, 20].map(V => ({
    V, distance_au, reference_index: null, assessed: true, recovered: distance_au === 1000,
  })));
  const rows = effectiveAreas([a], {});
  const at = (v, d) => rows.find(r => r.magnitude === v && r.distance === d);
  assert.deepEqual([at(20, 700).area, at(20, 700).tested], [0, 2]);
  assert.ok(Math.abs(at(20, 1000).area - 1) < .003);
  assert.equal(at(21, 1000).area, null);
  a.state = 'needs_followup';
  assert.equal(benchmark([a], {}).area, null);
});

// Effective square degrees for a fixed visual magnitude and parallax distance.
const degrees = 180 / Math.PI;
const depths = [19.5, 20, 21];
const distances = [700, 1000];
const lerp = (a, b, t) => a.map((v, i) => v + t * (b[i] - v));

function unitVector([ra, dec]) {
  const lat = dec / degrees, lon = ra / degrees;
  return [Math.cos(lat) * Math.cos(lon), Math.cos(lat) * Math.sin(lon), Math.sin(lat)];
}

// The atlas stores 17 WCS samples on each detector edge in perimeter order.
// Interpolate their curvature onto the 7 × 7 reference-pixel geometry grid.
function skyGrid(perimeter) {
  const p = perimeter.map(unitVector);
  function edge(start, t) {
    const i = Math.min(15, Math.floor(16 * t));
    return lerp(p[start + i], p[start + i + 1], 16 * t - i);
  }
  return Array.from({length: 8}, (_, j) => Array.from({length: 8}, (_, i) => {
    const u = i / 7, v = j / 7;
    const across = lerp(edge(51, 1 - v), edge(17, v), u);
    const along = lerp(edge(0, u), edge(34, 1 - u), v);
    const corners = lerp(lerp(p[0], p[16], u), lerp(p[50], p[34], u), v);
    const point = across.map((a, k) => a + along[k] - corners[k]);
    return point.map(a => a / Math.hypot(...point));
  }));
}

// Split at the equator before projecting each hemisphere onto its own Lambert
// equal-area plane. This also covers fields crossing RA zero or a celestial pole.
function projectHalf(poly, pole) {
  const points = [];
  let prev = poly.at(-1);
  for (const next of poly) {
    if (prev[2] * next[2] < 0) {
      const cut = lerp(prev, next, prev[2] / (prev[2] - next[2]));
      const norm = Math.hypot(cut[0], cut[1]);
      points.push([cut[0] / norm, cut[1] / norm, 0]);
    }
    if (pole * next[2] >= 0) points.push(next);
    prev = next;
  }
  return points.map(([x, y, z]) => {
    const scale = degrees * Math.sqrt(2 / (1 + pole * z));
    return [scale * x, scale * y];
  });
}

function addPolygon(strips, polygon, weight, step) {
  if (polygon.length < 3 || weight === 0) return;
  const ys = polygon.map(p => p[1]);
  const end = Math.ceil(Math.max(...ys) / step - 0.5);
  for (let row = Math.ceil(Math.min(...ys) / step - 0.5); row < end; row++) {
    const y = (row + 0.5) * step;
    const crossings = [];
    let a = polygon.at(-1);
    for (const b of polygon) {
      if ((a[1] > y) !== (b[1] > y)) crossings.push(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]));
      a = b;
    }
    crossings.sort((a, b) => a - b);
    if (!strips.has(row)) strips.set(row, []);
    const events = strips.get(row);
    for (let i = 0; i + 1 < crossings.length; i += 2) {
      events.push([crossings[i], weight, 1], [crossings[i + 1], weight, -1]);
    }
  }
}

// Count shared sky once, at the best demonstrated efficiency covering it.
// Repeated visits are correlated and get no independent-trial bonus.
function integratedArea(strips, step) {
  let total = 0;
  for (const events of strips.values()) {
    events.sort((a, b) => a[0] - b[0]);
    let previous = events[0][0], best = 0;
    const active = new Map();
    for (const [x, weight, delta] of events) {
      total += (x - previous) * best * step;
      const count = (active.get(weight) || 0) + delta;
      if (count) active.set(weight, count);
      else active.delete(weight);
      best = Math.max(0, ...active.keys());
      previous = x;
    }
  }
  return total;
}

function crowding(field) {
  const stars = (field.quality || []).map(q => q.difficulty?.bright_stars);
  if (stars.length !== field.sectors.length || !stars.every(Number.isFinite)) return 'unknown';
  stars.sort((a, b) => a - b);
  const median = stars[Math.floor(stars.length / 2)];
  return median < 300 ? 'sparse' : median < 600 ? 'moderate' : 'crowded';
}

function calibratedFields(fields, legacy) {
  const result = [], seen = new Set();
  for (const field of fields) {
    if (field.state !== 'complete' || !field.task_id || seen.has(field.task_id)) continue;
    const geometry = field.injection_geometry || legacy[field.task_id];
    if (!geometry || field.sectors?.length !== 3 || !field.sectors.includes(geometry.reference_sector)) continue;
    const perimeter = field.footprints?.find(p => p.sector === geometry.reference_sector)?.ra_dec_deg;
    if (perimeter?.length !== 68) continue;
    const native = Boolean(field.injection_geometry);
    const trials = field.injections || [];
    if (trials.length !== (native ? 8 : 2) || !trials.every(t => t.reference_index === null)) continue;
    const grid = skyGrid(perimeter);
    const design = (native ? 'eight-' : 'two-') + crowding(field);
    for (const {distance_au: distance, rows} of geometry.layers) {
      if (!distances.includes(distance) || rows.length !== 7 || !rows.every(row => /^[01]{7}$/.test(row))) continue;
      const cells = [];
      rows.forEach((row, y) => [...row].forEach((bit, x) => {
        if (bit === '1') {
          const cell = [grid[y][x], grid[y][x + 1], grid[y + 1][x + 1], grid[y + 1][x]];
          cells.push([projectHalf(cell, 1), projectHalf(cell, -1)]);
        }
      }));
      for (const magnitude of depths) {
        const matches = trials.filter(t => t.V === magnitude && t.assessed === true &&
          typeof t.recovered === 'boolean' &&
          (native ? t.distance_au : (t.V === 20 ? 700 : t.V === 21 ? 1000 : null)) === distance);
        if (matches.length) result.push({distance, magnitude, design, cells, tested: matches.length,
          found: matches.filter(t => t.recovered).length});
      }
    }
    seen.add(field.task_id);
  }
  return result;
}

export function effectiveAreas(fields, legacy, step = 0.005) {
  const calibrated = calibratedFields(fields, legacy);
  return depths.flatMap(magnitude => distances.map(distance => {
    const rows = calibrated.filter(r => r.distance === distance && r.magnitude === magnitude);
    const pools = new Map();
    let tested = 0, found = 0;
    for (const r of rows) {
      if (!pools.has(r.design)) pools.set(r.design, {found: 0, tested: 0});
      const pool = pools.get(r.design);
      pool.found += r.found;
      pool.tested += r.tested;
      tested += r.tested;
      found += r.found;
    }
    const planes = [new Map(), new Map()];
    for (const {design, cells} of rows) {
      const pool = pools.get(design);
      const weight = pool.found / pool.tested;
      for (const cell of cells) {
        for (let i = 0; i < 2; i++) addPolygon(planes[i], cell[i], weight, step);
      }
    }
    const area = tested ? integratedArea(planes[0], step) + integratedArea(planes[1], step) : null;
    return {magnitude, distance, area, fields: rows.length, found, tested};
  }));
}

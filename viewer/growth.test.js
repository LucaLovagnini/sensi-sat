/**
 * The chart of the area on screen (growth.js), over the published statistics of every island.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {addedSince, sumStats, totalAt} from './count.js';
import {curveSvg, growthOf, yearAt} from './growth.js';

const SLIDER = {from: 1900, to: 2026, roundYears: new Set([1980, 1900, 1910, 1920, 1930, 1940, 1950, 1960, 1970, 1975])};
const islands = JSON.parse(readFileSync(new URL('../data/processed/statistics/layers.json', import.meta.url), 'utf8'))['buildings-dated'];
const published = Object.fromEntries(Object.entries(islands).map(([name, {properties}]) => [name, properties.extent_by_year]));
const ALL = {...published, 'all the islands': sumStats(Object.values(islands).map(({properties}) => properties)).extent_by_year};
/** Few buildings: the register's round years are nearly all there is. */
const VILLAGE = {1900: 0.02, 1911: 0.021, 1950: 0.05, 1958: 0.06, 1960: 0.1, 1961: 0.101, 1980: 0.12, 2003: 0.13};
const YEARS = Array.from({length: 127}, (_, i) => 1900 + i);
const close = (a, b, message, by = 1e-9) => assert.ok(Math.abs(a - b) <= by, `${message}: ${a}, not ${b}`);

/** The height of the broken line `points` at a year. */
function height(points, year) {
  const i = points.findIndex(([y]) => y >= year);
  if (i <= 0) return points[Math.max(i, 0)][1];
  const [[y1, v1], [y2, v2]] = [points[i - 1], points[i]];
  return v1 + (v2 - v1) * (year - y1) / (y2 - y1);
}

test('the curve at the chosen year is the number on screen, in both views', () => {
  for (const [name, series] of Object.entries(ALL)) {
    const growth = growthOf(series, SLIDER);
    for (const year of YEARS) {
      const last = Object.keys(series).map(Number).filter((y) => y <= year).at(-1);
      const drawn = (since) => {
        const [, x, y] = curveSvg(growth, year, since).match(/class="dot" d="M([\d.-]+),([\d.-]+)L/).map(Number);
        close(x, 100 * (year - 1900) / 126, `${name}, ${year}: the place`, 0.001);
        return growth.total * (100 - y) / 100;
      };
      const rounding = growth.total * 1e-5;
      close(drawn(false), series[last], `${name}, State at ${year}`, rounding);
      close(growth.total - drawn(true), addedSince(series, year), `${name}, Added since ${year}`, rounding);
    }
  }
});

test('every yearly total is inside the band, and from the last round year on the line', () => {
  for (const [name, series] of Object.entries({...ALL, VILLAGE})) {
    const {band: {upper, lower}, line} = growthOf(series, SLIDER);
    for (const year of YEARS) {
      const total = totalAt(series, year);
      if (year >= 1980) close(height(line, year), total, `${name}, ${year}`);
      if (year > 1980) continue;
      assert.ok(height(lower, year) <= total + 1e-9, `${name}, ${year}: under the band`);
      assert.ok(height(upper, year) >= total - 1e-9, `${name}, ${year}: over the band`);
    }
    assert.deepEqual([upper.at(0), upper.at(-1), lower.at(0)], [line.at(0), line.at(0), upper.at(0)]
      .with(0, [1900, totalAt(series, 1900)]), name);
    assert.deepEqual(lower.at(-1), line[1], `${name}: the band does not end on the line`);
  }
});

test('no round year looks like a building boom', () => {
  // The step of 1950, 1960 or 1970 is spread over the years around it, in both edges.
  for (const [name, series] of Object.entries({...ALL, VILLAGE})) {
    const {band} = growthOf(series, SLIDER);
    for (const year of [1950, 1960, 1970]) {
      const step = totalAt(series, year) - totalAt(series, year - 1);
      if (step < 0.02 * totalAt(series, 2026)) continue;
      for (const [side, edge] of Object.entries(band)) {
        const rise = height(edge, year) - height(edge, year - 1);
        assert.ok(rise < 0.4 * step, `${name}, ${side}: ${rise} of the ${step} of ${year} comes in one year`);
      }
    }
  }
});

test('the decades and what stood in 1900 add up to the total', () => {
  for (const [name, series] of Object.entries(ALL)) {
    const {decades, total} = growthOf(series, SLIDER);
    assert.deepEqual([decades.length, decades[0].from, decades.at(-1).to], [13, 1901, 2026]);
    decades.forEach(({from, to, added, total: sum, rounded, unfinished}, i) => {
      assert.equal(from, 1901 + 10 * i);
      close(added, addedSince(series, from - 1) - addedSince(series, to), `${name}, ${from}`, 2e-6);
      close(sum, totalAt(series, to), `${name}, by ${to}`);
      assert.equal(rounded, to <= 1980);
      assert.equal(unfinished, to === 2026);
    });
    close(totalAt(series, 1900) + decades.reduce((sum, {added}) => sum + added, 0), total, name, 1e-6);
  }
});

test('half of the total stood by the year given, and not a year earlier', () => {
  for (const [name, series] of Object.entries(ALL)) {
    const {half: {year, by, after}, total} = growthOf(series, SLIDER);
    assert.ok(totalAt(series, year) >= total / 2 && totalAt(series, year - 1) < total / 2, `${name}: ${year}`);
    close(by, 100 * totalAt(series, year) / total, name);
    close(by + after, 100, name);
  }
});

test('"half" is not said when one year holds too much', () => {
  const half = (series) => growthOf(series, SLIDER).half;
  assert.equal(half({1900: 1, 1987: 51, 2020: 100}).isHalf, true);
  assert.equal(half({1900: 1, 1987: 54, 2020: 100}).isHalf, true);
  assert.equal(half({1900: 1, 1987: 56, 2020: 100}).isHalf, false);
  assert.deepEqual(half({2005: 3}), {year: 2005, by: 100, after: 0, isHalf: false, rounded: false}, 'a series of one year');
  assert.deepEqual(half({1900: 0, 2005: 3}), {year: 2005, by: 100, after: 0, isHalf: false, rounded: false});
  assert.equal(half({1900: 0, 1980: 5, 2020: 10}).rounded, true);
  assert.equal(half({1900: 0, 1981: 5, 2020: 10}).rounded, false);
});

test('a series that begins late has nothing before its first year', () => {
  const growth = growthOf({2005: 3, 2020: 4}, SLIDER);
  assert.deepEqual(growth.decades.map(({added}) => added), [...Array(10).fill(0), 3, 1, 0]);
  assert.ok(growth.band.upper.every(([, km2]) => km2 === 0));
  assert.match(curveSvg(growth, 1950, true), /class="dot" d="M39\.683,100\.000L/);
  close(growth.total - growth.at(1950), addedSince({2005: 3, 2020: 4}, 1950), 'Added since 1950');
});

test('the year under the finger is the nearest one to where the chart draws it', () => {
  const growth = growthOf(ALL.Tenerife, SLIDER);
  for (const width of [167, 304, 362]) {
    const apart = width / 126;
    for (const year of YEARS) {
      const drawn = width / 100 * Number(curveSvg(growth, year, false).match(/class="dot" d="M([\d.]+),/)[1]);
      for (const off of [-0.49, 0, 0.49]) assert.equal(yearAt(drawn + off * apart, width, SLIDER), year, `${year}, ${width} px`);
    }
    assert.deepEqual([-14, 0, width, width + 14].map((x) => yearAt(x, width, SLIDER)), [1900, 1900, 2026, 2026]);
  }
});

test('with nothing to draw there is no chart', () => {
  for (const nothing of [{}, undefined, null, {1900: 0, 2026: 0}, {1900: 0, 2026: 0.0049}]) {
    assert.equal(growthOf(nothing, SLIDER), null);
  }
  assert.ok(growthOf({1900: 0, 2026: 0.005}, SLIDER), 'the smallest area that does not print as 0');
});

test('the filled part is what the number counts: up to the year, or after it', () => {
  const growth = growthOf({1900: 10, 1990: 60, 2020: 100}, SLIDER);
  const filled = (since) => curveSvg(growth, 1990, since).match(/<path class="(until|since)" d="M([^Z"]*)Z/);
  const points = (d) => d.split('L').map((p) => p.split(',').map(Number));
  const [, state, before] = filled(false), [, added, later] = filled(true);
  assert.deepEqual([state, added], ['until', 'since']);
  assert.ok(points(before).every(([x]) => x <= 71.429));
  assert.ok(points(later).every(([x, y]) => x >= 71.428 && y <= 40));
});

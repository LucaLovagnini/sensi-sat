/**
 * Tests for the readout's arithmetic. `cd viewer && npm test`.
 *
 * Every fixture here is small enough that the expected number is worked out by hand
 * and written into the test. That is not fussiness: three ad-hoc scripts written
 * during this design were wrong before they were right — a window compared 891
 * pixels of grid against 900 of truth, "0.66 km² is the undated class" was assumed
 * and turned out to be 0.65 undated plus 0.01 of rounding, and a "whole cell" sum
 * added 11 pixels instead of 121. A harness has to be trusted before it is pointed
 * at real data.
 *
 * Each test is named for the failure it exists to catch.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

import {
  YEAR_OFFSET, UNDATED, NEAR_MAX_BLOCKS, FAR_ONLY_KINDS,
  regimeFor, blockSpan, budgetBlock, pixelAreaM2, rowAreas, areaHistogram, statsFromHistogram,
  intersects, islandsInView, sumStats, describe, emptyStats, addedSince, totalAt,
  isExtensive, CLASS_AREA_KEYS,
} from './count.js';
import {textsOf} from './text.js';

const WORDS = textsOf('en').where;

const close = (a, b, eps = 1e-9) =>
  assert.ok(Math.abs(a - b) <= eps, `${a} !== ${b} (within ${eps})`);

/* ------------------------------------------------------------- the regime */

test('a view the near path can afford is answered the near way', () => {
  assert.equal(regimeFor('year', 1), 'near');
  assert.equal(regimeFor('year', NEAR_MAX_BLOCKS), 'near');
});

test('one block over the budget switches regime, so the choice cannot drift', () => {
  // The failure: a silent switch to the wrong method. The boundary is the whole
  // point of the constant, so it is asserted rather than assumed.
  assert.equal(regimeFor('year', NEAR_MAX_BLOCKS + 1), 'far');
});

test('the cost is counted in BLOCKS, because that is what a COG is read in', () => {
  // A COG stores fixed tiles and a reader cannot fetch less than one. Measured on
  // the published mosaic, a 3.2 km view (82,364 px, 4 blocks) and a 12.6 km view
  // (1,317,818 px, 6 blocks) cost the same ~280 ms.
  const tile = {width: 1024, height: 1024};
  assert.equal(blockSpan({width: 10, height: 10}, tile), 1);
  assert.equal(blockSpan({width: 1024, height: 1024}, tile), 1);
  assert.equal(blockSpan({width: 1025, height: 1024}, tile), 2);
  assert.equal(blockSpan({width: 3000, height: 2000}, tile), 6);
});

test('panning at a fixed zoom cannot change which regime answers', () => {
  // THE defect this function exists for. Counting the blocks actually TOUCHED made
  // the answer depend on where the window happened to land: at ~25 km a window
  // spanning 2.8 x 1.95 blocks touches 6 aligned and 12 straddling, so nudging the
  // map south flipped the readout from "11,51 km² in view" to "34,72 km², Gran
  // Canaria" — the same picture answered two different ways, for a reason invisible
  // to the reader.
  const tile = {width: 1024, height: 1024};
  const size = {width: 2831, height: 1995};
  const spans = [0, 1, 500, 1023, 1024, 1500]
    .map((o) => blockSpan({left: o, top: o, ...size}, tile));
  assert.equal(new Set(spans).size, 1, 'blockSpan must not vary with position');
  assert.equal(spans[0], 3 * 2);
});

test('block counting follows the file\'s own tile size, not an assumed one', () => {
  // density-trend is written at 256 because it is 10-band pixel-interleaved, so a
  // 1024 tile would inflate 20 MB to read one epoch.
  const win = {width: 1024, height: 1024};
  assert.equal(blockSpan(win, {width: 1024, height: 1024}), 1);
  assert.equal(blockSpan(win, {width: 256, height: 256}), 16);
});

test('a file with finer pixels is counted for the same views, not for smaller ones', () => {
  // A view of 2,500 x 1,500 table pixels, on a file with those pixels and on one with
  // pixels half as wide, which holds the view in twice as many each way.
  const table = {pixel_deg: 1.0}, coarse = {width: 2500, height: 1500}, fine = {width: 5000, height: 3000};
  assert.deepEqual(budgetBlock(1024, 1.0, table), {width: 1024, height: 1024});
  assert.deepEqual(budgetBlock(1024, 0.5, table), {width: 2048, height: 2048});
  assert.equal(blockSpan(coarse, budgetBlock(1024, 1.0, table)), 6);
  assert.equal(blockSpan(fine, budgetBlock(1024, 0.5, table)), 6);
});

/* --------------------------------------------------------------- the area */

// 27, 28, 29 degN, for pixels one degree wide.
const TABLE = {lat0: 27.0, step: 1.0, pixel_deg: 1.0, values: [90, 80, 70]};

test('a sampled latitude reads its own value', () => {
  close(pixelAreaM2(TABLE, 27.0), 90);
  close(pixelAreaM2(TABLE, 28.0), 80);
  close(pixelAreaM2(TABLE, 29.0), 70);
});

test('between samples the table is interpolated, not rounded to a neighbour', () => {
  // Rounding to the nearest sample would step the area by a whole sample interval
  // at the midpoint — a discontinuity in a quantity that is smooth in reality.
  close(pixelAreaM2(TABLE, 27.25), 87.5);
  close(pixelAreaM2(TABLE, 28.75), 72.5);
});

test('outside the table the edge value is held, never extrapolated to nonsense', () => {
  close(pixelAreaM2(TABLE, 10), 90);
  close(pixelAreaM2(TABLE, 60), 70);
});

test('row areas are sampled at row CENTRES, not at the top edge', () => {
  // A half-pixel offset biases every row the same way, so the total still looks
  // reasonable and the error survives inspection. raster.row_areas_m2 uses
  // `arange(height) + 0.5`; this must match it exactly or the two disagree.
  const areas = rowAreas(TABLE, {north: 29.0, pixelDeg: 1.0, height: 2});
  close(areas[0], pixelAreaM2(TABLE, 28.5));
  close(areas[1], pixelAreaM2(TABLE, 27.5));
});

test('pixels half as wide as the table\'s cover a quarter of the ground each', () => {
  // The building layer has 5 m pixels beside a table made for 10 m ones. Taking the
  // table's area as it stands counts every building four times.
  const [wide] = rowAreas(TABLE, {north: 28.5, pixelDeg: 1.0, height: 1});         // centre 28.0
  const [narrow] = rowAreas(TABLE, {north: 28.25, pixelDeg: 0.5, height: 1});      // centre 28.0
  close(wide, 80);
  close(narrow, 20);
  // Four small pixels in two rows cover what one large one does. Not exactly 80: each
  // row has the area of its own latitude, 27.75 and 28.25, and they average out here.
  const rows = rowAreas(TABLE, {north: 28.5, pixelDeg: 0.5, height: 2});
  close(2 * rows[0] + 2 * rows[1], 80);
});

test('a table that does not say what size of pixel it is for is refused', () => {
  const {pixel_deg: _, ...unsized} = TABLE;
  assert.throws(() => rowAreas(unsized, {north: 28.5, pixelDeg: 1.0, height: 1}), /size of pixel/);
});

test('the module never works out a pixel area for itself', () => {
  // CLAUDE.md #2: a "10 m" pixel is ~88 m² at 28°N, not 100. The moment this file
  // computes its own areas there are two definitions of ground area in the project,
  // and the ~12 % error of counting-and-multiplying looks entirely plausible.
  const src = readFileSync(new URL('./count.js', import.meta.url), 'utf8');
  const code = src.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, '');   // strip the prose
  for (const forbidden of ['Math.cos', 'Math.PI', '8.983', '111', '1e5']) {
    assert.ok(!code.includes(forbidden), `count.js computes areas: found ${forbidden}`);
  }
});

/* ---------------------------------------------------------- the histogram */

//   value grid, 3 wide x 2 high      row area
//     0   1   1                        100 m²
//   255   1   0                        200 m²
const WINDOW = {values: Uint8Array.from([0, 1, 1, 255, 1, 0]),
                width: 3, height: 2, areas: Float64Array.from([100, 200])};
const HIST = areaHistogram(WINDOW.values, WINDOW);

test('a pixel contributes the area of the row it is in, not a nominal one', () => {
  close(HIST[0], 100 + 200);           // one zero in row 0, one in row 1
  close(HIST[1], 100 * 2 + 200);       // two ones in row 0, one in row 1
  close(HIST[UNDATED], 200);           // one in row 1
});

test('a window whose shape does not match its values is refused, not counted', () => {
  // The 891-versus-900 bug: an origin that lines up and a width that does not.
  // Counting it silently reports an error that is not there.
  assert.throws(() => areaHistogram(WINDOW.values, {...WINDOW, width: 2}), /window/);
  assert.throws(() => areaHistogram(WINDOW.values, {...WINDOW, areas: [100]}), /row areas/);
});

/* --------------------------------------------------------- across the years */

const YEARS = [1900, 1901, 1902];
const YEAR_STATS = statsFromHistogram(HIST, {kind: 'year', years: YEARS});

test('the year series is cumulative — the map shows everything built BY a year', () => {
  // value 1 is 1900 (stored = year - 1899). 400 m² of it, and nothing later.
  close(YEAR_STATS.extent_by_year['1900'], 0.0004);
  close(YEAR_STATS.extent_by_year['1901'], 0.0004);
  close(YEAR_STATS.extent_by_year['1902'], 0.0004);
});

test('undated ground is in the footprint and in no year bin at all', () => {
  // A pixel with no year cannot be placed in a period, which is also why the
  // "appeared since" view refuses to draw it. 0.0006 = 0.0004 dated + 0.0002 undated.
  close(YEAR_STATS.undated_km2, 0.0002);
  close(YEAR_STATS.footprint_km2, 0.0006);
  for (const v of Object.values(YEAR_STATS.extent_by_year)) {
    assert.ok(v <= YEAR_STATS.footprint_km2 - YEAR_STATS.undated_km2 + 1e-12);
  }
});

test('"added since X" is a subtraction of two cumulative totals, in either regime', () => {
  const hist = new Float64Array(256);
  hist[1990 - YEAR_OFFSET] = 1e6;        // 1 km² built in 1990
  hist[2000 - YEAR_OFFSET] = 3e6;        // 3 km² built in 2000
  const s = statsFromHistogram(hist, {kind: 'year', years: [1989, 1990, 1999, 2000]});
  close(s.extent_by_year['1989'], 0);
  close(s.extent_by_year['1990'], 1);
  close(s.extent_by_year['1999'], 1);
  close(s.extent_by_year['2000'], 4);
  close(s.extent_by_year['2000'] - s.extent_by_year['1990'], 3);   // added since 1990
});

test('years the build did not publish are not invented', () => {
  // The two regimes are compared key by key, so the near path emits the published
  // keys rather than a range of its own choosing.
  assert.deepEqual(Object.keys(YEAR_STATS.extent_by_year), ['1900', '1901', '1902']);
});

test('epochs accumulate the same way, and the last one is the footprint', () => {
  const hist = new Float64Array(256);
  hist[1] = 2e6; hist[3] = 1e6;          // epoch 1 baseline, epoch 3 growth
  const s = statsFromHistogram(hist, {kind: 'epoch', epochs: [1, 2, 3]});
  close(s.extent_by_epoch['1'], 2);
  close(s.extent_by_epoch['2'], 2);
  close(s.extent_by_epoch['3'], 3);
  close(s.footprint_km2, 3);
});

/* -------------------------------------------------- the non-year layers */

test('a percentage layer is weighted by its value, never counted as whole pixels', () => {
  // density-current stores how much of each pixel is sealed. Counting a 30 %-sealed
  // pixel as sealed ground overstates it by more than threefold.
  const hist = new Float64Array(256);
  hist[30] = 1e6;                         // 1 km² of ground, 30 % sealed
  hist[100] = 2e6;                        // 2 km² of ground, fully sealed
  close(statsFromHistogram(hist, {kind: 'percent'}).sealed_km2, 0.3 + 2);
});

test('a binary layer counts every non-zero class once', () => {
  const hist = new Float64Array(256);
  hist[0] = 9e6; hist[1] = 1e6; hist[2] = 1e6;
  close(statsFromHistogram(hist, {kind: 'binary'}).area_km2, 2);
});

test('a layer with no near path says so rather than guessing', () => {
  assert.throws(() => statsFromHistogram(new Float64Array(256), {kind: 'trend'}),
                /no near path/);
});

/* ------------------------------------------------------------ open sea */

test('open sea reads 0 km², which is an answer and not a missing value', () => {
  // The requirement, literally: "If no buildings are shown, it should show 0 km²."
  const s = emptyStats('year', {years: [1900, 2020]});
  close(s.extent_by_year['2020'], 0);
  close(s.footprint_km2, 0);
  close(s.undated_km2, 0);
  for (const v of Object.values(s.extent_by_year)) assert.ok(Number.isFinite(v));
});

test('open sea reads 0 km² on the two far-only layers too, in their own shape', () => {
  // They used to get {} and the readout went blank, while every other layer said
  // 0 km². The trend has a surface per epoch; the change layer gain and loss per
  // period — the same keys the readout looks up in a real answer.
  const trend = emptyStats('trend', {epochs: [1975, 2020]});
  assert.deepEqual(trend, {surface_km2: {1975: 0, 2020: 0}});
  const change = emptyStats('change', {periods: ['2018-2021', '2021-2024']});
  assert.deepEqual(change.change_km2['2021-2024'], {new_cover_km2: 0, loss_of_cover_km2: 0});
  assert.deepEqual(Object.keys(change.change_km2), ['2018-2021', '2021-2024']);
});

test('a view over open water names no island, and says so', () => {
  const islands = {Tenerife: {bbox: [-16.95, 27.95, -16.05, 28.65]}};
  assert.deepEqual(islandsInView([-20, 30, -19, 31], islands), []);
  assert.equal(describe('far', [], 8, WORDS), 'no island in view');
});

/* --------------------------------------------------- which islands are in view */

const ISLANDS = {
  'El Hierro':    {bbox: [-18.20, 27.60, -17.85, 27.90]},
  'La Palma':     {bbox: [-18.05, 28.40, -17.70, 28.90]},
  'Tenerife':     {bbox: [-16.95, 27.95, -16.05, 28.65]},
  'Gran Canaria': {bbox: [-15.90, 27.68, -15.30, 28.25]},
};

test('touching along an edge is not overlapping', () => {
  assert.equal(intersects([0, 0, 1, 1], [1, 0, 2, 1]), false);
  assert.equal(intersects([0, 0, 1, 1], [0.999, 0, 2, 1]), true);
});

test('the islands in view come back west to east, as the map reads', () => {
  const all = islandsInView([-19, 27, -15, 29], ISLANDS);
  assert.deepEqual(all, ['El Hierro', 'La Palma', 'Tenerife', 'Gran Canaria']);
});

test('an island the view only partly covers still counts — and that is the cost', () => {
  // Half of Tenerife on screen still returns Tenerife, whose published figure covers
  // all of it. That is why the far caption names the island instead of saying
  // "in view": the claim would be false and nobody could tell by looking.
  assert.deepEqual(islandsInView([-16.5, 28.0, -16.0, 28.3], ISLANDS), ['Tenerife']);
});

/* ---------------------------------------------------------------- summing */

test('percentages are left out of a sum rather than averaged', () => {
  // A share of one island is not a share of two. A footprint-weighted mean of eight
  // shares lands 0.01 from the published figure — nearly right, which is worse than
  // absent because nothing downstream can tell.
  const out = sumStats([
    {footprint_km2: 1, dated_share_pct: 96.3, low_confidence_share_pct: 4.5},
    {footprint_km2: 3, dated_share_pct: 88.1, low_confidence_share_pct: 9.5},
  ]);
  close(out.footprint_km2, 4);
  assert.ok(!('dated_share_pct' in out));
  assert.ok(!('low_confidence_share_pct' in out));
});

test('a per-year series is summed year by year, not concatenated', () => {
  const out = sumStats([
    {extent_by_year: {1900: 1, 1901: 2}},
    {extent_by_year: {1900: 10, 1901: 20}},
  ]);
  assert.deepEqual(out.extent_by_year, {1900: 11, 1901: 22});
});

test('the change layer keeps gain and loss apart inside each period', () => {
  // Four numbers per period, not one. Collapsing them loses the only thing this
  // layer exists to show.
  const out = sumStats([
    {change_km2: {'2018-2021': {new_cover_km2: 1, loss_of_cover_km2: 0.5}}},
    {change_km2: {'2018-2021': {new_cover_km2: 2, loss_of_cover_km2: 0.25}}},
  ]);
  assert.deepEqual(out.change_km2, {'2018-2021': {new_cover_km2: 3, loss_of_cover_km2: 0.75}});
});

test('labels and flags pass through, because they are the same on every island', () => {
  const out = sumStats([
    {epoch_labels: {1: '2016-07'}, greenhouse_masked: true, epochs: [1975, 1980]},
    {epoch_labels: {1: '2016-07'}, greenhouse_masked: true, epochs: [1975, 1980]},
  ]);
  assert.deepEqual(out.epoch_labels, {1: '2016-07'});
  assert.equal(out.greenhouse_masked, true);
  assert.deepEqual(out.epochs, [1975, 1980]);
});

test('an island missing a key does not drag the sum to nothing', () => {
  // covered-agriculture has no figure on an island with no greenhouses; the sum is
  // over the islands that have one.
  close(sumStats([{area_km2: 5}, {survey_year: 2022}]).area_km2, 5);
});

test('a calendar year is never added: eight surveys read as the span they cover', () => {
  // Issue #29. Every number used to be summed, and a year is a number, so the
  // greenhouse layer at archipelago zoom said "surveyed 16187" — 2022 + 2025 + 2024
  // + 2023 + 2025 + 2022 + 2025 + 2021 — and two islands said "surveyed 4044".
  const years = [2022, 2025, 2024, 2023, 2025, 2022, 2025, 2021];
  const out = sumStats(years.map((y, i) => ({area_km2: i + 1, survey_year: y})));
  assert.equal(out.survey_year, '2021–2025');
  close(out.area_km2, 36);
  assert.equal(sumStats([{survey_year: 2023}, {survey_year: 2022}]).survey_year, '2022–2023');
  assert.equal(sumStats([{survey_year: 2022}, {survey_year: 2022}]).survey_year, 2022,
               'an agreed year must stay a year, not become 2022–2022');
});

test('a count that differs by island is left out, not added and not taken from one island', () => {
  // Per-island municipality counts overlap (a municipality spanning two islands is
  // counted on both), so their sum, 90, was more than the 88 the cadastre lists.
  // No single value describes the islands together, so none is published.
  const out = sumStats([{municipalities: 3, epochs: 20}, {municipalities: 31, epochs: 20}]);
  assert.ok(!('municipalities' in out), `municipalities = ${out.municipalities}`);
  assert.equal(out.epochs, 20, 'a count every island agrees on passes through');
});

test('islands that share a period add up, rather than the first island winning', () => {
  // The Python twin summed one level deep and kept the first island's period dicts,
  // so index.json published El Hierro's change as the archipelago's. The rule is the
  // same here and is pinned at the depth the real data has.
  const out = sumStats([
    {change_km2: {'2018-2021': {new_cover_km2: 0.0526, loss_of_cover_km2: 0}}},
    {change_km2: {'2018-2021': {new_cover_km2: 0.5283, loss_of_cover_km2: 0.0967}}},
  ]);
  close(out.change_km2['2018-2021'].new_cover_km2, 0.5809);
  close(out.change_km2['2018-2021'].loss_of_cover_km2, 0.0967);
});

test('the class areas are summed although their names carry no unit', () => {
  // "pre-2016, undated" and "dated by the source" are km² of a provenance class,
  // named after the class (sensisat/encoding.py PROVENANCE). The readout reads the
  // first as era-a's undated ground.
  for (const key of CLASS_AREA_KEYS) assert.ok(isExtensive(key), key);
  const out = sumStats([{'pre-2016, undated': 1.5, 'dated by the source': 2},
                        {'pre-2016, undated': 0.5, 'dated by the source': 1}]);
  close(out['pre-2016, undated'], 2);
  close(out['dated by the source'], 3);
  for (const key of ['survey_year', 'municipalities', 'epochs', 'caveat']) {
    assert.ok(!isExtensive(key), `${key} is not an amount`);
  }
});

/* --------------------------------------------------------------- captions */

test('the caption says what was counted, and the two regimes say different things', () => {
  assert.equal(describe('near', ['Tenerife'], 8, WORDS), 'in view');
  assert.equal(describe('far', ['Tenerife'], 8, WORDS), 'Tenerife');
  assert.equal(describe('far', ['Tenerife', 'Gran Canaria'], 8, WORDS), 'Tenerife and Gran Canaria');
  assert.equal(describe('far', ['A', 'B', 'C'], 8, WORDS), 'A, B and C');
  assert.equal(describe('far', ['A', 'B', 'C', 'D'], 8, WORDS), '4 islands');
  assert.equal(describe('far', Array(8).fill('x'), 8, WORDS), 'all eight islands');
});

/* ------------------------------------------------------- added since a year */

test('"added since" subtracts two cumulative totals, identically in both regimes', () => {
  // The map in this mode draws only what appeared after the chosen year. A readout
  // still showing the running total describes a different picture from the one on
  // screen — which is the whole thing this panel exists to stop.
  const series = {1900: 1, 1950: 4, 1990: 9, 2026: 10};
  close(addedSince(series, 1900), 9);
  close(addedSince(series, 1950), 6);
  close(addedSince(series, 1990), 1);
  close(addedSince(series, 2026), 0);
});

test('a year the series does not list carries the last total forward', () => {
  // Between two listed years the running total has not moved, so a year that falls
  // in a gap reads the total of the year before it — never NaN.
  const series = {1900: 1, 1950: 4, 2026: 10};
  close(addedSince(series, 1949), 9);
  close(addedSince(series, 1951), 6);
});

test('"all islands" takes its count from the catalogue', () => {
  assert.equal(describe('far', ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'], 8, WORDS), 'all eight islands');
  assert.equal(describe('far', Array(7).fill('x'), 7, WORDS), 'all seven islands');
});

test('before the first year of a series there was nothing, and after the last nothing is added', () => {
  // An island's series begins with its oldest dated pixel (sensisat/layers.py), without a 0 in
  // front of it. All of them begin in 1900 today, where the slider does.
  const series = {2005: 3, 2020: 10};
  assert.deepEqual([1900, 2004, 2005, 2019, 2020, 2500].map((year) => totalAt(series, year)), [0, 0, 3, 3, 10, 10]);
  close(addedSince(series, 1900), 10);
  close(addedSince(series, 2005), 7);
  close(addedSince(series, 2500), 0);
  assert.equal(totalAt({}, 2000), undefined);
  assert.equal(totalAt(undefined, 2000), undefined);
});

test('an empty series is 0, not NaN — open sea is in this mode too', () => {
  close(addedSince({}, 1990), 0);
  close(addedSince(undefined, 1990), 0);
});

test('the result is never negative, however the arithmetic rounds', () => {
  assert.ok(addedSince({1990: 0.1 + 0.2, 2026: 0.3}, 1990) >= 0);
});

/* ------------------------------------------- summing series of unequal length */

test('a running total carries forward when an island stops recording', () => {
  // A published per-island series ends at that island's last recorded
  // construction: Fuerteventura and La Gomera stop at 2025, La Graciosa at 2023.
  // Adding only the islands that HAVE a 2026 entry dropped the rest, and the
  // archipelago read 93.87 km² at 2026 against 102.96 at 2025.
  const out = sumStats([
    {extent_by_year: {2024: 1, 2025: 2, 2026: 3}},
    {extent_by_year: {2024: 10, 2025: 20}},
    {extent_by_year: {2024: 100}},
  ]);
  assert.deepEqual(out.extent_by_year, {2024: 111, 2025: 122, 2026: 123});
});

test('a summed running total can never decrease', () => {
  // The invariant that catches this class of bug without anyone having to notice
  // that the series are of different lengths.
  const out = sumStats([
    {extent_by_year: {1900: 1, 2026: 9}},
    {extent_by_year: {1900: 5, 2010: 40}},
    {extent_by_year: {1950: 2}},
  ]).extent_by_year;
  const years = Object.keys(out).map(Number).sort((a, b) => a - b);
  for (let i = 1; i < years.length; i++) {
    assert.ok(out[years[i]] >= out[years[i - 1]],
              `${years[i - 1]} -> ${years[i]}: ${out[years[i - 1]]} -> ${out[years[i]]}`);
  }
});

test('an island contributes nothing before its series begins', () => {
  // Carrying forward must not run backwards: an island with no entry until 1950
  // had no recorded buildings in 1900, which is not the same as "unknown".
  const out = sumStats([{extent_by_year: {1900: 5, 1950: 5}},
                        {extent_by_year: {1950: 2}}]).extent_by_year;
  close(out['1900'], 5);
  close(out['1950'], 7);
});

test('a per-period series is NOT carried forward', () => {
  // change_km2 holds what happened DURING each period. Carrying it forward would
  // invent a repeat of the previous period's construction.
  const out = sumStats([
    {change_km2: {'2018-2021': {new_cover_km2: 1}}},
    {change_km2: {'2021-2024': {new_cover_km2: 2}}},
  ]);
  assert.deepEqual(out.change_km2,
                   {'2018-2021': {new_cover_km2: 1}, '2021-2024': {new_cover_km2: 2}});
});

/* ------------------------------------------------ era-b, and decision 13 */

test('"since" in era-b starts at epoch 2, because epoch 1 is stock and not growth', () => {
  // WSF Tracker opens in July 2016 and its epoch 1 is everything ALREADY STANDING
  // then. Only epochs 2 onward are construction. So "added since epoch 1" is the
  // increments after the baseline — 1.00 + 1.50 + 0.50 = 3.00 here — and not the
  // 33.00 km² standing at the end, which is 30.00 of 2016 stock plus 3.00 of growth.
  //
  // This differs from the year layers by an order of magnitude, which is why it gets
  // its own test: era-a's series opens in 1985 with almost nothing, so mistaking its
  // first value for growth barely moves the number. Era-b's first value is nearly
  // the whole layer.
  const eraB = {1: 30.0, 2: 31.0, 3: 32.5, 4: 33.0};
  close(addedSince(eraB, 1, {stock: true}), 3.0);
  assert.notEqual(addedSince(eraB, 1, {stock: true}), eraB[4]);

  // A `from` below the series still subtracts the baseline rather than returning the
  // whole stock. app.js clamps to epoch 1 before it ever gets here (toEpoch, pinned
  // in app.test.js); this is the second half of the same defence, in the one place
  // that can be run.
  close(addedSince(eraB, 0, {stock: true}), 3.0);
  close(addedSince(eraB, -5, {stock: true}), 3.0);

  // Later positions subtract later baselines, and the last epoch adds nothing.
  close(addedSince(eraB, 2, {stock: true}), 2.0);
  close(addedSince(eraB, 4, {stock: true}), 0.0);
});

test('a summed scope carries one era, never era-a and era-b added together', () => {
  // Decision 13: the two settlement layers SHARE the 2016 baseline. Era-b's epoch 1
  // is era-a's 2015 total measured again by a different instrument, so adding their
  // extents counts most of the archipelago twice.
  //
  // Nothing can do it today — sumStats is called once, over the islands of one
  // catalogue entry, and the eras are separate entries (pinned in app.test.js). This
  // is the behavioural half: whatever a scope holds, two cumulative time series in
  // one object is the signature of two layers having met.
  const eraB = [
    {extent_by_epoch: {1: 20.0, 2: 21.0}, footprint_km2: 21.0},
    {extent_by_epoch: {1: 10.0, 2: 12.0}, footprint_km2: 12.0},
  ];
  const summed = sumStats(eraB);
  close(summed.extent_by_epoch['1'], 30.0);
  close(summed.extent_by_epoch['2'], 33.0);
  assert.ok(!('extent_by_year' in summed),
            'a scope carrying both series means two layers were summed into one');

  // What it would cost, so the guard is not an article of faith: era-a's 2015 total
  // is the same 30.00 km² of ground as era-b's epoch 1, and a reader adding the two
  // headline figures is told 63.00 km² where 33.00 stands.
  const mixed = sumStats([...eraB, {extent_by_year: {2015: 30.0}}]);
  assert.ok('extent_by_year' in mixed && 'extent_by_epoch' in mixed);
  close(mixed.extent_by_epoch['2'] + mixed.extent_by_year['2015'], 63.0);
  close(mixed.extent_by_epoch['2'], 33.0);
});

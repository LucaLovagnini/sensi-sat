/**
 * The chart of the area on screen: its growth curve, its decades, and when half was built.
 *
 * It counts nothing. Its one input is `extent_by_year`, the series the number on screen is
 * read from, whether count.js counted the view or added up whole islands, and every value
 * is taken with the same `totalAt`. So the curve at the chosen year IS the number.
 *
 * ## Why the oldest part is a band and not a line
 *
 * The cadastre wrote many old dates as round years (1950, 1960, 1970...). Drawn year by
 * year, the curve would be flat for nine years and then jump, ten times over, and each jump
 * would look like a building boom. A smooth line through the decades would hide that, but
 * then the number of 1955 would not be on the line.
 *
 * So between two round years the chart shows where the real curve can be. A building written
 * down as 1960 may be a little older or younger. The lower edge joins the totals just BEFORE
 * each round year, the upper edge the totals just AFTER it. Every yearly total lies between
 * the two, neither edge jumps, and the band is as thick as the years are uncertain.
 *
 * No DOM here, like count.js, so `node --test` can check all of it.
 */
import {totalAt} from './count.js';

/** The smallest area that prints as something else than 0 (number.js). */
const VISIBLE_KM2 = 0.005;

/**
 * How many decimals the table of the decades has, the same in all its rows. The number on
 * screen has two at most. Less than 1 km² split into decades needs a third: in a village most
 * rows would say 0.01.
 */
export const decimalsFor = (total) => (total < 1 ? 3 : 2);

/** Under this share, "half" is not what a reader would call it. */
const NEARLY_HALF = 0.45;

/**
 * A string pulled tight over the points (`side` 1) or under them (-1), from the first to the
 * last: straight where it can be, and never on the wrong side of a point.
 */
function taut(points, side) {
  const out = [];
  for (const [x, y] of points) {
    for (;;) {
      const [[x1, y1], [x2, y2]] = out.length > 1 ? out.slice(-2) : [[], []];
      if (out.length < 2 || side * ((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) < 0) break;
      out.pop();
    }
    out.push([x, y]);
  }
  return out;
}

/**
 * What the chart shows for one series, or null when there is nothing to draw: no building
 * in view, or so little that the number itself says 0.
 *
 * `from` and `to` are the years of the slider. A series can end earlier, because it ends with
 * the last building recorded: the total then stays as it is, as in the number.
 */
export function growthOf(series, {from, to, roundYears}) {
  const at = (year) => totalAt(series, year);
  const total = at(to);
  if (!(total >= VISIBLE_KM2)) return null;

  const round = [...roundYears].sort((a, b) => a - b);
  const roundUntil = round[round.length - 1];
  // Both edges end on the line, one year after the last round one.
  const end = Math.min(roundUntil + 1, to);
  const edge = (side) => round.slice(1).flatMap((next, i) => {
    const start = round[i];
    // The first round year also stands for everything older, so nothing comes before it.
    const corner = (year) => [year, side > 0 || year === from ? at(year) : at(year - 1)];
    const between = Array.from({length: next - start - 1}, (_, k) => [start + 1 + k, at(start + 1 + k)]);
    return taut([corner(start), ...between, corner(next)], side).slice(i ? 1 : 0);
  });

  return {
    from, to, total, at, roundUntil,
    band: {upper: edge(1), lower: [...edge(-1), [end, at(end)]]},
    line: Array.from({length: to - roundUntil + 1}, (_, i) => [roundUntil + i, at(roundUntil + i)]),
    decades: decadesOf(at, {from, to, roundUntil}),
    half: halfOf(at, {from, to, total, roundUntil}),
  };
}

/**
 * New footprint per decade: 1901 to 1910, and so on. Each is the total at its last year less
 * the total at the end of the decade before, which is what the slider gives too, and how much
 * the curve rises between two of its marks. The buildings of 1900 are in none: that year
 * stands for "1900 or earlier".
 */
function decadesOf(at, {from, to, roundUntil}) {
  const out = [];
  for (let before = from; before < to; before += 10) {
    const last = Math.min(before + 10, to);
    out.push({from: before + 1, to: last, added: Math.max(0, at(last) - at(before)), total: at(last),
              rounded: last <= roundUntil, unfinished: last < before + 10});
  }
  return out;
}

/**
 * The first year by which half of the total stood, with the share built after it.
 *
 * One year can hold very much, a round year above all. Then the share after it is far from
 * half, `isHalf` is false, and the text gives the share built BY that year instead.
 */
function halfOf(at, {from, to, total, roundUntil}) {
  let year = from;
  while (year < to && at(year) < total / 2) year += 1;
  const by = at(year) / total;
  return {year, by: 100 * by, after: 100 * (1 - by), isHalf: 1 - by >= NEARLY_HALF, rounded: year <= roundUntil};
}

/**
 * What the SVG of the page holds. Its box is 100 by 100 (index.html), and style.css stretches
 * it to the panel.
 *
 * The chosen year has a line and a dot. In "State at year" the area up to it is filled, and
 * the number is the height of the dot. In "Added since" what came after it is filled, and the
 * number is the height from the dot to the end of the curve.
 */
export function curveSvg({from, to, total, at, band, line}, year, since) {
  const point = ([y, km2]) => {
    const across = 100 * (y - from) / (to - from), down = 100 - 100 * km2 / total;
    return `${across.toFixed(3)},${down.toFixed(3)}`;
  };
  const path = (points) => `M${points.map(point).join('L')}`;
  const top = [...band.upper, ...line.slice(1)];
  const now = [year, at(year)];
  const area = since
    ? [now, ...top.filter(([y]) => y > year), [to, now[1]]]
    : [[from, 0], ...top.filter(([y]) => y < year), now, [year, 0]];
  return `<path class="${since ? 'since' : 'until'}" d="${path(area)}Z"/>`
    + `<path class="band" d="${path([...band.upper, ...[...band.lower].reverse()])}Z"/>`
    + `<path class="line" d="${path(line)}"/>`
    + `<path class="year" d="${path([[year, 0], [year, total]])}"/>`
    // A line of no length with round ends: a dot that stays round in a stretched box.
    + `<path class="dot" d="${path([now, now])}"/>`;
}

/**
 * The year under a finger or the mouse, `x` from the left end of the chart: the nearest one, and
 * past an end the year of that end. The other way round of where curveSvg draws a year.
 */
export function yearAt(x, width, {from, to}) {
  return from + Math.round((to - from) * Math.min(1, Math.max(0, x / width)));
}

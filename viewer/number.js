/**
 * Numbers as the page's language writes them.
 *
 * Raw JavaScript prints 2.343 and 7344.65, which is the English convention. Spain
 * reads "2.343 km²" as two thousand, so a number has to follow a stated language.
 *
 * That language is the page's own (`<html lang>`), never the browser's settings. The
 * numbers used to follow `navigator.languages`, so a Spanish browser put "2,34" in the
 * middle of English sentences. The words around a number are what tell the reader how
 * to read it. The language must also be passed, not left out: measured in Chrome with
 * navigator.language = "es-ES", `Intl.NumberFormat(undefined)` resolved to en-US.
 *
 * Two decimals at most. These are square kilometres of an island, so a third decimal
 * is 1000 m² of precision nobody is reading. The one consequence worth knowing: an area
 * smaller than 0.005 km² would print as 0 beside pixels the map draws: a change, or a
 * village in 1900. So whoever prints an area uses `signedChange` (change.js), which says
 * "under 0.01" for it and keeps 0 for nothing at all.
 */

/**
 * What separates thousands, where the language's own rule in the browser is not ours.
 * Browsers put a point in Spanish numbers. The RAE asks for a space, and a point is
 * exactly what an English reader takes for a decimal, so it is a narrow space that does
 * not break across lines (U+202F). Four-digit numbers have no separator in Spanish.
 */
const THOUSANDS = {es: '\u202f'};

/** What stands between two years. The RAE writes a hyphen where English has a dash. */
const RANGE = {es: '-'};

/** A function that writes a period, "2021–2024", as this language does. */
export const rangeFormat = (language) => (period) =>
  String(period ?? '').replace(/[-–]/, RANGE[language] ?? '–');

/**
 * A function that writes a number in this language; "—" for a number we do not have.
 * With `decimals` it always writes that many, for a column whose decimal points line up.
 */
export function numberFormat(language, decimals) {
  const format = new Intl.NumberFormat(language,
    {minimumFractionDigits: decimals ?? 0, maximumFractionDigits: decimals ?? 2});
  const nothing = 0.5 * 10 ** -(decimals ?? 2);
  const thousands = THOUSANDS[language];
  return (n) => {
    if (n == null || !isFinite(n)) return '—';
    // Anything that rounds to nothing is a plain 0: "-0" would read as a loss.
    return format.formatToParts(Math.abs(n) < nothing ? 0 : n)
      .map(({type, value}) => (type === 'group' && thousands ? thousands : value)).join('');
  };
}

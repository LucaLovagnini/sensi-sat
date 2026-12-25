/**
 * The change layer (`loss-events`): which period is on the map, and in what colours.
 *
 * Its file holds one band per period — a band is one of the images stacked in a
 * raster file — in the order the published index lists them (`stats.periods`). The
 * viewer used to ask for the first band whatever the reader wanted, so the loss of
 * Todoque, which is in the second, never appeared (issue #64).
 *
 * No DOM and no OpenLayers here, like count.js, so `node --test` can check that each
 * period draws its own band.
 */

/** Transparent: a pixel the map does not draw. */
const NONE = [0, 0, 0, 0];

/**
 * The classes the map draws, with the colour of each. The codes mirror CHANGE_CLASSES in
 * sensisat/datasets/copernicus.py; the shader and the legend both read this one list,
 * and a test checks that each code has its words (`changeClasses` in text.en.js), so a
 * colour cannot be drawn without being named.
 *
 * The two density classes had almost the colours of new and lost cover (denser and
 * new could not be told apart at all with red-weak sight), so they have their own:
 * deep blue and amber, against light blue and red.
 *
 * Class 0 is left out on purpose. The producer's 0 is "not built up at either date",
 * but the build also writes 0 for sea and for ground the producer could not map, so
 * the map has no single word for it and draws nothing.
 */
export const CHANGE_CLASSES = [
  {code: 1, colour: [90, 200, 255, 1]},
  {code: 2, colour: [255, 70, 70, 1]},
  {code: 11, colour: [45, 75, 190, 1]},
  {code: 12, colour: [255, 185, 40, 1]},
  // Half-transparent, so an aerial photograph shows through it. `swatch` is the same
  // colour as it comes out over the light basemap: on the dark panel the transparent
  // one would look like nothing the map draws.
  {code: 10, colour: [110, 130, 150, 0.35],
   swatch: [195, 201, 206, 1]},
];

/**
 * The published periods of a catalogue entry, oldest first, as the build wrote them.
 * The islands are asked when the layer has none of its own, which is the case when
 * the catalogue came from the STAC walk instead of index.json.
 */
export function periodsOf(entry) {
  return entry?.stats?.periods
    ?? Object.values(entry?.islands ?? {})[0]?.stats?.periods ?? [];
}

/** The band holding a period: its position in the list, counted from 1. */
export function bandOf(periods, period) {
  return Math.max(0, periods.indexOf(period)) + 1;
}

/** "2021–2024": a published period as it is shown, with a dash that reads as "to". */
export const periodLabel = (period) => String(period ?? '').replace('-', '–');

/**
 * The colour expression over every period's band, choosing one by the style variable
 * `band`.
 *
 * All bands are read together, so switching period changes one number on the
 * graphics card and fetches nothing. That is what keeps the picture and the words in
 * step: with a new read per period, the new legend and readout would sit beside the
 * old picture until the file answered. It costs no extra download, because the file
 * stores the bands side by side inside each block.
 */
export function changeColour(bandCount) {
  const classes = (band) => ['case',
    ...CHANGE_CLASSES.flatMap(({code, colour}) => [['==', ['band', band], code], colour]),
    NONE];
  const bands = Array.from({length: bandCount}, (_, i) => i + 1);
  return ['case', ...bands.flatMap((b) => [['==', ['var', 'band'], b], classes(b)]), NONE];
}

/**
 * An amount gained or lost, with its sign: "+0.05", "−0.07", or a plain "0".
 *
 * `format` rounds to hundredths of a square kilometre. An amount too small to survive
 * that must not print as nothing, because the map does draw it (La Palma gained a
 * dozen pixels in the first period, and read "+0"), so it reads "under" the smallest
 * amount that would print. `under` says that in the page's language, and `smallest` is that
 * amount where `format` does not round to hundredths.
 */
export function signedChange(sign, km2, format, under, smallest = 0.01) {
  if (!(km2 > 0)) return format(km2);
  return km2 < smallest / 2 ? under(format(smallest)) : sign + format(km2);
}

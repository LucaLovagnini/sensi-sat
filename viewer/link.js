/**
 * The link to a view: what the address says after its "#", written and read.
 *
 *   #layer=buildings-dated&year=1990&lat=28.1235&lon=-15.4363&zoom=13.5&basemap=pnoa
 *
 * People keep and cite these links, so what is here is a promise: a name, once published,
 * never changes its meaning and is never used for something else. docs/viewer.md §11 lists
 * them and gives the reasons. The links in link.test.js must open the same view for ever.
 *
 * Nothing read here reaches the page as it came. A layer, a basemap or a period must be one of
 * ours, and a number is read as a number. What cannot be read is left out, and `readable`
 * says so, because the view is then not the one that somebody meant.
 */

const has = (table, key) => Object.prototype.hasOwnProperty.call(table, key);

/** Every year the slider of a layer can stand on. None for a layer without a slider. */
function yearsOf({kind, min, max, epochs}) {
  if (kind === 'trend') return epochs;
  const step = {year: 1, epoch: 0.5}[kind], years = [];
  if (step) for (let year = min; year <= max; year += step) years.push(year);
  return years;
}

const JANUARY = 1, JULY = 7;
/** Half-years as the layer names them: 2019 is 2019-01, and 2019.5 is 2019-07. */
const yearText = (kind, year) => (kind === 'epoch'
  ? `${Math.floor(year)}-${String(year % 1 ? JULY : JANUARY).padStart(2, 0)}` : `${year}`);

function readYear(text) {
  const parts = /^(\d{4})(?:-(01|07))?$/.exec(text);
  return parts && Number(parts[1]) + (Number(parts[2]) === JULY ? 0.5 : 0);
}

/* ------------------------------------------------------------------- the place */

/**
 * The middle of the map, in degrees, and the zoom, as a link gives them.
 *
 * Two decimals of zoom, and as many of a degree as one pixel of the screen needs: 2 or 3 with
 * the archipelago in view (about 1 km, or 100 m), 4 or 5 in a town, 6 at the closest zoom (about 10 cm). More
 * would say that the place is known better than it was seen.
 *
 * At zoom 0 a pixel of the screen is 360 / 256 degrees wide, and at each further zoom half of
 * that: the same zoom as on other web maps.
 */
export function placeText({lat, lon, zoom}) {
  const near = Number(zoom.toFixed(2));
  const decimals = Math.max(0, Math.ceil(-Math.log10(360 / 256 / 2 ** near)));
  return `lat=${lat.toFixed(decimals)}&lon=${lon.toFixed(decimals)}&zoom=${near}`;
}

const DECIMAL = /^-?\d{1,3}(\.\d+)?$/;

/** The numbers of a place, or null unless all three are there and on the Earth. */
function readPlace(given) {
  const [lat, lon, zoom] = ['lat', 'lon', 'zoom'].map((name) => {
    const text = given.get(name);
    return DECIMAL.test(text ?? '') ? Number(text) : NaN;
  });
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && zoom >= 0 ? {lat, lon, zoom} : null;
}

/* -------------------------------------------------------------------- the link */

/**
 * The backgrounds that are gone, each with the one that its links open now: the closest. A name
 * stays here for good, and is never given to another background. "Satellite" showed the same
 * photographs as "Aerial" (docs/viewer.md §12).
 */
const GONE = {satellite: 'pnoa'};

/**
 * The link to a view, without the "#". `place` is a placeText, or null for the whole
 * archipelago, which every screen then fits to its own size.
 *
 * It always names the layer and the year, also when they are those the map opens on. The map
 * opens on the newest year, which moves with the data: a link that left it out would show
 * another number after the next update.
 */
export function writeLink({layer, kind, mode, year, period, place, basemap}) {
  const timed = ['year', 'epoch', 'trend'].includes(kind);
  return [
    `layer=${layer}`,
    timed && `${mode === 'since' ? 'since' : 'year'}=${yearText(kind, year)}`,
    kind === 'change' && period && `period=${period}`,
    place,
    // Last, because a full stop or a bracket after a link in a text is often taken for a part
    // of it, and here it does the least harm.
    `basemap=${basemap}`,
  ].filter(Boolean).join('&');
}

/**
 * What a link asks for: {layer, year, since, period, place, basemap, readable}. What it does
 * not say, or says wrong, is undefined, and the map then does what it does without a link.
 * `layer` and `basemap` are always there.
 *
 * `layers` and `basemaps` are the tables of app.js, of what is published; the first of each is
 * the one the map opens on. `periodsOf` gives the periods of a layer.
 */
export function readLink(hash, {layers, basemaps, periodsOf, maxZoom}) {
  // Some programs write "&" as "&amp;", "&#38;" or "&#038;", or "&" and "=" as "%26" and "%3D", and the next one
  // does the same with the "&" or the "%" of those. No value of ours has any.
  const whole = hash.replace(/^#/, '').replace(/%(25)+/g, '%').replace(/%26/g, '&').replace(/%3D/gi, '=').replace(/&((amp|(#|%23)(0*38|x0*26))(;|%3B))+/gi, '&');
  const given = new URLSearchParams(whole);
  const view = {layer: Object.keys(layers)[0], basemap: Object.keys(basemaps)[0], readable: true};
  const wrong = () => { view.readable = false; };

  const basemap = given.get('basemap');
  if (basemap !== null) {
    if (has(basemaps, basemap)) view.basemap = basemap;
    else if (has(GONE, basemap)) view.basemap = GONE[basemap];
    else wrong();
  }

  if (['lat', 'lon', 'zoom'].some((name) => given.has(name))) {
    const place = readPlace(given);
    if (!place) wrong();
    else {
      if (place.zoom > maxZoom) { place.zoom = maxZoom; wrong(); }
      view.place = place;
    }
  }

  const layer = given.get('layer');
  // A year belongs to its layer. On another one it would be a number nobody asked for.
  if (layer !== null && !has(layers, layer)) { wrong(); return view; }
  if (layer !== null) view.layer = layer;
  const def = layers[view.layer];

  for (const mode of ['year', 'since']) {
    if (!given.has(mode)) continue;
    const asked = readYear(given.get(mode)), years = yearsOf(def);
    // One of the two, and "added since" only where the map offers it.
    if (!asked || !years.length || view.year != null || (mode === 'since' && def.kind === 'trend')) { wrong(); continue; }
    view[mode] = years.reduce((best, year) => (Math.abs(year - asked) < Math.abs(best - asked) ? year : best));
    if (view[mode] !== asked) wrong();
  }

  const period = given.get('period');
  if (period !== null) {
    if (def.kind === 'change' && periodsOf(view.layer).includes(period)) view.period = period; else wrong();
  }
  return view;
}

/* ----------------------------------------------------------------- giving it away */

/**
 * The address of this page, for a link that is given away. On the site it is the canonical one,
 * the one address the page asks to be known by: not www., and nothing after a "?" that some
 * other site added. Anywhere else it is the page's own.
 */
export function pageAddress({hostname, origin, pathname}, canonical) {
  return canonical && hostname.replace(/^www\./, '') === new URL(canonical).hostname ? canonical : origin + pathname;
}

/** Put a text on the clipboard. Fails where the browser says no, or has no clipboard to offer. */
export const copyText = async (text) => navigator.clipboard.writeText(text);

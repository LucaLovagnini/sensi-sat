/**
 * Everything the map says to a visitor, in English.
 *
 * Only texts: how a layer is read, drawn and counted stays in app.js, count.js and
 * change.js. The texts that are in the page from the start are in index.html.
 *
 * Rules for this file, and for the same file in another language:
 *   - A sentence that carries a value is a function returning the WHOLE sentence. Word
 *     order, gender and plurals differ between languages, so app.js never joins pieces.
 *   - Values arrive ready to print: numbers already formatted, years and periods as
 *     they are shown.
 *   - Never type a number that comes from the data. Live figures come from
 *     facts.generated.js, one definition shared with the page about the data and the
 *     STAC descriptions. The figure gate (sensisat/figures.py) reads this file.
 *   - Links are relative, so each language reaches its own page.
 *   - Some texts are inserted as HTML, so a tag works there and a bare "<" or "&" does
 *     not: everything in `legend`, `changeClasses`, `where` and `observed`; `under`; in
 *     `growth`, all but the two curves; the names in `basemaps`; and in `layers`, all but `note`
 *     and `seam`. The titles of the layers and the names of the basemaps are also shown as
 *     plain text, in the status line and the basemap note, so they can hold neither. All the
 *     rest is plain text: `note`, `seam`, `growth.curve`, `growth.curveSince`,
 *     `precision`, `basemapNotes`, `controls`, `link`, `problems` and `status`.
 */
import { FACTS } from './facts.generated.js';

/** Clauses that stand on their own, one after the other. Missing ones are left out. */
const clauses = (...parts) => parts.filter(Boolean).join(' · ');

/** The caption of an area that belongs to no year. At most one of the extras is given. */
const areaOf = (subject) => ({where, datedShare, greenhouses, survey}) => clauses(
  `${subject}, ${where}`,
  datedShare && `${datedShare} % of it carries a year`,
  greenhouses && `${greenhouses} km² of greenhouses removed`,
  survey && `surveyed ${survey}`);

const undatedToo = (undated) => undated && `plus ${undated} km² built but undated`;
const UNDATED_EXCLUDED = 'undated ground is excluded, it cannot be placed in a period';

/** What the two settlement layers share: their year is when a satellite first saw it. */
const SETTLEMENT = {
  legendBy: (year) => `First detected by ${year}`,
  legendAfter: (year) => `First detected after ${year}`,
  onlyAfter: (year) => `Showing only what a satellite first detected after ${year}.`,
};

const COUNT_WORDS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight',
                     'nine', 'ten'];

export default {
  /**
   * One entry per layer of LAYERS in app.js, under the same name.
   *   title       the menu, the status line
   *   note, seam  under the menu; under the legend
   *   legendBy, legendAfter   the legend, in "State at year" and in "Added since"
   *   legendUndated   the legend for ground without a year, where `legend.undated` is not true
   *   landShare   how much of the land the layer really covers, for `caption.zoomedOut`
   *   onlyAfter   what "Added since" is showing
   *   sinceNote   a sentence for "Added since" that holds on THIS layer only
   *   areaBy, areaAfter, area   the readout's caption: what its number is an area of
   */
  layers: {
    'buildings-dated': {
      title: 'Buildings, dated (cadastre)',
      landShare: `${FACTS.land_share_buildings_pct}`,
      note: `The registered buildings, derived from the Spanish cadastre, and the year each was built or comprehensively rebuilt: the cadastre gives a fully renovated building a new year. Do not use it to count houses: those that touch look like one block, and 1.0 % of all registered buildings are too small to be drawn. The same source and method are used for every year, from 1900 to ${FACTS.cadastre_last_year}. The newest years are still filling in, ${FACTS.cadastre_unsettled_from}–${FACTS.cadastre_last_year} most of all, because the register records a building some time after it is finished, and this copy was read on ${FACTS.cadastre_read_date}: a drop in the last year or two may only be late registration.`,
      // The cadastre resets a building's year when it is comprehensively rebuilt (a
      // "reforma integral"), so wherever the map names this layer's year it says "built
      // OR comprehensively rebuilt": docs/data-evaluation.md §11, and the page's accuracy
      // section, which measured how much of the "new construction" was already standing.
      legendBy: (year) => `Built or comprehensively rebuilt by ${year}`,
      // Nearly all of these outlines carry no information in the register, and three in ten
      // (30 %) of the squares checked against photographs held no building: so not "built".
      legendUndated: 'In the register without a year. Some may not be buildings',
      legendAfter: (year) => `Built or comprehensively rebuilt after ${year}`,
      onlyAfter: (year) => `Only what was built or comprehensively rebuilt after ${year}.`,
      sinceNote: 'Red does not mean the land was empty before: some of these buildings replaced an older one, and a rebuilt one takes a new year (<a href="about-the-data.html#accuracy">About the data</a>).',
      areaBy: ({year, where, undated}) => clauses(
        `buildings built or comprehensively rebuilt by ${year}, ${where}`,
        undated && `plus ${undated} km² of outlines without a year`),
      areaAfter: ({year, where}) => clauses(
        `buildings built or comprehensively rebuilt after ${year}, ${where}`, UNDATED_EXCLUDED),
      area: areaOf('buildings, dated (cadastre)'),
    },
    'settlement-era-a': {
      ...SETTLEMENT,
      title: 'Settlement extent to 2015',
      landShare: `${FACTS.land_share_settlement_to_2015_pct}`,
      note: `Built-up places: the buildings and part of the ground around them, but few streets. The places come from WSF Tracker, and the years from WSF Evolution. ${FACTS.undated_pct} % of the area has no year and is drawn in violet. The jumps on Fuerteventura and Lanzarote in 1994 and 2000 are not building booms: the register shows none.`,
      // The two SOURCE datasets disagree on how much is settled, because one has larger
      // squares; Section 4 of the page gives the figures. On the map nothing drops: both
      // layers stand on the same 2016 footprint, and the change of method shows as the
      // violet places.
      seam: 'The method changes in 2016. The years here come from WSF Evolution, an older dataset with larger squares (30 m), which misses some places: those are the violet ones. The 2016 layer starts from the same places, so do not add the two together.',
      // Measured on THIS layer (facts.growth_pct('settlement-era-a', ...)), and only
      // here does its point hold: a few per cent of growth is invisible between two
      // maps. It used to be printed on every timed layer, beside the cadastre's own
      // +44 % for the same island and years (issue #30).
      sinceNote: `Two states side by side hide change: on this layer Gran Canaria's settlement extent grew ${FACTS.gc_growth_1995_2015_pct} % between 1995 and 2015, and the two maps look identical.`,
      areaBy: ({year, where, undated}) => clauses(
        `settled land first detected by ${year}, ${where}`, undatedToo(undated)),
      areaAfter: ({year, where}) => clauses(
        `settled land first detected after ${year}, ${where}`, UNDATED_EXCLUDED),
      area: areaOf('settlement extent to 2015'),
    },
    'settlement-era-b': {
      ...SETTLEMENT,
      title: 'Settlement extent 2016 →',
      landShare: `${FACTS.land_share_settlement_from_2016_pct}`,
      note: 'WSF Tracker, twice a year, greenhouses removed. The first date shows everything standing by July 2016, not what was built that year.',
      seam: 'The method changes in 2016, so this layer does not continue Settlement extent to 2015. Do not add the two together: both include everything standing by July 2016.',
      areaBy: ({year, where, greenhouses}) => clauses(
        `settled land first detected by ${year}, ${where}`,
        greenhouses && `${greenhouses} km² of greenhouses removed`),
      areaAfter: ({year, where}) => `settled land first detected after ${year}, ${where}`,
      area: areaOf('settlement extent 2016 →'),
    },
    'covered-agriculture': {
      title: 'Covered agriculture (greenhouses)',
      landShare: `${FACTS.land_share_greenhouses_pct}`,
      note: `Removed from the settlement and sealed-surface layers and published separately: on all the islands together, WSF Tracker calls ${FACTS.greenhouse_flagged_pct} % of these parcels built-up.`,
      area: areaOf('covered agriculture (greenhouses)'),
    },
    'density-current': {
      title: 'Sealed surface, 2024',
      note: `Percent of each pixel sealed by anything impermeable — buildings, roads, car parks, paving. It misses many roads outside towns, especially narrow ones, because the satellite sees squares of 10 m. So a road that is not coloured may still be paved. About ${FACTS.sealed_vs_built}× GHSL’s built surface, which counts buildings only.`,
      area: areaOf('sealed surface, 2024'),
    },
    'density-trend': {
      title: 'Built surface trend (GHSL)',
      note: `Square metres of built surface per ~92 m cell. The only satellite layer that runs from 1975 to 2020 without a change of dataset. Do not use it to date recent growth: from ${FACTS.ghsl_unreliable_from} to ${FACTS.ghsl_unreliable_to} it grows by ${FACTS.ghsl_recent_growth_km2} km², while the cadastre records ${FACTS.cadastre_recent_growth_km2} km² built or comprehensively rebuilt.`,
      // `growth` has its sign; `observed` is one of the words below.
      areaBy: ({year, where, growth, since, observed}) => clauses(
        `built surface in ${year}, ${where}`, growth && `${growth} % since ${since}`, observed),
      area: areaOf('built surface trend (ghsl)'),
    },
    'loss-events': {
      title: 'Built-up gained and lost',
      note: 'The only layer that can show something disappear. Everything else here is growth-only by construction. To see it, choose the later period and look at the red cluster on the west side of La Palma, where the lava of the Tajogaite eruption buried the village of Todoque and the land around it. The Aerial basemap shows the lava.',
      changeIn: ({period, where}) => `Built-up change ${period}, ${where}`,
      amounts: ({gained, lost}) => `<b>${gained}</b> km² new, <b>${lost}</b> km² lost`,
      area: areaOf('built-up gained and lost'),
    },
  },

  /**
   * How GHSL knows an epoch, by the word the build publishes for it. The producer names five
   * sets of images: 1975, 1990, 2000 and 2014 (Landsat) and 2018 (Sentinel-2). So the 2015
   * and 2020 values are estimates too, near an image and not from one.
   */
  observed: {
    observed: 'from images of that year',
    'near-observed': 'estimated: the closest images are from 2014 and 2018',
    interpolated: 'estimated from images of other years',
  },

  legend: {
    undated: 'Built, year unknown',
    undatedHidden: 'Undated pixels are hidden — they cannot be assigned to a period.',
    greenhouse: 'Greenhouse parcel',
    sealed: '1 % → 100 % of the pixel sealed',
    surface: (year) => `m² built per cell, ${year}`,
    changeIn: (period) => `Change in ${period}`,
    changeNote: 'The km² count new and lost cover only. Zoom in: '
      + 'single losses inside towns can disappear when zoomed out. Do not read a '
      + 'difference in the grey between the periods as growth: each was mapped separately, '
      + 'and the two disagree about what was already built in the year they share.',
  },

  /** Under the legend: what the picture on screen can make a reader believe. */
  caption: {
    zoomedOut: (share) => `Zoomed out, the islands look much fuller than they are: each point on the screen stands for many squares, and is coloured if any of them is. Really, the whole layer, all years together, covers ${share} % of the land. Zoom in to see it.`,
    zoomedOutChange: 'Zoomed out, there seems to be much more change than there is: each point on the screen stands for many squares, and is coloured if any of them is. Zoom in to see it.',
    recentBuildings: 'We checked a sample of the places shown as new from 2015 to 2024. About a quarter (25.9 ± 9.6 %) already had a building in 2015. The sample stands for 75 % of these places, and the rest is unchecked.',
  },

  /**
   * The chart of the area on screen (growth.js). `rounded`: that year is one the register may
   * have rounded, so it is not exact. The headings of its table are in index.html.
   */
  growth: {
    title: (where) => `Growth, ${where}`,
    // What the curve shows, for a screen reader.
    curve: ({from, first, year, now, to, total}) => `Curve of the area of the buildings with a year: ${first} km² up to ${from}, ${now} km² up to ${year}, ${total} km² up to ${to}.`,
    curveSince: ({from, first, year, now, to, total, added}) => `Curve of the area of the buildings with a year: ${first} km² up to ${from}, ${now} km² up to ${year}, ${total} km² up to ${to}. Added after ${year}: ${added} km².`,
    // Of the area WITH a year: in some places many outlines have none.
    half: ({share, year, rounded}) => `Of the building area with a year, half (${share} %) was built or comprehensively rebuilt after ${rounded ? 'about ' : ''}${year}.`,
    // Instead of `half`, where so much carries one single year that no year splits it in two.
    most: ({share, year, rounded}) => `Of the building area with a year, ${share} % was built or comprehensively rebuilt by ${rounded ? 'about ' : ''}${year}.`,
    upTo: (year) => `Up to ${year}`,
    // The last row: a decade that is not over.
    unfinished: ({from, to}) => `${from}–${to},<br>unfinished`,
    rounded: (until) => `The register rounded many of the years up to ${until}. So there the curve is a band and the bars are pale: read them as approximate.`,
    undated: (km2) => `Not in the chart: ${km2} km² of outlines without a year.`,
  },

  /** The classes of the change layer, by their code in CHANGE_CLASSES (change.js). */
  changeClasses: {
    1: 'New built-up cover',
    2: 'Lost built-up cover',
    11: 'Built-up at both dates, denser',
    12: 'Built-up at both dates, less dense',
    10: 'Built-up at both dates, unchanged',
  },

  /** An amount too small to print, against the smallest one that would (change.js). */
  under: (amount) => `under ${amount}`,

  /** What the number covers. `describe` in count.js chooses between them. */
  where: {
    inView: 'in view',
    nowhere: 'no island in view',
    all: (total) => `all ${COUNT_WORDS[total] ?? total} islands`,
    these: (names) => (names.length > 1
      ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0]),
    count: (count) => `${count} islands`,
  },

  /** How far to trust the chosen year: the cadastre's older ones, GHSL's newer ones. */
  precision: {
    roundYear: (year) => `⚠ ${year} is one of the ten round years with too many buildings, probably because the exact year was not known. `
      + 'Together they hold a third (33.8 %) of all dated buildings, so read this frame as '
      + `"by about ${year}" rather than as ${year} exactly.`,
    decade: (until) => `The register rounded many unknown dates before ${until} to whole decades, `
      + 'so read this picture as approximate.',
    ghsl: `⚠ Do not read this as a building boom. From ${FACTS.ghsl_unreliable_from} to ${FACTS.ghsl_unreliable_to} this layer grows by `
      + `${FACTS.ghsl_recent_growth_km2} km², while the cadastre records ${FACTS.cadastre_recent_growth_km2} km² built or comprehensively rebuilt.`,
  },

  /** The basemap buttons, by their name in BASEMAPS (app.js). */
  basemaps: {
    light: 'Map', pnoa: 'Aerial', pnoaYear: 'Aerial by year',
  },
  basemapNotes: {
    photograph: (year) => `Aerial photograph from ${year}.`,
    nearestPhotograph: ({year, flights}) => `Aerial photograph from ${year} — the nearest PNOA flight. The Canaries are `
      + `photographed about every three years (${flights.join(', ')}), not annually.`,
    // `deeper` names the basemaps with more detail, and can be empty.
    stretched: ({title, deeper}) => {
      const others = deeper.length > 1
        ? `${deeper.slice(0, -1).join(', ')} and ${deeper[deeper.length - 1]}` : deeper[0];
      return `The ${title} basemap has no more detail at this zoom and is being stretched.`
        + (others ? ` ${others} go deeper.` : '');
    },
  },

  /** The names of the buttons that have only a picture: a tooltip, and what a screen reader says. */
  controls: {
    zoomIn: 'Zoom in',
    zoomOut: 'Zoom out',
    attributions: 'Attributions',
    // The round button beside the year, while the years play. The page has its other name.
    stop: 'Stop',
  },

  /** The link to the view on screen: after the button that copies it, and when one is opened. */
  link: {
    copied: 'Link copied. A smaller or larger screen shows less or more ground, so the number there can be different.',
    refused: 'The browser did not let us copy the link. Here it is, for you to copy.',
    // One line: the number and its warning must stay in sight on a low laptop.
    unreadable: '⚠ A part of this link could not be read.',
  },

  /** The message over the map when it cannot do its work (`tell` in app.js), and its button. */
  problems: {
    layer: 'This layer could not be loaded, so the map does not show it. The numbers are still right.',
    part: 'Part of this layer could not be loaded. A place that looks empty may not be.',
    data: 'The data of the map could not be loaded.',
    slow: 'The map is taking long to load. The connection may be slow. It will appear when it arrives.',
    again: 'Trying again…',
    noWebGL: 'This browser cannot draw the layers: WebGL, which they need, is missing or switched off. The numbers and the links still work.',
    lost: 'The browser has stopped drawing the layers. The numbers are still right.',
    background: 'Part of the background did not load. The layer over it is not affected.',
    published: 'This computer has no data of its own, so the map shows the published layers.',
    built: 'Layers built on this computer, with numbers for whole islands. Run scripts/publish.py to count what is in view.',
    retry: 'Try again',
  },

  /** The line at the foot of the panel. `reason` is the browser's own message. */
  status: {
    loading: 'loading raster…',
    ready: ({title, period}) => (period
      ? `${title}, ${period} — Canary Islands` : `${title} — Canary Islands`),
    notPublished: (layer) => `no data published for ${layer}`,
    rasterUnreadable: (reason) => `could not read the raster: ${reason}`,
    catalogueUnreadable: (reason) => `could not load the catalogue: ${reason}`,
    catalogueNotFound: (places) => `no catalogue found in ${places.join(' or ')}`,
  },
};

/**
 * Everything the map says to a visitor, in Spanish. The rules are those of text.en.js.
 *
 * Above each entry stands the English it was translated from, written by
 * scripts/translation.py and never by hand: docs/viewer.md §8. The words are those of
 * docs/spanish-glossary.md, the same as on the page about the data.
 */
import { FACTS_ES as FACTS } from './facts.generated.js';

/** Clauses that stand on their own, one after the other. Missing ones are left out. */
const clauses = (...parts) => parts.filter(Boolean).join(' · ');

/** The caption of an area that belongs to no year. At most one of the extras is given. */
// en 4db7bb10 ba7f769e: (subject) => ({where, datedShare, greenhouses, survey}) => clauses( `${subject}, ${where}`, datedShare && `${datedShare} % of it carries a year`, greenhouses && `${greenhouses} km² of greenhouses removed`, survey && `surveyed ${survey}`)
const areaOf = (subject) => ({where, datedShare, greenhouses, survey}) => clauses(
  `${subject}, ${where}`,
  datedShare && `el ${datedShare} % tiene año`,
  greenhouses && `se han quitado ${greenhouses} km² de invernaderos`,
  survey && `datos de ${survey}`);

// en 1703c668 4652fe48: (undated) => undated && `plus ${undated} km² built but undated`
const undatedToo = (undated) => undated && `más ${undated} km² construidos, sin año`;
// en 3b50f76b bbaf3f80: 'undated ground is excluded, it cannot be placed in a period'
const UNDATED_EXCLUDED = 'no incluye lo que no tiene año';

/** What the two settlement layers share: their year is when a satellite first saw it. */
const SETTLEMENT = {
  // en 3180a5b8 57f2b4ec: (year) => `First detected by ${year}`
  legendBy: (year) => `Detectado por primera vez en ${year} o antes`,
  // en 98c59396 ad6a217b: (year) => `First detected after ${year}`
  legendAfter: (year) => `Detectado por primera vez después de ${year}`,
  // en ead378f2 fba12843: (year) => `Showing only what a satellite first detected after ${year}.`
  onlyAfter: (year) => `Solo se muestra lo que un satélite detectó por primera vez después de ${year}.`,
};

/** Feminine, because what is counted is islands. */
// en 3702cddb bb93ca45: ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten']
const COUNT_WORDS = ['cero', 'una', 'dos', 'tres', 'cuatro', 'cinco', 'seis', 'siete', 'ocho',
                     'nueve', 'diez'];

export default {
  layers: {
    'buildings-dated': {
      // en 48dd43b9 78c07296: 'Buildings, dated (cadastre)'
      title: 'Edificios según su año (Catastro)',
      landShare: `${FACTS.land_share_buildings_pct}`,
      // en 2f349f83 38a473dc: `The registered buildings, derived from the Spanish cadastre, and the year each was built or comprehensively rebuilt: the cadastre gives a fully renovated building a new year. Do not use it to count houses: those that touch look like one block, and 1.0 % of all registered buildings are too small to be drawn. The same source and method are used for every year, from 1900 to ${FACTS.cadastre_last_year}. The newest years are still filling in, ${FACTS.cadastre_unsettled_from}–${FACTS.cadastre_last_year} most of all, because the register records a building some time after it is finished, and this copy was read on ${FACTS.cadastre_read_date}: a drop in the last year or two may only be late registration.`
      note: `Capa derivada del Catastro: los edificios, según el año en que se construyeron o se rehabilitaron integralmente. Una rehabilitación integral cambia el año. No la use para contar casas: las que se tocan parecen un solo bloque, y el 1,0 % de los edificios del Catastro no se dibuja, por pequeño. La fuente y el método son los mismos de 1900 a ${FACTS.cadastre_last_year}. Los años más recientes están incompletos, sobre todo ${FACTS.cadastre_unsettled_from}-${FACTS.cadastre_last_year}, porque el Catastro tarda en incorporar los edificios terminados, y esta copia se consultó el ${FACTS.cadastre_read_date}: una caída en el último año o en los dos últimos puede deberse solo al retraso.`,
      // en 5b0a1061 14f701ed: (year) => `Built or comprehensively rebuilt by ${year}`
      legendBy: (year) => `Construido o rehabilitado integralmente hasta ${year}`,
      // en 66f4bbfa d6b4fe25: 'In the register without a year. Some may not be buildings'
      legendUndated: 'En el Catastro, sin año. Puede que algunos no sean edificios',
      // en 24a37f9f 660cd344: (year) => `Built or comprehensively rebuilt after ${year}`
      legendAfter: (year) => `Construido o rehabilitado integralmente después de ${year}`,
      // en d994e70c 007134de: (year) => `Only what was built or comprehensively rebuilt after ${year}.`
      onlyAfter: (year) => `Solo lo construido o rehabilitado integralmente después de ${year}.`,
      // en 25dc4515 c8d5a983: 'Red does not mean the land was empty before: some of these buildings replaced an older one, and a rebuilt one takes a new year (<a href="about-the-data.html#accuracy">About the data</a>).'
      sinceNote: 'El rojo no significa que antes el terreno estuviera vacío: algunos de estos edificios sustituyeron a otro más antiguo, y uno rehabilitado integralmente recibe otro año (<a href="about-the-data.html#accuracy">Sobre los datos</a>).',
      // en 37ab8746 58d9c2f7: ({year, where, undated}) => clauses( `buildings built or comprehensively rebuilt by ${year}, ${where}`, undated && `plus ${undated} km² of outlines without a year`)
      areaBy: ({year, where, undated}) => clauses(
        `edificios construidos o rehabilitados integralmente hasta ${year}, ${where}`,
        undated && `más ${undated} km² de contornos sin año`),
      // en 1de5c3ee 6ca0f80b: ({year, where}) => clauses( `buildings built or comprehensively rebuilt after ${year}, ${where}`, UNDATED_EXCLUDED)
      areaAfter: ({year, where}) => clauses(
        `edificios construidos o rehabilitados integralmente después de ${year}, ${where}`, UNDATED_EXCLUDED),
      // en 3bc65e3f 6958d1c0: areaOf('buildings, dated (cadastre)')
      area: areaOf('edificios según su año (Catastro)'),
    },
    'settlement-era-a': {
      ...SETTLEMENT,
      // en 6e36368b 521d8f55: 'Settlement extent to 2015'
      title: 'Zonas construidas hasta 2015',
      landShare: `${FACTS.land_share_settlement_to_2015_pct}`,
      // en 7637371e 1222c059: `Built-up places: the buildings and part of the ground around them, but few streets. The places come from WSF Tracker, and the years from WSF Evolution. ${FACTS.undated_pct} % of the area has no year and is drawn in violet. The jumps on Fuerteventura and Lanzarote in 1994 and 2000 are not building booms: the register shows none.`
      note: `Lugares construidos: los edificios y parte del terreno que los rodea, pero pocas calles. Los lugares vienen de WSF Tracker, y los años, de WSF Evolution. El ${FACTS.undated_pct} % del terreno no tiene año y se dibuja en violeta. Los saltos de Fuerteventura y Lanzarote en 1994 y 2000 no son auges de la construcción: el Catastro no muestra ninguno.`,
      // en be9ce379 c4803a0e: 'The method changes in 2016. The years here come from WSF Evolution, an older dataset with larger squares (30 m), which misses some places: those are the violet ones. The 2016 layer starts from the same places, so do not add the two together.'
      seam: 'El método cambia en 2016. Aquí los años vienen de WSF Evolution, un conjunto de datos más antiguo, con cuadrados más grandes (30 m), que no detecta algunos lugares: los violetas. La capa de 2016 parte de los mismos lugares: no sume las dos.',
      // en 35483151 fb14e831: `Two states side by side hide change: on this layer Gran Canaria's settlement extent grew ${FACTS.gc_growth_1995_2015_pct} % between 1995 and 2015, and the two maps look identical.`
      sinceNote: `Al comparar los mapas de dos años, uno junto a otro, el cambio no se ve: en esta capa, la extensión de las zonas construidas de Gran Canaria creció un ${FACTS.gc_growth_1995_2015_pct} % entre 1995 y 2015, y los dos mapas parecen idénticos.`,
      // en 7ca70f0d 60143843: ({year, where, undated}) => clauses( `settled land first detected by ${year}, ${where}`, undatedToo(undated))
      areaBy: ({year, where, undated}) => clauses(
        `terreno en zonas construidas detectado por primera vez en ${year} o antes, ${where}`, undatedToo(undated)),
      // en de33459b d83b0cf6: ({year, where}) => clauses( `settled land first detected after ${year}, ${where}`, UNDATED_EXCLUDED)
      areaAfter: ({year, where}) => clauses(
        `terreno en zonas construidas detectado por primera vez después de ${year}, ${where}`, UNDATED_EXCLUDED),
      // en bed2ddc1 43b37287: areaOf('settlement extent to 2015')
      area: areaOf('zonas construidas hasta 2015'),
    },
    'settlement-era-b': {
      ...SETTLEMENT,
      // en af6cad96 00229c09: 'Settlement extent 2016 →'
      title: 'Zonas construidas, 2016 →',
      landShare: `${FACTS.land_share_settlement_from_2016_pct}`,
      // en d3ee1999 01fc4a07: 'WSF Tracker, twice a year, greenhouses removed. The first date shows everything standing by July 2016, not what was built that year.'
      note: 'WSF Tracker, dos veces al año, sin los invernaderos. La primera fecha muestra todo lo que ya existía en julio de 2016, no lo que se construyó ese año.',
      // en bb4dcc69 73da1373: 'The method changes in 2016, so this layer does not continue Settlement extent to 2015. Do not add the two together: both include everything standing by July 2016.'
      seam: 'El método cambia en 2016, así que esta capa no es la continuación de Zonas construidas hasta 2015. No sume las dos: ambas incluyen todo lo que ya existía en julio de 2016.',
      // en 821ae2f9 10e6b11c: ({year, where, greenhouses}) => clauses( `settled land first detected by ${year}, ${where}`, greenhouses && `${greenhouses} km² of greenhouses removed`)
      areaBy: ({year, where, greenhouses}) => clauses(
        `terreno en zonas construidas detectado por primera vez en ${year} o antes, ${where}`,
        greenhouses && `se han quitado ${greenhouses} km² de invernaderos`),
      // en 5100bf7d d913b41d: ({year, where}) => `settled land first detected after ${year}, ${where}`
      areaAfter: ({year, where}) => `terreno en zonas construidas detectado por primera vez después de ${year}, ${where}`,
      // en 292a9b0d 1ee66c8a: areaOf('settlement extent 2016 →')
      area: areaOf('zonas construidas, 2016 →'),
    },
    'covered-agriculture': {
      // en 0d6fb7c2 1ee0987b: 'Covered agriculture (greenhouses)'
      title: 'Invernaderos',
      landShare: `${FACTS.land_share_greenhouses_pct}`,
      // en 11d7b73f eea098eb: `Removed from the settlement and sealed-surface layers and published separately: on all the islands together, WSF Tracker calls ${FACTS.greenhouse_flagged_pct} % of these parcels built-up.`
      note: `Se quitan de las capas de zonas construidas y de suelo sellado, y se publican aparte: en el conjunto de las islas, WSF Tracker marca como construido el ${FACTS.greenhouse_flagged_pct} % de estas parcelas.`,
      // en 9dddc4b1 69103c9f: areaOf('covered agriculture (greenhouses)')
      area: areaOf('invernaderos'),
    },
    'density-current': {
      // en 4a2f1be7 35ee4a13: 'Sealed surface, 2024'
      title: 'Suelo sellado, 2024',
      // en 0d0319fb bdb3b696: `Percent of each pixel sealed by anything impermeable — buildings, roads, car parks, paving. It misses many roads outside towns, especially narrow ones, because the satellite sees squares of 10 m. So a road that is not coloured may still be paved. About ${FACTS.sealed_vs_built}× GHSL’s built surface, which counts buildings only.`
      note: `Porcentaje de cada píxel que está sellado por algo impermeable: edificios, carreteras, aparcamientos o pavimento. Se le escapan muchas carreteras fuera de las localidades, sobre todo las estrechas, porque el satélite ve cuadrados de 10 m. Por eso, una carretera que no está coloreada puede estar pavimentada. En total, el suelo sellado es unas ${FACTS.sealed_vs_built} veces la superficie cubierta por edificios según GHSL.`,
      // en 25cfb6b0 1ef08513: areaOf('sealed surface, 2024')
      area: areaOf('suelo sellado, 2024'),
    },
    'density-trend': {
      // en ea087655 4f5e6d44: 'Built surface trend (GHSL)'
      title: 'Tendencia de los edificios (GHSL)',
      // en 9083f200 26b5864d: `Square metres of built surface per ~92 m cell. The only satellite layer that runs from 1975 to 2020 without a change of dataset. Do not use it to date recent growth: from ${FACTS.ghsl_unreliable_from} to ${FACTS.ghsl_unreliable_to} it grows by ${FACTS.ghsl_recent_growth_km2} km², while the cadastre records ${FACTS.cadastre_recent_growth_km2} km² built or comprehensively rebuilt.`
      note: `Metros cuadrados cubiertos por edificios en cada celda de ~92 m. Es la única capa de satélite que va de 1975 a 2020 sin cambiar de conjunto de datos. No la use para fechar el crecimiento reciente: de ${FACTS.ghsl_unreliable_from} a ${FACTS.ghsl_unreliable_to} crece ${FACTS.ghsl_recent_growth_km2} km², mientras que el Catastro registra ${FACTS.cadastre_recent_growth_km2} km² de edificios construidos o rehabilitados integralmente.`,
      // en 06311c0d b12673c0: ({year, where, growth, since, observed}) => clauses( `built surface in ${year}, ${where}`, growth && `${growth} % since ${since}`, observed)
      areaBy: ({year, where, growth, since, observed}) => clauses(
        `superficie cubierta por edificios en ${year}, ${where}`, growth && `${growth} % desde ${since}`, observed),
      // en c27361bd bf88e124: areaOf('built surface trend (ghsl)')
      area: areaOf('tendencia de los edificios (GHSL)'),
    },
    'loss-events': {
      // en 83a8ac0a af7868c6: 'Built-up gained and lost'
      title: 'Suelo construido ganado y perdido',
      // en 87120a74 848d2c17: 'The only layer that can show something disappear. Everything else here is growth-only by construction. To see it, choose the later period and look at the red cluster on the west side of La Palma, where the lava of the Tajogaite eruption buried the village of Todoque and the land around it. The Aerial basemap shows the lava.'
      note: 'La única capa que puede mostrar que algo desaparece. Todas las demás, por la forma en que se hacen, solo pueden crecer. Para verlo, elija el periodo más reciente y busque el grupo de puntos rojos del oeste de La Palma, donde la lava de la erupción del Tajogaite sepultó el barrio de Todoque y el terreno que lo rodea. El mapa de fondo «Foto aérea» muestra la lava.',
      // en 515b359d bdb72866: ({period, where}) => `Built-up change ${period}, ${where}`
      changeIn: ({period, where}) => `Cambio del suelo construido, ${period}, ${where}`,
      // en 70f6e28a 4f2298ed: ({gained, lost}) => `<b>${gained}</b> km² new, <b>${lost}</b> km² lost`
      amounts: ({gained, lost}) => `<b>${gained}</b> km² nuevos, <b>${lost}</b> km² perdidos`,
      // en e79a4d8c 5997003a: areaOf('built-up gained and lost')
      area: areaOf('suelo construido ganado y perdido'),
    },
  },

  observed: {
    // en bca2287f 88abaee2: 'from images of that year'
    observed: 'a partir de imágenes de ese año',
    // en 11fe2862 ae5bc946: 'estimated: the closest images are from 2014 and 2018'
    'near-observed': 'estimación: las imágenes más cercanas son de 2014 y 2018',
    // en f0f59c68 23cf97b9: 'estimated from images of other years'
    interpolated: 'estimación a partir de imágenes de otros años',
  },

  legend: {
    // en 6fe747a5 2338e567: 'Built, year unknown'
    undated: 'Construido, de año desconocido',
    // en de03e97f 76be5dcc: 'Undated pixels are hidden — they cannot be assigned to a period.'
    undatedHidden: 'Los píxeles sin año se ocultan: no se sabe su periodo.',
    // en 193da335 37722c53: 'Greenhouse parcel'
    greenhouse: 'Parcela con invernadero',
    // en 4b47722e da664bc5: '1 % → 100 % of the pixel sealed'
    sealed: '1 % → 100 % del píxel sellado',
    // en 3c4a35e7 a549cecb: (year) => `m² built per cell, ${year}`
    surface: (year) => `m² cubiertos por edificios en cada celda, ${year}`,
    // en a511fd3d cd023397: (period) => `Change in ${period}`
    changeIn: (period) => `Cambios en ${period}`,
    // en ff94e114 0ce1ca59: 'The km² count new and lost cover only. Zoom in: single losses inside towns can disappear when zoomed out. Do not read a difference in the grey between the periods as growth: each was mapped separately, and the two disagree about what was already built in the year they share.'
    changeNote: 'Los km² cuentan solo el suelo construido nuevo y el perdido. Acerque el mapa: '
      + 'al alejarlo, las pérdidas aisladas dentro de las ciudades pueden desaparecer. No interprete '
      + 'como crecimiento una diferencia en el gris entre los dos periodos: cada uno se cartografió por separado, '
      + 'y no coinciden en lo que ya estaba construido en el año que comparten.',
  },

  /** Under the legend: what the picture on screen can make a reader believe. */
  caption: {
    // en 4a24a2e7 6f050011: (share) => `Zoomed out, the islands look much fuller than they are: each point on the screen stands for many squares, and is coloured if any of them is. Really, the whole layer, all years together, covers ${share} % of the land. Zoom in to see it.`
    zoomedOut: (share) => `Con el mapa alejado, las islas parecen mucho más llenas: cada punto de la pantalla representa muchos cuadrados, y se colorea en cuanto uno lo está. En realidad, la capa entera (todos los años) cubre el ${share} % del terreno. Acerque el mapa.`,
    // en 27f6c969 551e15c9: 'Zoomed out, there seems to be much more change than there is: each point on the screen stands for many squares, and is coloured if any of them is. Zoom in to see it.'
    zoomedOutChange: 'Con el mapa alejado, parece que hay mucho más cambio del que hay: cada punto de la pantalla representa muchos cuadrados, y se colorea en cuanto uno lo está. Acerque el mapa para verlo.',
    // en 70676dd7 bf756164: 'We checked a sample of the places shown as new from 2015 to 2024. About a quarter (25.9 ± 9.6 %) already had a building in 2015. The sample stands for 75 % of these places, and the rest is unchecked.'
    recentBuildings: 'Se comprobó una muestra de los lugares que aparecen como nuevos de 2015 a 2024. Cerca de una cuarta parte (25,9 ± 9,6 %) ya tenía un edificio en 2015. La muestra representa el 75 % de estos lugares, y el resto está sin comprobar.',
  },

  growth: {
    // en a2025421 f4e242c5: (where) => `Growth, ${where}`
    title: (where) => `Crecimiento: ${where}`,
    // en 6733c7f4 828542f9: ({from, first, year, now, to, total}) => `Curve of the area of the buildings with a year: ${first} km² up to ${from}, ${now} km² up to ${year}, ${total} km² up to ${to}.`
    curve: ({from, first, year, now, to, total}) => `Curva del área de los edificios con año: ${first} km² hasta ${from}, ${now} km² hasta ${year}, ${total} km² hasta ${to}.`,
    // en ab0d1bd2 98d061f4: ({from, first, year, now, to, total, added}) => `Curve of the area of the buildings with a year: ${first} km² up to ${from}, ${now} km² up to ${year}, ${total} km² up to ${to}. Added after ${year}: ${added} km².`
    curveSince: ({from, first, year, now, to, total, added}) => `Curva del área de los edificios con año: ${first} km² hasta ${from}, ${now} km² hasta ${year}, ${total} km² hasta ${to}. Añadido después de ${year}: ${added} km².`,
    // en 11681e52 721b7a9e: ({share, year, rounded}) => `Of the building area with a year, half (${share} %) was built or comprehensively rebuilt after ${rounded ? 'about ' : ''}${year}.`
    half: ({share, year, rounded}) => `Del área de los edificios con año, la mitad (${share} %) se construyó o se rehabilitó integralmente después de ${year}${rounded ? ', aproximadamente' : ''}.`,
    // en 360f7965 e6a548f0: ({share, year, rounded}) => `Of the building area with a year, ${share} % was built or comprehensively rebuilt by ${rounded ? 'about ' : ''}${year}.`
    most: ({share, year, rounded}) => `Del área de los edificios con año, el ${share} % se construyó o se rehabilitó integralmente ${rounded ? 'hacia' : 'en'} ${year} o antes.`,
    // en 02d2b171 5d24d26c: (year) => `Up to ${year}`
    upTo: (year) => `Hasta ${year}`,
    // en 69d70cfb 9b81ed47: ({from, to}) => `${from}–${to},<br>unfinished`
    unfinished: ({from, to}) => `${from}-${to},<br>década incompleta`,
    // en 3eba1b7a 5fa0a818: (until) => `The register rounded many of the years up to ${until}. So there the curve is a band and the bars are pale: read them as approximate.`
    rounded: (until) => `El Catastro redondeó muchos de los años hasta ${until}. Por eso, en esa parte la curva es una banda y las barras se ven apagadas: son aproximadas.`,
    // en 88b290b5 0915c8d1: (km2) => `Not in the chart: ${km2} km² of outlines without a year.`
    undated: (km2) => `No están en el gráfico: ${km2} km² de contornos sin año.`,
  },

  changeClasses: {
    // en 79d035d9 17f7bb03: 'New built-up cover'
    1: 'Suelo construido nuevo',
    // en af136101 97faa7cf: 'Lost built-up cover'
    2: 'Suelo construido perdido',
    // en 2fa3fc63 d11e6069: 'Built-up at both dates, denser'
    11: 'Construido en las dos fechas, más denso',
    // en 064a1e24 8baa1c99: 'Built-up at both dates, less dense'
    12: 'Construido en las dos fechas, menos denso',
    // en 039376e4 3714a49f: 'Built-up at both dates, unchanged'
    10: 'Construido en las dos fechas, sin cambios',
  },

  // en dea9adc7 0ec0e65f: (amount) => `under ${amount}`
  under: (amount) => `menos de ${amount}`,

  where: {
    // en 284bd58e 43f6bfe6: 'in view'
    inView: 'en pantalla',
    // en 32ea2f2f 542ed410: 'no island in view'
    nowhere: 'ninguna isla en pantalla',
    // en 892ef6d9 cbdc5406: (total) => `all ${COUNT_WORDS[total] ?? total} islands`
    all: (total) => `las ${COUNT_WORDS[total] ?? total} islas`,
    // en 0d59b714 6f915b17: (names) => (names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0])
    these: (names) => (names.length > 1
      ? `${names.slice(0, -1).join(', ')} y ${names[names.length - 1]}` : names[0]),
    // en 03aaba8f 2b8046ed: (count) => `${count} islands`
    count: (count) => `${count} islas`,
  },

  precision: {
    // en 04a00e27 22239c54: (year) => `⚠ ${year} is one of the ten round years with too many buildings, probably because the exact year was not known. ` + 'Together they hold a third (33.8 %) of all dated buildings, so read this frame as ' + `"by about ${year}" rather than as ${year} exactly.`
    roundYear: (year) => `⚠ ${year} es uno de los diez años redondos con demasiados edificios, probablemente porque no se sabía el año exacto. `
      + 'Juntos reúnen un tercio (33,8 %) de todos los edificios con año, así que tome esta imagen como '
      + `«hacia ${year} o antes», y no como ${year} exactamente.`,
    // en 6b3d3cd9 bd92703c: (until) => `The register rounded many unknown dates before ${until} to whole decades, ` + 'so read this picture as approximate.'
    decade: (until) => `El Catastro redondeó a décadas enteras muchas fechas desconocidas anteriores a ${until}, `
      + 'así que tome esta imagen como aproximada.',
    // en 4c9bb9a4 bb5c9bda: `⚠ Do not read this as a building boom. From ${FACTS.ghsl_unreliable_from} to ${FACTS.ghsl_unreliable_to} this layer grows by ` + `${FACTS.ghsl_recent_growth_km2} km², while the cadastre records ${FACTS.cadastre_recent_growth_km2} km² built or comprehensively rebuilt.`
    ghsl: `⚠ No lo interprete como un auge de la construcción. De ${FACTS.ghsl_unreliable_from} a ${FACTS.ghsl_unreliable_to} esta capa crece `
      + `${FACTS.ghsl_recent_growth_km2} km², mientras que el Catastro registra ${FACTS.cadastre_recent_growth_km2} km² de edificios construidos o rehabilitados integralmente.`,
  },

  basemaps: {
    // en e5457878 61fdb4e9: 'Map'
    light: 'Mapa', 
    // en b68ccd1c 4822a8bf: 'Aerial'
    pnoa: 'Foto aérea', 
    // en ef4cc91d 95bc299a: 'Aerial by year'
    pnoaYear: 'Aérea por año', 
  },
  basemapNotes: {
    // en a7b4f52a c6b5c4e0: (year) => `Aerial photograph from ${year}.`
    photograph: (year) => `Fotografía aérea de ${year}.`,
    // en a9acf07e 1c68a2ad: ({year, flights}) => `Aerial photograph from ${year} — the nearest PNOA flight. The Canaries are ` + `photographed about every three years (${flights.join(', ')}), not annually.`
    nearestPhotograph: ({year, flights}) => `Fotografía aérea de ${year}, el vuelo del PNOA más cercano. Canarias se `
      + `fotografía cada tres años, más o menos (${flights.join(', ')}), no todos los años.`,
    // The names of the basemaps differ in gender and number, so no verb follows them.
    // en fa0fd444 d40b224a: ({title, deeper}) => { const others = deeper.length > 1 ? `${deeper.slice(0, -1).join(', ')} and ${deeper[deeper.length - 1]}` : deeper[0]; return `The ${title} basemap has no more detail at this zoom and is being stretched.` + (others ? ` ${others} go deeper.` : ''); }
    stretched: ({title, deeper}) => {
      const others = deeper.length > 1
        ? `${deeper.slice(0, -1).join(', ')} y ${deeper[deeper.length - 1]}` : deeper[0];
      return `El mapa de fondo «${title}» no tiene más detalle a esta escala, y se está ampliando.`
        + (others ? ` Con más detalle: ${others}.` : '');
    },
  },

  controls: {
    // en bcc27ef1 c475a4bb: 'Zoom in'
    zoomIn: 'Acercar',
    // en 90b09fac bb861e59: 'Zoom out'
    zoomOut: 'Alejar',
    // en b918d4de a8525c38: 'Attributions'
    attributions: 'Créditos',
    // en 04586175 53345721: 'Stop'
    stop: 'Detener',
  },

  link: {
    // en 0e6c33d7 1fa9134a: 'Link copied. A smaller or larger screen shows less or more ground, so the number there can be different.'
    copied: 'Enlace copiado. En una pantalla más pequeña o más grande se ve menos o más terreno, así que allí la cifra puede ser otra.',
    // en c0a7de25 0417a152: 'The browser did not let us copy the link. Here it is, for you to copy.'
    refused: 'El navegador no ha dejado copiar el enlace. Aquí está, para que lo copie.',
    // en 30a85847 e4da0864: '⚠ A part of this link could not be read.'
    unreadable: '⚠ No se ha podido leer una parte del enlace.',
  },

  problems: {
    // en a05e5104 0125c777: 'This layer could not be loaded, so the map does not show it. The numbers are still right.'
    layer: 'No se pudo cargar esta capa, así que el mapa no la muestra. Los números siguen siendo correctos.',
    // en 55bc2833 4bd0e4bd: 'Part of this layer could not be loaded. A place that looks empty may not be.'
    part: 'No se pudo cargar una parte de esta capa. Un lugar que parece vacío puede no estarlo.',
    // en 5f168924 4f44f229: 'The data of the map could not be loaded.'
    data: 'No se pudieron cargar los datos del mapa.',
    // en 05e66e67 642b7f86: 'The map is taking long to load. The connection may be slow. It will appear when it arrives.'
    slow: 'El mapa tarda mucho en cargarse. Puede que la conexión sea lenta. Aparecerá en cuanto llegue.',
    // en 95b63c5f 82b6b082: 'Trying again…'
    again: 'Intentándolo de nuevo…',
    // en f7c3476e a06cb513: 'This browser cannot draw the layers: WebGL, which they need, is missing or switched off. The numbers and the links still work.'
    noWebGL: 'Este navegador no puede dibujar las capas: necesitan WebGL, que falta o está desactivado. Los números y los enlaces sí funcionan.',
    // en 3fe94268 ac86f74e: 'The browser has stopped drawing the layers. The numbers are still right.'
    lost: 'El navegador ha dejado de dibujar las capas. Los números siguen siendo correctos.',
    // en e50fd437 5dc5100b: 'Part of the background did not load. The layer over it is not affected.'
    background: 'Una parte del fondo no se ha cargado. A la capa no le afecta.',
    // en b3962f6f ef0fa902: 'This computer has no data of its own, so the map shows the published layers.'
    published: 'Este ordenador no tiene datos propios, así que el mapa muestra las capas publicadas.',
    // en fde86d01 128c4368: 'Layers built on this computer, with numbers for whole islands. Run scripts/publish.py to count what is in view.'
    built: 'Capas generadas en este ordenador, con números de islas enteras. Ejecute scripts/publish.py para contar lo que está a la vista.',
    // en d37e1116 c9d4428e: 'Try again'
    retry: 'Reintentar',
  },

  status: {
    // en 2c9cccd2 905c81e6: 'loading raster…'
    loading: 'cargando la capa…',
    // en f2db9f42 3b64e205: ({title, period}) => (period ? `${title}, ${period} — Canary Islands` : `${title} — Canary Islands`)
    ready: ({title, period}) => (period
      ? `${title}, ${period} — Canarias` : `${title} — Canarias`),
    // en f1cb373a 6f378ea9: (layer) => `no data published for ${layer}`
    notPublished: (layer) => `no hay datos publicados de ${layer}`,
    // en fd9ac7c2 1cf47871: (reason) => `could not read the raster: ${reason}`
    rasterUnreadable: (reason) => `no se pudo leer la capa: ${reason}`,
    // en 8d3fc626 63f5719e: (reason) => `could not load the catalogue: ${reason}`
    catalogueUnreadable: (reason) => `no se pudo cargar el catálogo: ${reason}`,
    // en 6a08a2c1 5514340a: (places) => `no catalogue found in ${places.join(' or ')}`
    catalogueNotFound: (places) => `no se encontró ningún catálogo en ${places.join(' ni en ')}`,
  },
};

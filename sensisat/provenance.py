"""Where every hand-written figure on the public pages came from.

Cog generates the LIVE figures — anything derived from the current build — and
those cannot go stale. It is a generator, though, not a scanner: it is blind to a
number nobody marked. So a figure could be added to the published page tomorrow
with no marking at all, and nothing would notice. That is the hole this closes.
The map's own texts (`viewer/text.en.js`) are held to the same rule.

`tests/test_documented_numbers.py` extracts every figure carrying a unit from
`viewer/about-the-data.html`, removes the regions cog owns, and requires each
survivor to appear here. Adding an unregistered number fails the build. The author
then has to choose: mark it live, or say where it came from.

Every entry below is a HISTORICAL measurement — recorded when it was taken and
deliberately frozen. Rewriting one to match a later build would destroy the
reasoning it exists to support: the 308 km² is why Dynamic World was disqualified,
and a 2026 re-measurement of it would say nothing about a decision made in 2026-09.

The key is the figure as the reader reads it, with one spelling per unit
("30 metres" and "30-metre" both resolve to "30 m").

`HISTORICAL` is shared by "About the data", the map's texts, the README and the pages in
Spanish. A page can have a list of its own instead, in `PAGE_REGISTRIES`, and then only that
list counts for it and it counts for no other file. "How SensiSat works" needs that: it uses
bare numbers such as "50", and "37 %" for what a layer held one day. In the shared list they
would let anyone type today's share by hand on the other pages.
"""

from __future__ import annotations

#: figure -> what it is, and which analysis produced it
HISTORICAL: dict[str, str] = {
    # --- M0: the ladder of definitions, and the product that failed it -------
    "308 km²": "Dynamic World over Gran Canaria — the figure that disqualified it (M0, analysis 01)",

    # --- extent versus surface, both measured on the cadastre ------------------
    # Until 2026-12-24 the page set WSF Evolution's extent against GHSL's surface, and
    # read the difference between two products as sprawl (data-evaluation §3). On the 5 m
    # layer since 2026-12-25.
    "132 %": "Fuerteventura extent growth 1990-2015, on 30 m squares (analysis 22, docs/figures/data/m0_extent_surface_cadastre_5m.csv)",
    "167 %": "Fuerteventura built-surface growth over the same years (analysis 22, same file)",
    "38 %": "Gran Canaria extent growth 1990-2015 (analysis 22, same file)",
    "59 %": "Gran Canaria built-surface growth (analysis 22, same file)",
    "63 %": "Lanzarote extent growth 1990-2015 (analysis 22, same file)",
    "54 %": "Tenerife's extent growth 1990-2015 (analysis 22, same file)",
    "72 %": "Tenerife's built-surface growth 1990-2015 (analysis 22, same file)",

    # --- what the 5 m building layer does not draw ----------------------------
    "1.0 %": "registered buildings that cover no centre of a 5 m pixel, so not drawn: 4,776 of 474,292 "
             "(analysis 24, docs/figures/data/m0_buildings_not_drawn_5m.csv)",
    "2.5 %": "the same on La Gomera, 307 of 12,307 (analysis 24, same file)",
    "2.1 %": "the same on El Hierro, 150 of 7,164 (analysis 24, same file)",
    "5 m": "pixel size of the building layer (`LayerSpec.resolution_m`, issue #86)",

    # --- data-evaluation §10/§11: the cadastre's bucketed years ---------------
    "33.8 %": "share of dated buildings on the ten round-year buckets, in our layer, i.e. after the "
              "pre-1900 dates are clamped to 1900 (analysis 19)",
    "44.8 %": "share falling in 1981-2026, which contains no bucket at all (analysis 19)",
    "20,136": "buildings the REGISTER dates to exactly 1900, read from the raw feed without our clamp "
              "(analysis 20, data-evaluation §11)",
    "25,971": "buildings OUR LAYER dates to 1900: the register's 20,136 plus the pre-1900 dates that "
              "cadastre.py clamps to YEAR_MIN (analysis 19)",
    "5,835": "buildings the register dates before 1900, folded into 1900 by our clamp: 25,971 "
             "(analysis 19) minus 20,136 (analysis 20)",
    "1.9–2.4×": "1990 and 2000 against their neighbouring years in the register — rounding weakens "
                "after 1980 rather than stopping (analysis 19, docs/figures/data/m0_cadastre_year_histogram.csv)",
    # Two meanings, registered the way "2 %" was: the token is one, the measurements
    # are not, and a reader tracing provenance must land on the right one.
    "32 %": "buildings dated up to 1980 whose year is none of the ten round years, the five minor ones "
            "(1905 to 1945) or 1955 and 1965, which also stand out: 31.8 % "
            "(m0_cadastre_year_histogram.csv, analysis 19)",
    "7,000": "buildings a year in the register, 2004-2007: 6,986 (analysis 23)",
    "800": "the same for 2013-2022: 784 (analysis 23)",
    # Among the buildings dated up to 1980 only. Until 2026-12-24 the page gave the share
    # among ALL dated buildings, which ranks the islands by how new their buildings are.
    "72.8 %": "La Gomera, buildings dated up to 1980 that have one of the ten round years (analysis 23, docs/figures/data/m0_round_years_to_1980.csv)",
    "74.5 %": "La Palma, same measure (analysis 23)",
    "75.0 %": "El Hierro, same measure (analysis 23)",
    "58.4 %": "Gran Canaria, same measure (analysis 23)",
    "59.3 %": "Tenerife, same measure (analysis 23)",
    "64.2 %": "Lanzarote, same measure (analysis 23)",
    "63.7 %": "Fuerteventura, same measure (analysis 23)",
    "253": "La Graciosa's buildings dated up to 1980 (analysis 23, same file)",
    "92.9 %": "the share of those 253 with a round year (analysis 23)",

    # --- M0: real loss, which decided the growth-only encoding ---------------
    "0.017–0.052 %": "built-up loss per year, Copernicus change layers 2018-2021 and 2021-2024 (M0, analysis 13)",
    "0.060 km²": "built-up land LOST inside the Tajogaite lava flow, Copernicus Impervious Built-Up "
                 "Change 2021-2024 — the change layer, the one figure that measures the loss "
                 "(M0, analysis 16, docs/figures/data/m0_copernicus_tajogaite.csv)",
    "0.909 km²": "built-up inside the Tajogaite flow in the 2018 Impervious Built-Up STATUS layer, a "
                 "snapshot — quoted only to say it must not be subtracted from a later release "
                 "(M0, analysis 16, docs/figures/data/m0_copernicus_tajogaite.csv)",

    # --- M0: greenhouses, which decided the mask ----------------------------
    "9.5 %": "Gran Canaria's greenhouse parcels flagged by Copernicus Impervious Built-Up 2021 (M0, analysis 16)",

    # --- M3: the accuracy assessment, a dated result -------------------------
    # The page gives the judgements of September 2026 scored against the 5 m layer. Every
    # figure below is printed by `scripts/m3_rescore.py --from-counts`, from the first
    # reading, on the squares that make the same claim on the 10 m map they were drawn from
    # and on the 5 m one, unless it says otherwise. If more squares are judged, this block,
    # the page's Section 10 and Appendix C and `caption.recentBuildings` in
    # viewer/text.en.js change together.
    "120 m²": "median Canary cadastral building footprint, rounded: 119 to 121 m² depending on which "
              "outlines are counted (analysis 24 prints it)",
    "11 m": "the side of a square of 120 m², 10.95 m",
    "911": "30 m squares drawn for the second assessment (M3)",
    "838": "of those, judged with a clear answer (M3)",
    "815": "of the 838, those whose claim is the same on both maps: 554 + 104 + 81 + 76 (M3)",
    "23": "the rest of the 838, whose claim changed: 3 were empty, 11 new and 9 undated on the 10 m map (M3)",
    "81": "squares behind the 2015-2024 row, 57 new, 21 already standing, 3 with no building (M3)",
    "98 times in 100": "nothing built, 98.4 %, 545 of 554; and before 2015, 98.1 %, 102 of 104, in words (M3)",
    "1.1": "half-width of the 95 % interval on 'nothing is built here' (M3)",
    "2.7": "the same on 'built before 2015' (M3)",
    "70 times in 100": "the 2015-2024 class, 70.4 %, 57 of 81; and the undated class (a building of either age "
                       "is there), 69.7 %, 53 of 76, in words (M3)",
    "10.0": "half-width of the 95 % interval on the 2015-2024 class (M3)",
    "10.4": "the same on the undated class (M3)",
    "79 %": "share of the land the 5 m map calls built before 2015 that the 10 m map called so too, 79.1 % "
            "(m3_rescore_areas.csv) — also, separately, Lanzarote's built-surface growth 1990-2015 (analysis 22)",
    "21 %": "the rest of that land, unchecked, 20.9 % (M3) — also, separately, the squares new on both maps that "
            "already held a building in 2015 in the second reading, 20 of 94 (M3)",
    "75 %": "the share for the 2015-2024 class, 75.4 % (M3)",
    "25 %": "the rest of that land, unchecked, 24.6 % (M3)",
    "69 %": "the share for the undated class, 68.7 % (M3)",
    "25.9 ± 9.6 %": "squares new on both maps whose building already stood in 2015, 21 of 81, with its 95 % "
                    "interval (M3)",
    "30 %": "undated squares, on both maps, showing no building at either date, 23 of 76, 30.3 % (M3)",
    "95 %": "the confidence level of every ± on the page: 1.96 standard errors (scripts/m3_rescore.py)",
    "1.96": "the standard-error multiplier for that 95 % interval (scripts/m3_rescore.py)",
    "93.2 %": "lower end of the exact 95 % interval on the pre-2015 class, 102 of 104 (Clopper-Pearson, M3)",
    "99.8 %": "its upper end (M3)",
    "100 times in 100": "the most any accuracy can be, not a measurement",
    "96.8 %": "nothing-built class with its unsure squares all counted against the map (M3)",
    "98.4 %": "the same with all of them counted for the map (M3)",
    "89.5 %": "pre-2015 class with its unsure squares all counted against the map (M3)",
    "98.2 %": "the same with all of them counted for the map (M3)",
    "56 %": "2015-2024 class with its 20 unsure squares all counted against the map, 56.4 % (M3)",
    "76 %": "the same with all 20 counted for the map, 76.2 % (M3)",
    "52 %": "undated class with its 25 unsure squares all counted against the map, 52.5 % (M3)",
    "77 %": "the same with all 25 counted for the map, 77.2 % (M3) — also, separately, the 2015-2024 class in "
            "the second reading, 72 of 94, 76.6 % (M3)",
    "97 %": "undated cadastral outlines with no attributes at all, 4,948 of 5,103 (pre-launch review, "
            "2026-12-01, validation.md §6)",
    "228": "squares judged a second time: the 114 undated and 114 new-2015-2024 points, none from the "
           "two 98 % classes (M3, scripts/m3_recheck.py --compare)",
    "65 %": "undated class in the second reading, 51 of 78, 65.4 % (M3)",
    "35 %": "undated squares with no building in the second reading, 27 of 78, 34.6 % (M3)",
    # (The share of the layer's dated AREA before 2005 is generated on the page now:
    # it describes the layer and moves with a rebuild. The COUNT below is the raw
    # register's, measured by analysis 19, and does not.)
    "90 %": "share of the register's dated buildings dated before 2005, by count: 423,152 of "
            "469,189 (analysis 19, docs/figures/data/m0_cadastre_year_histogram.csv)",

    # --- M0: the ladder table itself. Each is the SOURCE product's own published
    #     total, not our layer's — which is why they differ from the generated
    #     figures in the same section, and why the page now says so.
    "469.5": "CORINE 2018 artificial surfaces, archipelago (M0, docs/figures/data/m0_corine_2018.csv; "
             "repeated by analysis 17, which gets 469.7)",
    "376.9": "WSF Evolution 2015 extent, archipelago (M0, analysis 01)",
    "341.5": "Copernicus Imperviousness 2024 sealed surface (M0, analysis 18)",
    "900 m": "width of the place in the figure on places without a year (scripts/layer_pictures.py, VILLAGE_M)",
    "259.3": "Copernicus Impervious Built-Up 2024 (M0, analysis 16)",
    "152.9": "GHSL built surface 2020 (M0, analysis 01)",
    "100.3": "HISDAC-ES cadastral footprint (Uhl et al. 2023, CC BY 4.0) — the published "
             "derivative, credited as such on the page, not our 10 m rasterisation, which "
             "reads higher (M0, analysis 08)",
    "4.7": "the spread across those seven products, 469.5 / 100.3 (M0)",
    "4.7×": "the same spread, written as a factor (M0)",

    # --- the cadastre's own counts -------------------------------------------
    "474,292": "buildings in the 88 Canary municipality feeds (analysis 20)",
    "46 years": "1981-2026, the span of the register with no bucket year in it (analysis 19)",

    # --- resolutions: a property of each source grid, not a measurement -------
    "10 m": "pixel size of WSF Tracker, Copernicus and our shared grid (sensisat/grid.py)",
    "30 m": "WSF Evolution pixel size — and M3's assessment unit, chosen to exceed geolocation error",
    "92 m": "GHSL's 3 arc-second cell measured at 28°N (sensisat/datasets/ghsl.py)",
    "100 m": "HISDAC-ES grid cell (Uhl et al. 2023; analysis 08 reads its 100 m rasters)",

    # --- the table that compares the original datasets (issue #123) ------------
    # What each producer says is quoted in data-evaluation §13. The percentages are analysis 29:
    # docs/figures/data/datasets_compared.csv, for all the islands together.
    "25 ha": "the smallest area that CORINE maps (its nomenclature guide, data-evaluation §13)",
    "20 m": "pixel size of Copernicus' layers of change (its user manual, data-evaluation §13)",
    "5 years": "the time between two dates of GHSL (sensisat/datasets/ghsl.py, EPOCHS)",
    "8 %": "paved road away from buildings that WSF Evolution marks, 7.6 % (analysis 29)",
    "45 %": "the same for Copernicus Imperviousness, 45.1 % (analysis 29)",
    "42 %": "the same for Copernicus Imperviousness, with the small roads whose surface OpenStreetMap does not "
            "give, 42.2 % (analysis 29) — also, separately, the violet land in the picture of the layer to 2015 "
            "within 15 m of a registered building, 42.3 % (analysis 29, datasets_page_claims.csv). Measure that "
            "again when the picture is drawn again",
    "0.2 %": "the same for WSF Tracker (analysis 29)",
    "26 %": "violet land in the picture of the layer to 2015 within 15 m of a surveyed greenhouse and of no registered "
            "building, 26.2 % (analysis 29, datasets_page_claims.csv). Why it is there is probable, not measured: "
            "96.2 % of it touches a square taken out as a greenhouse. "
            "Measure it again when the picture is drawn again",
    "2 %": "ground of the surveyed greenhouses that CORINE calls artificial, 2.0 %; it calls 93.4 % farmland "
           "(analysis 29)",
    "9 %": "the same ground, marked by WSF Evolution, 9.4 % (analysis 29)",
    "34 %": "the mean share of it that Copernicus Imperviousness calls sealed, 33.6 % (analysis 29)",
    "7 %": "marked by Copernicus Impervious Built-Up 2024, 6.7 % (analysis 29)",
    "15 %": "the mean share of it that GHSL calls built in 2020, 14.7 % (analysis 29)",
    "0.3 %": "covered by a building in the cadastre (analysis 29)",
    "50 m": "how far from a registered building a road is \"outside towns\" (analysis 29, NEAR_M)",
    # A bare number, so a test allows it in one sentence of the page and nowhere else.
    "2": "\"Only 2 violet spots are large enough to stand out in this picture\", of the building layer: 4,522 and 3,385 m², and the "
         "next one 683 (analysis 29, docs/figures/data/datasets_page_claims.csv)",

    # --- viewer/text.en.js: structural constants, not measurements ------------
    # The colour ramp for the sealed-surface layer runs over a percentage, so its
    # legend ends are the range of a percentage. Declared so the gate can see they
    # were looked at, and so nobody later "corrects" them.
    "1 %": "lower end of the sealed-surface legend — the range of a percentage (viewer) — also, separately, the "
           "registered buildings without a year, 5,103 of 474,292, 1.08 % (analysis 19)",
    "100 %": "upper end of the same legend (viewer)",
}

#: The figures of viewer/how-it-works.html. What decided each choice, as measured then.
#: Where the page says what the layers or the published files hold today, the number is
#: generated instead.
HOW_IT_WORKS: dict[str, str] = {
    # The same measurements as on the other pages.
    **{figure: HISTORICAL[figure] for figure in (
        "308 km²", "0.017–0.052 %", "5 m", "10 m", "1.0 %")},
    "15.1 %": "registered buildings that covered no centre of a 10 m pixel, so not drawn until 2026-12-25: 71,382 "
              "of 474,292 (analysis 24, docs/figures/data/m0_buildings_not_drawn.csv)",
    "4×": "how many times the buildings an old map with an old index reported when it read the 5 m file: 19.89 km² "
          "for 4.97 (Chrome on local copies, 2026-12-25, docs/viewer.md §7)",
    "37 %": "land with no known year in the settlement layer to 2015, as published on 2026-09-21, when "
            "the site said 43 % (docs/design/figure-provenance.md §1). The page also states today's "
            "share, which is generated",
    "43 %": "the same share in the raw WSF Tracker map of July 2016 (M0, analysis 03), which the site "
            "gave for our own layer until 2026-09-21",
    "0.13 MiB": "what the browser read of settlement-era-b/archipelago.tif to draw all the islands: 2 range "
                "requests, 128.6 KiB (Chrome's resource timings, local copy, 2026-12-25), the same at "
                "1280x800 and at 390x844 with 3 device pixels per CSS pixel. Again two requests, of 64 KiB each, "
                "on the file of the data update (Chromium, 1280x800, 2026-12-26)",
    "22 %": "how much larger the layer files became when the islands were joined, 33.9 to 41.5 MiB on "
            "2026-09-24 (docs/pipeline.md §7)",
    "5 %": "bytes saved by a sparse file, 1.435 against 1.513 MiB: Gran Canaria's building layer at 10 m, "
           "2026-09-20 (docs/viewer.md §3)",
    "8×": "the zoomed-out copy with 8 times fewer pixels in each direction, a property of the file (analysis 26)",
    "32×": "the one with 32 times fewer, the smallest in the file (analysis 26)",
    "1,400": "registry entries that a rule for every single number would have needed, estimated on "
             "2026-09-21 (docs/design/figure-provenance.md §3)",
    "1,000": "visitors a month that the hosting is designed for (decision 4)",
    "10,000,000": "reads a month that Cloudflare R2 gives free (its price list, read 2026-12-25)",
    "0.36": "dollars per million reads after those (the same price list)",
    "50": "reads of one visit: 4 to open the map, 17 to zoom in to a town, 17 for the other six layers and 12 "
          "for the GHSL slider. On a phone 40 (Chrome at 1280x800 and 390x844, local copy of the 5 m release, "
          "2026-12-25)",
    "200,000": "visits that the free reads cover: 10,000,000 / 50",
    "50,000,000": "reads of a million such visits: 1,000,000 x 50",
    "40,000,000": "of those, the ones to pay for: 50,000,000 - 10,000,000",
    "14.40": "dollars for them: 40 x 0.36",
    "100 MiB": "the most that publish.py agrees to publish by default (SIZE_BUDGET_MIB; --budget-mib overrides it)",
    "64": "JSON files that the map read before there was one index: a catalogue, 7 collections and 56 "
          "items (docs/design/scaling.md §1)",
    "248": "requests to a third party for the map's script before it was one file (docs/design/scaling.md §3)",
    "4,000": "GB a month in the comparison of hosts: ten million visits of 400 KiB (docs/design/scaling.md §2)",
    "255": "dollars for them on Amazon CloudFront, list price: the first 1,000 GB free, then 0.085 a GB "
           "(read 2026-09-20, docs/design/scaling.md §2)",
    "100 m²": "the area of a 10 m square, if it were one: the mistake that the sentence is about",
    "149.8 km²": "CORINE's artificial surfaces on Gran Canaria, 149.79 (M0, docs/figures/data/m0_corine_2018.csv)",
    "20": "km, the widest round view that the panel still counts on a window of 1280x800: 20 km was counted "
          "and 25 km was not (Chrome, 2026-12-25; the limit is NEAR_MAX_BLOCKS in viewer/count.js)",
    "15": "dollars a month for a flat plan of Amazon CloudFront (its price list, read 2026-12-25)",
}

PAGE_REGISTRIES: dict[str, dict[str, str]] = {"viewer/how-it-works.html": HOW_IT_WORKS}


def registry(surface: str) -> dict[str, str]:
    """The figures that this file may state without generating them."""
    return PAGE_REGISTRIES.get(surface, HISTORICAL)

"""Where every hand-written figure on the public page came from.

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
"""

from __future__ import annotations

#: figure -> what it is, and which analysis produced it
HISTORICAL: dict[str, str] = {
    # --- M0: the ladder of definitions, and the product that failed it -------
    "308 km²": "Dynamic World over Gran Canaria — the figure that disqualified it (M0, analysis 01)",

    # --- M0: extent versus surface, and how the gap reverses -----------------
    # Both columns are SOURCE products, raw, as M0 measured them; the page now says
    # so, and gives the published layer's growth beside them, generated.
    "11 %": "Gran Canaria extent growth 1990-2015, WSF Evolution raw 30 m product (M0, analysis 01)",
    "57 %": "Gran Canaria built-surface growth 1990-2015, GHSL (M0, analysis 01)",
    "400 %": "Fuerteventura extent growth 1990-2015, WSF Evolution raw 30 m product (M0, analysis 01) "
             "— mostly two single-year steps, see 58 %",
    "162 %": "Fuerteventura built-surface growth over the same period, GHSL (M0, analysis 01)",
    "58 %": "share of Fuerteventura's 1990-2015 WSF Evolution extent growth that arrives in the "
            "single years 1993-94 (+9.19 km²) and 1999-2000 (+10.29 km²), of +33.67 km² "
            "(docs/figures/data/m0_totals.csv, analysis 01; arithmetic in data-evaluation §3)",
    "169 %": "Fuerteventura's WSF Evolution extent growth 1990-2015 with those two steps taken out "
             "(m0_totals.csv, analysis 01; data-evaluation §3)",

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
    "37 %": "pre-1981 buildings carrying a genuine year rather than a bucket (analysis 19) "
            "— also, separately, the settlement layer's undated share as it stood on "
            "2026-09-21, quoted in figure-provenance as the value the page's typed 43 % "
            "was corrected to; that one coincides with undated_share() and is a record "
            "of the defect, not a live claim",
    "50.3 %": "La Gomera, share of cadastral dates in a bucket year (analysis 19)",
    "45.5 %": "La Palma, same measure (analysis 19)",
    "43.2 %": "El Hierro, same measure (analysis 19)",
    "35.4 %": "Gran Canaria, same measure (analysis 19)",
    "34.8 %": "Tenerife, same measure (analysis 19)",
    "24.9 %": "Lanzarote, same measure (analysis 19)",
    "19.0 %": "Fuerteventura, same measure (analysis 19)",

    # --- M0: real loss, which decided the growth-only encoding ---------------
    "0.017–0.052 %": "built-up loss per year, Copernicus change layers 2018-2021 and 2021-2024 (M0, analysis 13)",
    "2 %": "share of built pixels a growth-only view misplaces over forty years (M0)",
    "0.060 km²": "built-up land LOST inside the Tajogaite lava flow, Copernicus Impervious Built-Up "
                 "Change 2021-2024 — the change layer, the one figure that measures the loss "
                 "(M0, analysis 16, docs/figures/data/m0_copernicus_tajogaite.csv)",
    "0.094 km²": "all built-up land lost across the archipelago in the same change layer and period "
                 "(M0, analysis 16, docs/figures/data/m0_copernicus_loss_2021_2024.csv)",
    "0.909 km²": "built-up inside the Tajogaite flow in the 2018 Impervious Built-Up STATUS layer, a "
                 "snapshot — quoted only to say it must not be subtracted from a later release "
                 "(M0, analysis 16, docs/figures/data/m0_copernicus_tajogaite.csv)",

    # --- M0: greenhouses, which decided the mask ----------------------------
    "9.5 %": "Gran Canaria's greenhouse parcels flagged by Copernicus Impervious Built-Up 2021 (M0, analysis 16)",

    # --- M3: the accuracy assessment, a dated result -------------------------
    # Every M3 figure below is printed by `scripts/m3_score.py`, run on
    # docs/figures/data/m3_labels_30m.json (the first reading, the one published)
    # or m3_labels_30m_pass2.json (the second, a check), unless it says otherwise.
    "121 m²": "median Canary cadastral building footprint (analysis 20)",
    "911": "30 m squares drawn for the second assessment (M3)",
    "838": "of those, judged with confidence — the usable sample (M3)",
    "98 times in 100": "user's accuracy of the pre-2015 and not-built classes, 98.1 % and 98.0 %, in words "
                       "(M3, first reading — the only reading of these two classes)",
    "2.7": "half-width of the 95 % interval on 'built before 2015' accuracy (M3)",
    "1.2": "the same for 'nothing is built here' (M3)",
    "64 times in 100": "user's accuracy of the 2015-2024 class, 64.1 %, first reading (M3)",
    "9.9": "its 95 % interval half-width, 59 of 92 (M3)",
    "72 times in 100": "user's accuracy of the undated class — a building of either age is there — 71.8 %, "
                       "61 of 85, first reading (M3)",
    "9.6": "half-width of the 95 % interval on the undated class (71.8 %) and on the already-standing "
           "share (32.6 %), first reading (M3)",
    "95 %": "the confidence level of every ± on the page: 1.96 standard errors (scripts/m3_score.py)",
    "1.96": "the standard-error multiplier for that 95 % interval (scripts/m3_score.py)",
    "89.5 %": "pre-2015 class with its unsure squares all counted against the map, first reading (M3, "
              "validation.md §7)",
    "98.2 %": "the same with all of them counted for the map (M3)",
    "96.0 %": "not-built class with its unsure squares all counted against the map, first reading (M3)",
    "98.1 %": "the same with all of them counted for the map (M3) — it coincides with the pre-2015 "
              "class's own accuracy, 98.1 %",
    "97 %": "undated cadastral outlines with no attributes at all, 4,948 of 5,103 (pre-launch review, "
            "2026-12-01, validation.md §6)",
    "52 %": "2015-2024 class with its 22 unsure squares all counted against the map, first reading (M3)",
    "71 %": "the same with all 22 counted for the map (M3)",
    "54 %": "undated class with its 29 unsure squares all counted against the map, first reading (M3)",
    "79 %": "the same with all 29 counted for the map (M3)",
    "228": "squares judged a second time: the 114 undated and 114 new-2015-2024 points, none from the "
           "two 98 % classes (M3, scripts/m3_recheck.py --compare)",
    "74 %": "2015-2024 class in the second reading, 73.8 % (M3, pass 2) — a check, not published as a bound",
    "67 %": "undated class in the second reading, 67.1 % (M3, pass 2)",
    "32.6 ± 9.6 %": "squares dated 2015-2024 whose building already stood in 2015, 30 of 92, with its "
                    "95 % interval, first reading (M3)",
    "24 %": "the same share in the second reading, 26 of 107 (M3, pass 2)",
    "28 %": "undated 30 m squares showing no building at either date, 24 of 85, first reading (M3)",
    "33 %": "the same in the second reading, 28 of 85 (M3, pass 2)",
    # (The share of the layer's dated AREA before 2005 is generated on the page now:
    # it describes the layer and moves with a rebuild. The COUNT below is the raw
    # register's, measured by analysis 19, and does not.)
    "90 %": "share of the register's dated buildings dated before 2005, by count: 423,152 of "
            "469,189 (analysis 19, docs/figures/data/m0_cadastre_year_histogram.csv)",

    # --- M0: the ladder table itself. Each is the SOURCE product's own published
    #     total, not our layer's — which is why they differ from the generated
    #     figures in the same section, and why the page now says so.
    "469.5": "CORINE 2018 artificial surfaces, archipelago (M0, docs/figures/data/m0_corine_2018.csv, a "
             "one-off measurement whose script was not kept: data-evaluation.md §6f)",
    "376.9": "WSF Evolution 2015 extent, archipelago (M0, analysis 01)",
    "341.5": "Copernicus Imperviousness 2024 sealed surface (M0, analysis 18)",
    "259.3": "Copernicus Impervious Built-Up 2024 (M0, analysis 16)",
    "152.9": "GHSL built surface 2020 (M0, analysis 01)",
    "100.3": "HISDAC-ES cadastral footprint (Uhl et al. 2023, CC BY 4.0) — the published "
             "derivative, credited as such on the page, not our 10 m rasterisation, which "
             "reads higher (M0, analysis 08)",
    "4.7": "the spread across those six products, 469.5 / 100.3 (M0)",
    "4.7×": "the same spread, written as a factor (M0)",

    # --- the cadastre's own counts -------------------------------------------
    "474,292": "buildings in the 88 Canary municipality feeds (analysis 20)",
    "46 years": "1981-2026, the span of the register with no bucket year in it (analysis 19)",

    # --- resolutions: a property of each source grid, not a measurement -------
    "10 m": "pixel size of WSF Tracker, Copernicus and our shared grid (sensisat/grid.py)",
    "30 m": "WSF Evolution pixel size — and M3's assessment unit, chosen to exceed geolocation error",
    "92 m": "GHSL's 3 arc-second cell measured at 28°N (sensisat/datasets/ghsl.py)",
    "100 m": "HISDAC-ES grid cell (Uhl et al. 2023; analysis 08 reads its 100 m rasters)",

    # --- viewer/text.en.js: structural constants, not measurements ------------
    # The colour ramp for the sealed-surface layer runs over a percentage, so its
    # legend ends are the range of a percentage. Declared so the gate can see they
    # were looked at, and so nobody later "corrects" them.
    "1 %": "lower end of the sealed-surface legend — the range of a percentage (viewer)",
    "100 %": "upper end of the same legend (viewer)",
}

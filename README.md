# SensiSat

Mapping how built-up land in the **Canary Islands** grew from 1900 to today, from
open satellite and cadastral data (the cadastre is Spain's official property
register, which records every building's footprint and year), for researchers, conservation NGOs and planners.

The project is also a way to learn the geospatial domain properly, so the
documentation explains its terms rather than assuming them. If a word here is new,
`docs/concepts.md` defines it with a worked example.

**Every published figure, with the conditions under which it is true, is on the
public page: [sensisat.org/about-the-data.html](https://sensisat.org/about-the-data.html).**
The numbers below are M0's measurements of the *source* products (2026-09-19), except that of
WSF Tracker, which comes from the current build. None is the total of a layer SensiSat
publishes; the page states the difference.

**En español:** [el mapa](https://sensisat.org/es/) y
[la página sobre los datos](https://sensisat.org/es/about-the-data).

**How it is built, and why, is on a page for software engineers:
[sensisat.org/how-it-works](https://sensisat.org/how-it-works).** It has the whole system in
one diagram, and what we decided against.

## The finding that shapes everything else

There is no single number for "how much of the Canaries is built". Measured across
the archipelago by seven respected products:

<!--[[[cog
# The original datasets, not our layers. WSF Tracker is the one we move to a newer release,
# so its row is measured on the build; the others were measured once, in September 2026, and
# each must be in the registry, because the figure gate does not look inside this code.
from sensisat.provenance import HISTORICAL
for source, counts, value in [
    ("CORINE 2018", '"artificial surfaces", incl. quarries and sports grounds', "469.5"),
    ("WSF Evolution", "30 m pixels containing any settlement", "376.9"),
    ("Copernicus Imperviousness", "m² sealed by anything, incl. roads and paving", "341.5"),
    ("WSF Tracker", f"10 m pixels containing any settlement up to {f.tracker_until()}, many greenhouses included",
     km2(f.tracker_with_greenhouses(), 1)),
    ("Copernicus Impervious Built-Up", "10 m pixels containing buildings", "259.3"),
    ("GHSL", "m² of built surface", "152.9"),
    ("Spanish cadastre, as summarised by HISDAC-ES (Uhl et al. 2023, CC BY 4.0)", "building footprints", "100.3"),
]:
    if source != "WSF Tracker" and value not in HISTORICAL:
        raise ValueError(f"{value} is typed here and is not in sensisat/provenance.py")
    if source == "CORINE 2018":
        cog.outl("| source | what it counts | km² |\n|---|---|---|")
    cog.outl(f"| {source} | {counts} | {value} |")
]]]-->
| source | what it counts | km² |
|---|---|---|
| CORINE 2018 | "artificial surfaces", incl. quarries and sports grounds | 469.5 |
| WSF Evolution | 30 m pixels containing any settlement | 376.9 |
| Copernicus Imperviousness | m² sealed by anything, incl. roads and paving | 341.5 |
| WSF Tracker | 10 m pixels containing any settlement up to July 2026, many greenhouses included | 296.3 |
| Copernicus Impervious Built-Up | 10 m pixels containing buildings | 259.3 |
| GHSL | m² of built surface | 152.9 |
| Spanish cadastre, as summarised by HISDAC-ES (Uhl et al. 2023, CC BY 4.0) | building footprints | 100.3 |
<!--[[[end]]]-->

None of these is wrong. Each is a stricter idea of what "built" means, and they
sit in a consistent order. Choosing between them *is* the design of this project,
so every layer SensiSat publishes states which definition it uses.

An eighth product, Google Dynamic World, reported 308 km² for **Gran Canaria
alone** — more than double every artificial thing CORINE can find on that island.
It was disqualified, along with five other global candidates, in `docs/data-evaluation.md`.

## The data

Every layer is a file you can download, free and without an account, from
`data.sensisat.org`.
[**Get the data**](https://sensisat.org/about-the-data#data) links each one and says what
its pixel values mean and how to open it. Programs can start from the
[STAC catalogue](https://data.sensisat.org/catalog.json) (a standard way of listing map
files). [Found an error?](https://github.com/LucaLovagnini/sensi-sat/issues/new?template=report-an-error.yml)
Tell us.

## Where things are

| | |
|---|---|
| `docs/concepts.md` | the domain primer — raster, projection, extent vs surface, with reproducible figures |
| `docs/data-evaluation.md` | M0: every candidate dataset, tested, with a go/no-go and the number behind it |
| `docs/design/seam-harmonization.md` | why the 2015/2016 join is declared rather than blended |
| `docs/pipeline.md` | M2: the seven published layers, the shared grid, the QA gates |
| `sensisat/` | the package: dataset adapters, area maths, derivation, QA, catalogue |
| `scripts/analysis_*.py` | the M0 analyses — every number in the docs is reproducible from these |
| `scripts/build.py` | the M2 build: produce, check and catalogue the layers |

## Running it

```bash
pip install -e ".[zarr,dev]"
(cd viewer && npm ci)              # the map's packages; needs Node
python scripts/fetch_wsf_tracker.py   # one of the settlement maps, before the first build
python scripts/build.py --all      # seven layers x eight islands -> data/processed/
pytest                             # the tests, the map's own among them
```

[Node](https://nodejs.org/) runs the map's tests and builds its JavaScript file. The tests also
run in a fresh copy, without the build: the ones that read the map files skip and say so.
`CONTRIBUTING.md` says which versions, and what a fresh copy can and cannot check.

Downloads are kept under `data/`, which git does not track, except for the published statistics
and the sample of the accuracy assessment. `docs/figures/data/downloads.csv` lists every source
file behind the maps: its size, its SHA-256 (a fingerprint of the content), its date and its
address.

**Not every source can be downloaded again.** The same address gives the same file only where it
names a version: the other World Settlement Footprint maps, GHSL, HISDAC-ES and the datasets that
we compared and did not use. It does not for these:

- the Spanish cadastre, the crop maps and the protected areas: their addresses carry no date, and
  a new edition takes the place of the old one. Another edition gives other numbers;
- WSF Tracker: its producer deletes each release when the next one comes out;
- OpenStreetMap (the island outlines, and the roads used in one comparison): it gives the map of
  the day;
- the Copernicus layers and CORINE need an account. We do not know if a new order gives the same
  file.

Two sources need you before the first build:

- The Copernicus layers sit behind a free land.copernicus.eu account and have to be placed in
  `data/raw/hrl/` by hand.
- WSF Tracker, one of the satellite settlement maps: `scripts/fetch_wsf_tracker.py` saves the
  release that the build reads, while the producer still has it. After that, only a copy saved
  earlier will do, in `data/raw/wsf_tracker/`.

The build downloads the others itself.

## Status

M0 (data evaluation), M1 (which sources), M2 (the pipeline), M3 (accuracy assessment
against aerial photography), M4 (the viewer, live at sensisat.org),
M4b (the public page) and M4c (every published number accounted for) are complete.
Next is M5: a per-zone statistics panel, attribution, releases.

## Licence

Code: MIT (`LICENSE`). Published layers, statistics, evidence tables, documentation
and the public pages: **CC BY 4.0** (`LICENSE-DATA.md`, which also lists every
source's own terms and the attribution to give when reusing). Two things inside them
are not ours to license: the island outlines every layer is clipped to are
© OpenStreetMap contributors under the ODbL, and three documentation figures carry
Esri basemap imagery — `LICENSE-DATA.md` says what each requires.

There is deliberately no cloud infrastructure yet. The complete archipelago
timeline is a few megabytes, which a browser can read directly from static files —
so nothing here needs a tile server, and none is built until something does.

# Licence of the published data

The **published layers** (`data/processed/*.tif` and their STAC catalogue), the
**statistics** (`data/processed/statistics/`), the **evidence tables**
(`docs/figures/data/`), the **documentation** (`docs/`), the **public pages**
(`viewer/about-the-data.html`, `viewer/how-it-works.html` and the Spanish ones in `viewer/es/`) and
the **link-preview pictures** (`viewer/social-preview.png` and `social-preview-es.png`, drawn from
the building layer alone) are licensed under the

**Creative Commons Attribution 4.0 International (CC BY 4.0)**
https://creativecommons.org/licenses/by/4.0/

You may copy, redistribute, adapt and build on them for any purpose, including
commercially, provided you give appropriate credit, link to the licence and
indicate if changes were made. CC BY 4.0 also covers the *sui generis* database
right that applies to a dataset assembled in the EU. The software is licensed
separately (MIT, see `LICENSE`).

**Two exceptions, which are not ours to license:**

- **Third-party basemap imagery in three documentation figures.**
  `docs/figures/sensisat_preview.png`, `docs/figures/sensisat_change_preview.png` and
  `docs/figures/undated_pixels_gran_canaria.png` contain panels of Esri World Imagery
  and World Light Gray Canvas. Those pixels belong to Esri and its licensors (Esri,
  Vantor, Earthstar Geographics, HERE, Garmin, © OpenStreetMap contributors and the
  GIS user community); they are shown under Esri's terms for static maps, which
  require that credit, and are **not** covered by CC BY 4.0. Our own layers drawn
  over them are. Each image carries Esri's credit and this exclusion in its footer.
- **The island outlines** come from OpenStreetMap under the Open Database Licence;
  see the next section.

## Why CC BY 4.0

Every source below but one is attribution-only: none is non-commercial, and only
one carries a share-alike clause. A derivative may not drop a requirement its
inputs carry, so a public-domain dedication (CC0) is not available to us; a
share-alike licence (ODbL, CC BY-SA) on the whole would add an obligation that no
other source imposes and would make reuse harder for exactly the researchers and
NGOs the project is for. CC BY 4.0 is therefore both the floor and the fit — and it
is what most of the producers chose for their own data. Decided 2026-09-21; the
terms below were read at source that day.

**The exception: OpenStreetMap.** Every layer is clipped to island outlines from
OpenStreetMap (`sensisat/derive.py` `island_mask`; the polygons are fetched through
Nominatim by `sensisat/zones.py`). OpenStreetMap data is under the **Open Database
Licence (ODbL)**, which requires the credit "© OpenStreetMap contributors" wherever
the data, or something produced from it, is used, and has a **share-alike** clause
for *derived databases*.

**Decided 2026-12-22 (issue #40): the layers stay under CC BY 4.0, with the
OpenStreetMap credit.** The OpenStreetMap Foundation's guidelines treat a small,
one-off extraction as not *substantial*, and a raster image as normally a "produced
work", which may carry its own licence as long as it gives the credit. For the layers we use only
the outlines of the eight islands, only to cut data that comes from other sources,
and do not publish the outlines. This is our reading of the Foundation's
[community guidelines](https://osmfoundation.org/wiki/Licence/Community_Guidelines),
not legal advice: none of them discusses this exact use. Replacing the outlines with
an official Spanish boundary stays open for a later data update. Every published
collection carries OSM's terms, and anyone redistributing the layers should keep the
credit.

**The roads (since 2026-12-31, issue #123).** The roads of OpenStreetMap are used for one more
thing: to measure how much of them each original dataset marks, which gives the percentages for
roads in Table 3 of the page about the data (`scripts/analysis_29_compare_datasets.py`). No road is
in a published file. The credit is the same, "© OpenStreetMap contributors".

## Attribution — what to credit when you reuse SensiSat

Credit SensiSat and the sources. A complete attribution:

> SensiSat — urban expansion in the Canary Islands, 1900–2026, by Luca Lovagnini,
> CC BY 4.0, https://sensisat.org. Contains transformed data from:
> the Dirección General del Catastro (Spain), INSPIRE Buildings, accessed
> 2026-09-19 — derived from the cadastre, a transformation, not cadastral
> cartography or cadastral information; the World Settlement Footprint Evolution
> and WSF 2019 (DLR; Marconcini et al. 2021, doi:10.1553/giscience2021_01_s33) and the
> WSF Tracker (DLR and MindEarth, doi:10.5281/zenodo.20424536), CC BY 4.0;
> GHS-BUILT-S R2023A (Pesaresi & Politis 2023, European Commission, Joint Research
> Centre, doi:10.2905/9F06F36F-4B11-47EC-ABB0-4F8B7B1D72EA), CC BY 4.0; Copernicus Land Monitoring Service products (Imperviousness
> Density, Impervious Built-Up and its Change layers, CORINE Land Cover), © European
> Union, modified — not endorsed by the Union; Mapa de Cultivos and the Red Canaria
> de Espacios Naturales Protegidos, Gobierno de Canarias, CC BY 4.0. Island
> boundaries, and the roads behind the percentages of Table 3 of the page, © OpenStreetMap
> contributors, ODbL. The cadastral footprint total
> quoted on the page is from HISDAC-ES (Uhl et al. 2023), CC BY 4.0.

For a specific figure, also name the layer it comes from: the same word means
different quantities across layers (see the ladder of definitions on the page).

## The sources' own terms

| source | producer | terms, as published | what they require of us |
|---|---|---|---|
| Cadastre, INSPIRE Buildings | Dirección General del Catastro | *Licencia de acceso y uso de los servicios y conjuntos de datos INSPIRE*, v1.0, July 2016: bulk download for own use or for "nuevos productos de valor añadido … siempre que ésta sea transformada"; public use **including commercial** of transformed information; the **original** files may not be redistributed; the transformed work's rights belong to its author; the product must **not be identified as "cartografía catastral", "información catastral"** or equivalents; source and access date to be cited | our layer is a 10 m raster transformation of the building footprints and years — never the GML; we call it "derived from the Spanish cadastre", never cadastral cartography or cadastral information; credit the Dirección General del Catastro with the access date, **2026-09-19** (all cadastre files in `data/raw/manifest.json`, from which the catalogue reads the date, and in the list in git, `docs/figures/data/downloads.csv`) — on the page, in the map's footer, in the link-preview picture and in every STAC collection |
| HISDAC-ES | Uhl, Royé, Burghardt, Aldrey Vázquez, Borobio Sanchiz & Leyk (2023), figshare, doi:10.6084/m9.figshare.22009643 | CC BY 4.0 | attribution with the requested citation — it is the source of the cadastral footprint total (100.3 km²) on the page and in the README, and of the M0 cadastre analyses; no layer is built from it |
| WSF Evolution, WSF 2019 | DLR | CC BY 4.0; until its own paper is out, "please refer to Marconcini et al., 2021": Marconcini, M., Metz-Marconcini, A., Esch, T. & Gorelick, N. (2021), *Understanding Current Trends in Global Urbanisation – The World Settlement Footprint Suite*, GI_Forum 2021(1), 33–38, doi:10.1553/giscience2021_01_s33 | attribution with the requested citation |
| WSF Tracker | DLR + MindEarth | CC BY 4.0 (Zenodo record 10.5281/zenodo.20424537); "cite the WSF Tracker and acknowledge MindEarth" | attribution with the dataset's DOI (doi:10.5281/zenodo.20424536 stands for every release), MindEarth named |
| GHS-BUILT-S R2023A | European Commission, JRC | European Commission reuse notice — "reuse is authorised, provided the source is acknowledged", implemented by CC BY 4.0; requested citation Pesaresi, M. & Politis, P. (2023), doi:10.2905/9F06F36F-4B11-47EC-ABB0-4F8B7B1D72EA | attribution with the requested citation |
| Imperviousness Density, Impervious Built-Up (+ Change), CORINE Land Cover | Copernicus Land Monitoring Service / EEA | Regulation (EU) No 1159/2013: free, full and open access, provided users inform the public of the source, **state clearly if data has been adapted or modified**, do not convey official endorsement by the Union, and acknowledge the data remain the property of the Union | attribution; "modified"; no implied endorsement |
| Mapa de Cultivos; Red Canaria de Espacios Naturales Protegidos | Gobierno de Canarias (SITCAN open data) | CC BY 4.0; "Fuente: Gobierno de Canarias" | attribution |
| Island boundaries | © OpenStreetMap contributors, via Nominatim | Open Database Licence (ODbL) | the credit "© OpenStreetMap contributors" wherever the layers are shown or shared; share-alike for a derived database, which we judge these layers are not (above) |
| Roads, for the percentages of Table 3 of the page | © OpenStreetMap contributors, via Geofabrik | Open Database Licence (ODbL) | the credit "© OpenStreetMap contributors"; no road is in a published file |
| Dynamic World | Google, with the National Geographic Society and the World Resources Institute | CC BY 4.0; "This dataset is produced for the Dynamic World Project by Google in partnership with National Geographic Society and the World Resources Institute."; requested citation Brown, C.F., Brumby, S.P., Guzder-Williams, B. et al. (2022), *Dynamic World, Near real-time global 10 m land use land cover mapping*, Sci Data 9, 251, doi:10.1038/s41597-022-01307-4 | quoted once on the page (the figure that excluded it); no layer uses it |

**Imagery used to check the layers and shown under them. Two crops are redistributed.**
IGN's PNOA orthophotos (Instituto Geográfico Nacional de España, CC BY 4.0, credited
as "CC BY 4.0 scne.es" in the services' own metadata) are the reference for the
accuracy assessment and two of the map's basemaps. The default basemap is the grey map
of IGN's *Mapa Base de España* (layer `IGNBase-gris` of its service `ign-base`), also
"CC BY 4.0 scne.es", with no conditions on its use ("No se aplican condiciones"). The
map draws it over white, so it looks paler than IGN publishes it: that is the only
change. Behind the photographs, the sea and other countries are a picture by NASA, which
IGN's service adds. None of these is part of the published
data; the map credits each one, in its provider's own words, while it is on screen.
IGN's [licence](https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf)
asks for the credit to be legible and beside the map (all read on 2026-12-26).
The page about the data shows two small PNOA photographs (`viewer/pictures/place.jpg` and
`years-place.jpg`), under their own CC BY 4.0 and with the credit beside each. The three
other `years-*.jpg` pictures are drawn over the second one, from WSF Evolution (DLR,
CC BY 4.0) and from our layers. The rest are drawn from our layers.

**The map's own code** bundles open-source JavaScript (OpenLayers, BSD-2-Clause;
geotiff.js, MIT; and their dependencies). Their licence notices are shipped beside
the site as `THIRD-PARTY-NOTICES.txt`, written by `scripts/publish.py`.

## Not legal advice

These are the terms as read on 2026-09-21 at the producers' own pages (Dynamic World,
HISDAC-ES and the basemap providers' strings on 2026-12-01, the requested citations on 2026-12-26), recorded so that a
reuser can check them rather than trust us. They may change; the sources' pages are
authoritative.

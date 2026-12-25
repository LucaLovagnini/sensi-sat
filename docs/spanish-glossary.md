# The words of the Spanish pages

One table, settled before the pages were translated (issue #80). It answers one question:
which Spanish word stands for this English one, and why that one. Use the word in the table
every time, on the map, on the page and in the tables. A second word for the same thing makes
a reader look for a second meaning.

Three rules come before the table:

- **A word that has a legal meaning is used only with that meaning.** The readers are planners,
  researchers and conservation organisations. They know what the cadastre and the planning law
  call things, and they will quote us.
- **Impersonal, and "usted"** where the reader is addressed. "No se sabe", not "no sabemos".
- **Official Spanish names** where there is one: of an institution, a product, a menu.

## The two measures

"Superficie" means both *area* and *surface* in Spanish, and the page rests on the difference
between extent and surface. So "superficie" is never written alone.

| English | Spanish | why |
|---|---|---|
| extent | extensión | how much land has something built on it |
| surface | superficie cubierta | how many square metres are really covered. Not "superficie construida", below. Not "superficie ocupada" either: "ocupación del suelo" is the Spanish name of land cover, which is closer to extent |
| area (a quantity, in km²) | área, or "km²" | the neutral word, for either of the two |

## Words with a legal meaning
<!-- figures: external:the three laws linked in the table, as consolidated in the BOE; external:the methodology note of the cadastre @ 2026-12-25 -->

| word | what it means in law | what we do |
|---|---|---|
| superficie construida | the floor area of a building inside its outer walls, every storey counted ([RD 1020/1993](https://www.boe.es/buscar/act.php?id=BOE-A-1993-19265), rule 11.3). A block of five storeys has about five times the area it covers | never used. Our layers measure the ground, not the floors |
| suelo urbano, suelo urbanizado | a class given by the plan, to land with road access, water, sewers and electricity ([Ley 4/2017](https://www.boe.es/buscar/act.php?id=BOE-A-2017-10295), article 46) | never used for what a satellite sees |
| asentamiento | in the Canaries, a category of rural land: "suelo rústico de asentamiento rural" and "de asentamiento agrícola" (the same law, articles 34 and 35) | never used, although "asentamiento" is the literal translation of *settlement*. "Zona construida" says the same and belongs to no plan |
| edificado, edificabilidad | what a plot may hold or already holds, in floor area | only "edificio", for a building |
| Registro (de la Propiedad) | another institution: it proves who owns a property. The cadastre's law keeps the two apart ([RDL 1/2004](https://www.boe.es/buscar/act.php?id=BOE-A-2004-4163), article 2) | English says "the register"; Spanish says "el Catastro" every time |
| reforma integral, rehabilitación integral | works so large that the cadastre changes the year of the building | the cadastre's own words: its map is called "Fecha de construcción o reforma integral" |
| cartografía catastral, información catastral | official products of the Dirección General del Catastro | only to say that our layer is neither, as its licence asks |

## The rest

| English | Spanish | why |
|---|---|---|
| built or comprehensively rebuilt | construido o reformado integralmente | the cadastre's words. *Rebuilt* and *renovated* are both "reformado integralmente" |
| construction year | año de construcción | the cadastre's name of the field |
| cadastre | el Catastro | with a capital, as the institution writes it |
| settlement (a place) | zona construida | see "asentamiento" |
| settled land | terreno en zonas construidas | |
| built-up land | suelo construido | an ordinary phrase, and no class of the planning law |
| sealed surface | suelo sellado | the term of the [European Environment Agency](https://www.eea.europa.eu/es/help/preguntas-frecuentes/que-es-el-sellado-del) and the Commission ("sellado del suelo"). It also keeps "superficie" for the other measure |
| greenhouse | invernadero | the word of the Mapa de Cultivos, whose column says "Invernadero" |
| artificial surfaces (CORINE) | «superficies artificiales» | the name of the class in Spain. In quotation marks, always |
| dataset | conjunto de datos | |
| layer | capa | |
| outline | contorno | |
| undated, no year | sin año | |
| round year | año redondo | |
| aerial photograph | fotografía aérea | clearer than "ortofoto" for most readers |
| basemap | mapa de fondo | |
| lava flow | colada | the word used in the Canaries |
| village (Todoque) | barrio | it was a "barrio" of Los Llanos de Aridane |
| how often it is right | cuántas veces acierta | "precisión" and "exactitud" are two different things in statistics, and neither is needed |
| estimate, interpolated | estimación, interpolado | |
| equal-area projection | proyección equivalente | the name in Spanish cartography |
| Section, Table, Figure, Appendix | sección, tabla, figura, anexo | in small letters inside a sentence, as the RAE writes them |
| QGIS menus | Capa → Añadir capa → Añadir capa ráster… | from the Spanish translation that QGIS ships |

## The seven layers

| English | Spanish |
|---|---|
| Buildings, dated (cadastre) | Edificios con su año (Catastro) |
| Settlement extent to 2015 | Zonas construidas hasta 2015 |
| Settlement extent 2016 → | Zonas construidas, 2016 → |
| Covered agriculture (greenhouses) | Invernaderos |
| Sealed surface, 2024 | Suelo sellado, 2024 |
| Built surface trend (GHSL) | Superficie cubierta por edificios (GHSL) |
| Built-up gained and lost | Suelo construido ganado y perdido |

"Zonas construidas desde 2016" would be shorter and wrong: the layer starts with everything
that was already standing in July 2016.

## Numbers
<!-- figures: external:RAE, Diccionario panhispánico de dudas, "números" and "porcentajes" @ 2026-12-25 -->

A comma for decimals, a space before "%", and a narrow space that does not break for thousands,
from five digits up, as the [RAE](https://www.rae.es/dpd/n%C3%BAmeros) recommends. A full date
stays as 2026-09-19, which is how the generated figures print it.

# Step 3 — Bottom cover and layers

Tab **3 · Bottom cover & layers** of the app. It gives spatial properties to the nodes of the grid made in step 2: bed friction, erodibility (non-erodible layer) and grain size. The panel is `xbsetup/layers_tab.py`; the computation is the layer engine in `xbsetup/grid/layers.py`.

## Workflow

1. Generate the grid in **2 · Grid**. The panel shows which grid it uses (**Check grid from step 2** refreshes it).
2. Add the sources, as for the elevation sources of step 1:
   - **Read example folder** adds every vector or raster under the folder, except `Topography/` (e.g. `Bottom_Cover/`, `Non_Erodible/`);
   - **Data paths**, one per line, for files in the workspace;
   - **Upload files** + **Import uploads**. For a Shapefile upload `.shp`, `.shx`, `.dbf` and `.prj` together, or a ZIP.
3. For a polygon file (GeoPackage, GeoJSON, Shapefile) choose:
   - **Layer**, when the GeoPackage holds more than one;
   - **Classes**: the attribute with the class codes (e.g. `CLASSE`);
   - **Names**: an optional attribute with readable names (e.g. `DESCRIZIONE`), shown next to the codes and in the map legend.
4. Tick what the map assigns. **Bed friction** is ticked by default (Manning n, Chézy C, cf or Nikuradse ks: one type for the whole model). **Erodibility** and **Grain size D50 / D90 (mm)** are optional: a habitat atlas is usually only a roughness map.
5. Type a value for each class. The **Base value** row applies to everything not defined: the classes left empty and the nodes that no polygon covers (land, harbour basins, sea beyond the map). For friction it starts at a typical sandy-bed value (Manning 0.02, Chézy 55, cf 0.003, ks 0.01 m). **Check it for your site.** If the base value is cleared, every class needs a value and the polygons must cover the whole grid.
6. **Interpolate layers on the grid**, check the maps, then **Export grid with layers** (map format PNG 300 dpi, PDF or SVG).

## Only the classes in the area

Before the classes are listed, each polygon file is clipped to the working area:
- the **grid footprint** (its boundary nodes, buffered by 1 m), when a grid exists;
- otherwise the **AOI** loaded in step 2;
- otherwise the whole file is listed, with a note.

Polygons outside the area, and classes that only occur there, are not listed and need no value. The interpolation applies the same clip, so the table and the layers always see the same classes. The source note gives the count, e.g. "32 of 62 polygons inside the grid footprint". When the grid changes, the list is refreshed; values already typed are kept for classes that are still present.

## Repairs and checks

- Z coordinates are dropped. Invalid polygons (self-intersections, bow-ties) are repaired with GEOS `make_valid`, keeping only the polygonal part. The note reports how many were repaired.
- Nodes on a polygon boundary count as inside. If two overlapping polygons give a node different values, processing stops unless **Overlaps** is set to **Last polygon wins**.
- Values must be positive (friction, D50, D90). D90 ≥ D50 is required for every class and for the base value.
- Erodibility uses two states: **Erodible · 200 m** or **Non-erodible · 0 m**. These are the erodible sediment thickness (`ne_layer`) above a hard layer: 0 m for rock, or seagrass on matte if it is treated as fixed.
- Rasters give one property each, sampled bilinearly or by nearest node; an optional NoData value fills the holes.

## Example: the Liguria habitat atlas

`Atlante_Habitat_Marini_2020.gpkg` holds one layer (`V_ATL_HAB_MARINI_2020`, EPSG:7791, 62 polygons) with the fields `CLASSE` (10 codes) and `DESCRIZIONE`. One polygon is invalid and is repaired on reading.

On the Liguria test grid (2–20 m spacing, cell aspect 1:3, 352 × 290 cells) the clip keeps 32 polygons and 9 classes; `cyl` (Caulerpa cylindracea) is outside. The classes are read as `CLASSE`, with names from `DESCRIZIONE`.

## Output

The bundle adds to the files of step 2 (see [grid_and_layers.md](grid_and_layers.md#output-and-interface-to-the-next-steps)):

| File | Content |
|---|---|
| `layers/<file>_manning.grd` (or `_chezy`, `_cf`, `_nikuradse`) | friction on every node, same layout as `bed.dep` |
| `layers/<file>_non_erodible.grd`, `_D50.grd`, `_D90.grd` | when ticked; diameters in metres |
| `layers/<file>_<property>_classes.json` | the class table: value of every class, base value, polygons used |
| `layers/<file>_cover.grd` and `.json` | the cover class of every node (0 = not covered) and the legend: code, class, name. XBeach does not read it; it is kept to relate the results to the cover map |
| `spatial_params.json` | e.g. `bedfriction = manning`, `bedfricfile = layers/<file>_manning.grd`; `struct = 1`, `ne_layer = …` with erodibility |
| `figures/layers.*` | the cover-class map with its legend and a map of each property, at a full page width (7.2 in) |

D50/D90 are kept as layers; the run-package step will turn them into XBeach sediment classes.

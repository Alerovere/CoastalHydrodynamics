# Step 2 — Grid

Tab **2 · Grid** of the app. Bottom cover and the other spatial layers have their own tab, **3 · Bottom cover & layers**: see [bottom_cover.md](bottom_cover.md). The layer engine (`xbsetup/grid/layers.py`) is described at the end of this page.

The functions live in `xbsetup/grid/*.py`; the panel only collects choices. The functions live in `xbsetup/grid/*.py`; the panel only collects choices.

## Workflow

1. Press **Load synthetic example**, or enter a GeoTIFF and press **Load footprint**, or load the project exported by step 1 (**Load project from Topobathymetry**). The raster needs a declared CRS and consistent elevations in metres. For a geographic raster specify a projected metric working CRS. You can invert positive depths and apply a vertical offset; no automatic vertical-datum transformation is made.
2. Choose the offshore side by clicking one of the four blue sides or from the menu. The side with the lowest median elevation among the available samples is suggested: it is a suggestion to check. Red = selected side; red dot = origin; arrow = sea → land direction. `alfa` is the counter-clockwise angle from East of the landward axis, **not** the nautical wave direction. It can be overridden numerically: the rectangle is recomputed to contain all the data.
3. Choose a rotated rectilinear or a smooth curvilinear grid, the alongshore step and the **cross-shore spacing** (next section). Curvilinear steps are nominal and the actual spacings appear in the report.
4. Generate and check the preview, node count, angles, spacings and NoData. By default missing nodes block the export. For example, with the 5 m demo explicitly choose **Bounded nearest (explicit)**, maximum distance **5 m**, to fill only the outer edge between pixel centres and corners. With real data check the coverage; the rectangle can include areas without data, even large ones. Filling does not replace missing topobathymetry.
5. Go on to tab **3 · Bottom cover & layers** for friction, erodibility and grain size; it uses this grid.
6. Give the run a name and choose the output folder. Each export creates a unique subfolder, never overwriting earlier ones.

### Grid types

- **Rotated rectilinear**: the minimum rotated rectangle around the data footprint, with the offshore side you choose.
- **Curvilinear, gentle bend in the rectangle**: the same rectangle with one smooth low-frequency bend towards the shoreline trend; cell angles within 3° of 90°. It does not follow the coastline in detail.

### Cross-shore spacing

Two modes, for both grid types:

- **Finer around the coast and islands** (default). The minimum cell (e.g. 2 m) is used wherever the bed lies between two elevations (default −5 to +5 m): on the mainland shore and around every island or shoal. Away from these bands each cell is larger than the previous one by the growth per cell (default 1.05 = +5 %, at most 1.10, so there are no jumps between neighbouring cells), up to the maximum cell, seaward and landward; between an island and the mainland the cells grow and shrink again. If the domain is too short for the maximum cell at that growth, the status line says so. Setting both elevations to 0 refines only at the shoreline. Bands are padded by three minimum cells, and the curvilinear grid scales its steps so that no physical step in the band exceeds the minimum cell. The bands found are recorded in the manifest (`fine_band_intervals_m`) and drawn on the maps.
- **Fine from a Z threshold to the land side, growing offshore.** The fine step is used from the first point where the bed reaches the threshold (default −5 m) all the way to the landward side, high ground included; offshore the step grows gradually to the offshore step. Equal fine and offshore steps give a uniform grid.

In a structured grid every cross-shore line shares the same spacing, so a band found anywhere alongshore (an island, say) is fine along the whole grid.

### Cell shape

With **Limit cell elongation** (on by default, 1:3) no cell is more than the chosen number of times longer than wide. In a structured grid every column has the same cross-shore width along the whole coast and every row the same alongshore length at every distance, so a single alongshore step cannot match both 2 m cells near the coast and 20 m cells offshore. The app therefore sets the alongshore step to the geometric mean of the smallest and largest cross-shore cells and, if needed, reduces the largest cell to smallest × ratio². Example data, 2 m minimum cell: 1:4 → 8 m alongshore, 32 m maximum, 73,803 nodes; 1:3 → 6 m and 18 m, 102,723 nodes; 1:2 → 4 m and 8 m, 181,376 nodes; without the limit (10 m alongshore, 20 m maximum) 61,075 nodes with 2 × 10 m cells near the coast. The real cell sizes are then measured and, where the curvilinear warp makes cells smaller or uneven, the alongshore step (and if needed the largest cell) is reduced and the grid generated again, so the limit holds on the actual cells. The curvilinear grid scales all its steps down so that no physical step exceeds the request (on the example data the finest cells become 1.5 m instead of 2 m), so at 1:3 it needs more nodes than the rectilinear grid (168,100 against 102,723). The most elongated cell is reported in the status line and on the maps. Untick the option to set the alongshore step by hand.

### Maps

The preview in the tab and the exported maps share one style:

- elevation colours centred on 0 m, with the **−5 to +5 m band filling half of the colour scale**, so it stays readable when the land rises tens of metres or the sea is deep;
- contours at −5 m (dashed), 0 m (solid) and +5 m (dotted);
- the coastline from step 1 (magenta dash-dot) when the grid comes from a step 1 project;
- the limits of the fine-step bands (dotted), the offshore boundary (crimson) and the sea → land direction.

Every export writes `figures/grid_overview.png` (300 dpi), `.pdf` or `.svg` (choose **Map format**). It is a publication-ready figure at full page width (7.2 in), with English labels: A the whole footprint with every n-th grid line, B and C zooms near the coast and offshore with every cell and the median cross-shore step, the colour bar, and a footer with the grid quality and a note when steps are finer than the source raster. With layers, `figures/layers.*` shows them with the same contours. `preview.png` is a quick look.

The **Site / run ID** at the top of the app names the exports of every step and titles the maps.

### Layer engine (used by step 3)

The sections below describe the rules of the layer engine. Step 3 builds the same specifications from its class tables; the old in-panel layer editor of step 2 is no longer shown.

### Layer example

The files in `examples/grid_demo/` are **entirely synthetic** and can be recreated with `create_demo.py`:

| Type | File | Settings |
|---|---|---|
| Manning | `examples/grid_demo/manning_demo.tif` | units `s m^-1/3`, bilinear, explicit NoData value 0.025 if needed at the edge |
| non_erodible | `examples/grid_demo/non_erodible_demo.geojson` | non-erodible (0 m) inside, erodible (200 m) outside; explicitly enable the outside value |
| Polygon classes | `examples/grid_demo/classes_demo.geojson` | choose `class_name` (text) or `code` (number); assign Manning values or erodible thickness in the table |

`non_erodible` holds the **erodible thickness**. In the class or uniform-value panel you pick one of two states: **erodible = 200 m**, **non-erodible = 0 m**. The same choice applies to any value outside the polygons; units of the non-erodible panel are fixed to metres. The 200 m value is the available thickness defined for this configuration; it is not a measured depth of the substrate. For D50/D90 and Nikuradse the units can be `m` or `mm`, converted to metres. D90 must be at least D50. Only one friction type (Manning/Chezy/cf/Nikuradse) can be active.

### Values per GeoJSON class

Each layer has its own table: the same GeoJSON can therefore be added several times, with independent assignments. **There is no predefined list of Manning classes:** row names and count are read from the chosen attribute of the GeoJSON actually loaded. Classes can be text or numbers; the number of features in the file is shown for each class. Numeric fields start **empty**, and the erodible-thickness menus require an explicit choice: every assignment is needed before interpolating. Both point and comma are accepted as decimal separator. A missing/null attribute also appears as a class to assign explicitly. Manning must be positive. For non_erodible each class of the file is mapped to **erodible (200 m)** or **non-erodible (0 m)**, whatever that class is called in the file.

The table refers to values in the layer's **input units**. Changing layer type or units clears the values so they must be assigned again. Changing file or attribute rereads the classes; if the GeoJSON changes on disk it must be reloaded. Classes without a value, new classes or non-finite assignments block processing. The value outside the polygons is a separate choice and does not replace missing class assignments.

If the GeoJSON has no attributes, the panel suggests **Uniform value inside**; alternatively add a class attribute to the file. If it already holds the physical coefficients, choose **Direct numeric attribute** and enter that field.

Class values are assigned to the nodes inside the polygons without smoothing the boundaries. The bilinear/nearest menu only concerns rasters. Tables are stored in the manifest and in `layers/<name>_classes.json`, together with units, conversions and the explicit outside value.

### Grain size from GeoJSON

Choose the **Grain size (D50 and D90)** type, enter a polygon GeoJSON, press **Read GeoJSON and classes** and choose the class attribute. Each class has two mandatory fields, D50 and D90. The initial unit is `mm`, changeable to `m`; both are converted to metres on export. `D90 ≥ D50 > 0` is required for every class. If you enable the value outside the polygons, also enter a valid outside D50/D90 pair.

One panel entry produces two aligned layers: `<name>_D50.grd` and `<name>_D90.grd`, with their class tables and NetCDF variables. A second D50 or D90 cannot be added to the same model. For separate rasters the single D50 and D90 types remain available. The run-package step will translate the spatial diameters into a consistent XBeach configuration of sediment classes and distributions: step 2 keeps the properties without inventing `D50file`/`D90file` parameters.

Vegetation is not part of this step and will be handled separately.

## Geometry and limits

The footprint is the convex hull of the valid pixels, taken up to their corners, without dropping small isolated parts. The minimum rotated rectangle offers four sides; once the offshore side is chosen, the whole footprint stays inside the grid. No domain is clipped along the coastline. Holes and indentations of the raster can therefore produce NoData in the rectangle: they are highlighted and the export is blocked. Bilinear interpolation can produce missing nodes near NoData pixels too. Nearest filling is voluntary, bounded in metres and recorded in the manifest.

The curvilinear grid describes a **simple sea-land front**, with smooth deformation and fixed rectangular sides. It is not a multi-block generator for archipelagos: it needs a sea-land crossing on at least 70% of the profiles and checks convex cells, positive areas, angles within 3° of 90° and step transitions. It may reduce the curvature to meet these constraints; the report gives amplitude, error with respect to the shoreline profile and multiple crossings. For complex geometries choose the rectilinear grid or revise the domain.

Rasters and polygons are sampled at the **true 2D node coordinates**, transforming CRSs when needed. The curvilinear grid is never treated as an affine raster. Performance depends on raster size, nodes and number of polygons; the node limit prevents accidentally huge grids. The curvilinear grid uses a low-frequency fit and does not reproduce every coastal detail.

## Output and interface to the next steps

- `x.grd`, `y.grd`, `bed.dep` and `layers/*.grd`: matrices with `ny+1` rows by `nx+1` columns; elevations positive up.
- `grid_and_layers.nc`: 2D coordinates and aligned layers; `grid.geojson` and `preview.png` for checking.
- `manifest.json`: sources, CRS, choices, generation origin/angle, quality and fills.
- `layers/<name>_classes.json`: class attribute and assignment table, when used.
- `spatial_params.json`: contract for the `params.txt` assembler of step 4, including hints for friction and `ne_layer`.

Exported coordinates are already in the projected CRS and already rotated: use `xori=0`, `yori=0`, `alfa=0` in the XBeach parameters, avoiding a second rotation. The real geometric origin and angle stay in the manifest. The bundle is spatial only: **it is not yet a complete run**. Start/end dates and forcing will come from step 4 (Forcing); the complete `params.txt` and the launch scripts will be produced by step 5 (Run package). Spatial D50/D90 are kept as layers; their translation into sediment classes and distributions depends on the run-package configuration.

## Checks

```bash
python -m unittest discover -s tests -v
```

References: [XBeach coordinates](https://xbeach.readthedocs.io/en/latest/xbeach_manual.html#coordinate-system), [manual and parameters](https://xbeach.readthedocs.io/en/latest/xbeach_manual.html).

## Import from step 1

The **Topobathy project** field accepts the folder exported by step 1 or its `grid_input.json`; the app fills it automatically after each step 1 export. It loads `topobathy.tif`, `AOI.geojson` and the CRS together. The AOI determines the rotated envelope of the structured grid; any nodes outside the AOI are counted in the report. The AOI is also saved in the step 2 bundle. A project with missing elevations inside the AOI is blocked. For nodes on the raster/AOI edge, the explicit bounded nearest fill of the panel stays available.

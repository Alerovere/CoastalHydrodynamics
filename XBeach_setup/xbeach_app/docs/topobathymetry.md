# Step 1 — Continuous topobathymetry and AOI

Tab **1 · Topobathymetry** of the app. The panel only collects choices; reading, transformations, interpolation and export live in `xbsetup/topobathy/*.py`.

## Loadable data and elevation selection

You can enter paths inside the workspace, add several files, or upload them from the panel. Uploads are saved in unique subfolders of `uploads/` in the workspace. For large files, copy them into the workspace and use paths: browser uploads are limited to 512 MB per operation. Shapefiles need at least `.shp`, `.shx`, `.dbf` and `.prj` together, or a ZIP with the components.

| Source | Available selections |
|---|---|
| Raster GeoTIFF/TIFF, ASC, VRT, IMG | band, elevation units, sign, vertical offset |
| GeoJSON, GPKG, Shapefile, KML | layer, elevation field **or** geometry Z **or** constant value |
| Points / multipoints | elevation in the chosen attribute or Z coordinate |
| Lines / multilines / contours | elevation in the chosen attribute, Z interpolated along the line, or constant |
| Uniform-elevation polygons | numeric field or constant, sampled inside the polygon |
| CSV, XYZ, TXT | header, X/Y/Z columns and original CRS of the coordinates |

LiDAR DTM rasters are supported. LAS/LAZ point clouds must first be converted to a DTM or to georeferenced elevation points; they are not read as rasters. Coastlines must be line vectors.

Each source has a role: **topography/onland**, **bathymetry**, **mixed elevations** or **coastline**. For mixed elevations, samples above/below the coastal reference level feed the topographic/bathymetric surface respectively. The role does not replace the choice of the elevation field. Fields are read from the actual file: no name such as `VALUE` is required. A known field may be suggested and stays editable.

Every source needs an **explicit vertical offset**. Enter 0 to keep the elevations; the dedicated button explicitly sets 0 m on every row. Elevations are processed as:

`final elevation [m] = elevation read × unit conversion × sign + offset [m]`.

Allowed units are m/cm/mm; positive depths are inverted when that sign is chosen. For the coastline you can give a constant elevation (initially 0 m), an attribute or geometry Z. The program does not assume that different vertical datums are equivalent and applies no automatic geoid/ellipsoid conversion.

## CRS and AOI

The AOI must be a valid Polygon/MultiPolygon with a declared CRS. The program derives a **UTM WGS84** zone from it and transforms every source from its own CRS, without arbitrarily reassigning the EPSG code. You can enter an alternative metric working CRS. With the example data, EPSG:32632 (UTM 32N) is selected.

If a source CRS is missing, enter it in that source's row: it cannot be inferred reliably from coordinate values alone. It is mandatory for X/Y/Z tables. Automatic UTM selection is meant for local coastal domains between 80°S and 84°N, less than 6° wide in longitude.

The exported surface is masked **inside the AOI**, holes included. An outer context buffer (initially 100 m) lets surveys near the edges contribute; it does not extend the final model area.

## Interpolation, coastal constraint and islands

When a coastline is loaded, the panel initially enables **Constrain the coastline to the given elevation and preserve islands observed in the DTMs**. The example uses a constant elevation of **0 m**. The coastline must separate land and sea; all lines must have the same elevation after sign, units and offset. Incompatible geometries or elevations are reported.

1. Rasters are resampled in metric coordinates at the chosen step. Points, contours and lines are transformed and sampled in metres. Priority between sources of the same type resolves samples in the same bin: the highest wins; equal priorities are averaged.
2. Topographic and bathymetric surfaces are interpolated separately. With the constraint active, priority is **spatial**: topography on the land side, bathymetry on the sea side. Free overlap handling is disabled in the panel and cannot bring interpolated topography into the sea.
3. **Separate emergent features** are identified from observed topographic samples above the coastal level. Connected components that do not touch the mainland are kept as emergent areas, with no minimum area or height threshold. Neither elevations interpolated in gaps nor coastal-defence layers are used to recognise them. In the example data this identifies the two barrier islands present in the DTMs.
4. On the land side the TIN uses every compatible topographic sample; a continuous transition brings it to the imposed coastline elevation while keeping the measured values at sampled nodes, harbour structures included. Islands add their own outlines to the transition; these outlines come from the observed cells and are not a newly surveyed coastline.
5. On the sea side bathymetry is interpolated and blended to the coastal elevation by a continuous function based on distances to the coastline and to bathymetric samples. Blending on both sides keeps the elevations at the observed points used and fades out within the chosen width (initially 50 m). Between islands and mainland the surface stays below the coastal level: no artificial zero-elevation connections are created. The smooth mode is limited to the range of sample elevations to avoid new extremes.
6. Missing areas at the offshore edge are completed **linearly up to the AOI**, using the marine surface and the slopes of nearby bathymetric data. The extension is flagged in the coverage. Nearest filling of other gaps is separate and initially off; with the constraint it only uses samples from the same land/sea side.

The constraint is exact on the continuous surface; the GeoTIFF and NetCDF sample it at the chosen resolution. The manifest also measures the actual distance between the loaded coastline and the coastal contour of the raster. Quays, piers, channels or islands narrower than one cell need a finer step to be represented. Preserved elevations refer to samples after resampling, not to every original LiDAR pixel.

Setting the blending width to 0 reduces the transition to the scale of one cell; the constraint stays active.

### Free overlap handling, without the coastal constraint

Without the constraint, when topography and bathymetry are both valid in the same cells, the program asks for a choice if none was given: **Interpolate / blend**, **Prefer onland topography** or **Prefer bathymetry**. The secondary surface is blended to the primary one over the chosen distance. In this mode the coastline is used only in gaps, so the coastal contour may depart from the file.

Land/sea separation can be disabled only together with the constraint. Without a partition, the marine extension uses the nearest sample below the coastal level as criterion. Nearest filling of other gaps stays explicit.

## Visual checks

- Topobathymetry with **separate onland and bathymetry colour scales**. Colours initially focus on **−5 → 0 m** for bathymetry and **0 → +5 m** for land, with highlighted contours at −5, 0 and +5 m. Values outside use the end colours without changing the data. Disable **Highlight the −5 / +5 m band** to see the full scale; the export also includes a detailed map of the coastal band.
- Separate legend entries for the coastline from file (dashed magenta), the surface 0 m contour (black) and emergent features from the DTM (dotted green).
- Coverage map: interpolation, constraint or blending, linear offshore extension, any gaps and explicit nearest.
- Three **cross-shore** transects, orthogonal to the local coastline trend computed over a 200 m window. They are spread alongshore; the positive direction points seaward. The orientation of a single pier side is never used as the coast direction.
- Profiles of the final surface, marking the constrained coastal zone and the islands crossed. Transects are diagnostic and do not drive the 2D interpolation.

## Output and hand-off to step 2

Each export creates a new folder named after the project, the UTC date and an identifier, never overwriting earlier ones (default: `output_topobathy/` in the workspace):

- `topobathy.tif`: final surface in UTM, metres, elevations positive up, NoData outside the AOI.
- `onland_interpolated.tif`, `bathymetry_interpolated.tif`, `overlaps.tif`: separate surfaces and overlap.
- `coverage.tif`, `distance_to_data.tif` and `topobathy.nc`: checks and numerical data.
- `AOI.geojson` in UTM and `AOI_WGS84.geojson`; `coastline.geojson` if loaded.
- `coastal_constraint.geojson` when active; `emergent_features_DTM.geojson` and `emergent_features_DTM.tif` for the separate observed areas. The mask is also included in the NetCDF.
- PNG maps, CSV profiles and the JSON definition of the cross-shore transects.
- `manifest.json`: sources, hashes, fields/bands, signs, units, offsets, priorities, method and quality.
- `grid_input.json`: the contract read by step 2.

After an export the app fills the **Topobathy project** field of tab **2 · Grid & layers**; press **Load project from Topobathymetry** there to load surface, CRS and AOI together. The AOI defines the rotated envelope of the structured grid. A non-rectangular AOI can leave outer areas inside the grid rectangle; the number of outer nodes is recorded. Edge nodes between pixel centres and the AOI outline may need the explicit bounded fill of step 2. No arbitrary clipping of structured-grid cells is applied.

If NoData remain **inside** the AOI, the export contains the diagnostics and the project is marked incomplete: step 2 refuses to load it until coverage is resolved. Dates and forcing belong to the later steps.

## Example data and checks

**Read example folder** uses `Example/AOI.geojson` and only the data in `Example/Topography` (mounted read-only into the workspace by `docker-compose.yml`): five DTMs, contours and coastline. The tile index and the seabed-cover/defence layers are not interpreted as elevations; they stay available for other setup steps.

For the example: topography role for the DTMs, bathymetry with field `VALUE` (already negative), coastline with the chosen elevation. Offsets must be entered by the user. The technical validation uses 0 m offsets and a 0 m coastal constraint, with topographic priority limited to the land side, to check that surveys are preserved; this choice is not a check of the vertical datums of the data.

```bash
python -m unittest discover -s tests -v
```

The suite checks different CRSs, northern/southern UTM, Z/field/constant elevations, bathymetric raster, offsets, priority and blending, mandatory overlap choices, preservation of harbour structures and two islands, open marine channels, coastal constraint, linear extension of a plane, transects, AOI and the step 1 → step 2 contract. XBeach is not run.

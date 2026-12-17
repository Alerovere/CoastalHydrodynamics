# Validation

## Status of this app (v0.1.0)

The modelling code of steps 1 and 2 was carried over unchanged from the original `module1`/`module2` packages of `XBeach_setup`. In `xbeach_app` only user-facing text, comments, output file names and the contract names between steps were translated to English, and the default folders now point to the workspace.

- The full test suite passes (47 tests: the 36 original ones plus tests for the app shell, uploads, source summaries and the coastline fix below).
- The app was served with Voilà and opened in a browser: all five tabs render, the synthetic demo of step 2 loads and a grid is generated. The Docker image builds and runs on macOS (Apple Silicon).
- **Coastline fix (v0.1.0).** With current geometry libraries (shapely 2.1.2 / GEOS 3.13.1) the example coastline, clipped exactly at the AOI context, ended on the context boundary only up to rounding error and no longer split land from sea ("The coastline does not separate land and sea"); the original `module1` fails the same way with these libraries. Coastlines are now clipped 1 m beyond the context, so they cross its boundary. With this fix the **5 m example run was repeated** with the step 1 code of this app and reproduces the original figures exactly: 113,445 / 113,445 valid cells, 2 emergent features, 0 positive cells at sea, maximum change at 13,866 observed topographic nodes 3.6e-15 m, coastline → 0 m contour distance median 0.859 m, 95th percentile 2.603 m, maximum 11.302 m.
- **Coast-anchored spacing (v0.1.0)** on the same example (5 m surface, 2 m coast step, band −5 to +5 m, growth 1.05, 15 m seaward / 10 m landward, 5 m alongshore): rectilinear 126,338 nodes, cross-shore steps 2.0–15.0 m, maximum adjacent ratio 1.052; curvilinear 139,600 nodes, 1.5–13.8 m, ratio 1.052; no NoData. Both barrier islands lie inside the 2 m band. Synthetic tests cover an island separated by a channel (fine at the island and at the shore, coarser in between).
- The 2 m example run and the G42 case below have not been repeated yet.
- XBeach was not run in any of these checks.

## Step 1 — Coastal constraint and islands (original validation, 14 December 2026)

### Data and settings

Only `Example/AOI.geojson` and the seven files of `Example/Topography` were used: five LiDAR DTMs, the contours with field `VALUE` and the 2022 coastline. No coastal-defence or seabed-cover layer was used to define the islands. The original CRSs EPSG:4326/EPSG:7791 were transformed automatically to EPSG:32632 (UTM 32N).

Explicit 0 m offsets for the test, uniform coastal elevation 0 m, linear interpolation, context 100 m, coastal transition 50 m, maximum TIN edge 500 m, support distance 300 m. Nearest is off; linear offshore extension is on. The test offsets do not certify a common vertical datum of the surveys.

Two surfaces were prepared, at 5 m and at 2 m. The 2 m test uses a limit of 1,200,000 samples to represent harbour and islands better; this limit can be set in the panel.

### Results

| Check | 5 m step | 2 m step |
|---|---:|---:|
| Valid / total AOI cells | 113445 / 113445 | 709031 / 709031 |
| Missing cells in the AOI | 0 | 0 |
| Separate emergent features identified in the DTMs | 2 | 2 |
| Observed cells in the emergent features | 110 | 698 |
| Observed topographic nodes compared in the AOI | 13866 | 86636 |
| Maximum change at these nodes | 7.11e-15 m | 2.22e-16 m |
| Positive cells at sea outside the emergent features | 0 | 0 |
| Distance loaded coastline → 0 m contour: median | 0.859 m | 0.366 m |
| Distance loaded coastline → 0 m contour: 95th percentile | 2.603 m | 1.141 m |
| Distance loaded coastline → 0 m contour: maximum | 11.302 m | 3.292 m |

The constraint is exact on the continuous surface; the raster samples that surface. At 2 m resolution, elevations interpolated bilinearly along the original line have a median absolute deviation of 0.021 m and a maximum of 1.952 m: steep edges narrower than one cell cannot be represented exactly by a grid at this resolution. For this reason the diagnostics include both elevations and actual distances of the contour on the raster.

Preserved elevations are those after resampling the DTM at the chosen step. In areas without measurements elevations are estimated by interpolation and the coastal constraint.

### Profiles and structures

Position of the first zero crossing near the coast in the three profiles of the 2 m test:

| Profile | Offset from the coastline file |
|---|---:|
| P1 | -0.466 m |
| P2 | -0.217 m |
| P3 | -1.457 m |

The profiles show the final surface at the chosen resolution. In P1 the second positive relief offshore belongs to island I1, which stays separated from the beach by a channel below 0 m.

The two islands are defined by the coverage of positive topographic samples separated from the mainland, with no minimum area or height threshold. Their outlines are therefore inferred from the DTM at grid resolution, not from an independent coastline survey. No missing elevation was assigned from other files.

## Step 2 — Grid and layers (original validation, 14 December 2026)

Environment: macOS, Python 3.13, ipyleaflet 0.20, JupyterLab.

- **Automated tests**: footprint coverage including small isolated parts, opposite orientations, interpolation of a plane and CRS transformation, NoData blocking, metric limit of the fill, step transition, curvilinear quality, polygons on the real nodes, units and conflicts, ASCII/NetCDF consistency, panel state and export. The class checks add text/numeric/null assignments, arbitrary names read from the file, mm/m conversions, incomplete or stale tables, physical ranges, overlaps and two independent tables for Manning/erodible thickness with export of the assignments. The 200/0 m menus and the D50/D90 grain pairs were checked, including outside values, the D90 ≥ D50 > 0 check and the ban on duplicates.
- **Interactive run of the synthetic demo**: demo loaded, a side selected by clicking the map, `alfa` change checked, a 10/30 m curvilinear grid generated with a 30 m alongshore step, Manning interpolated, bundle exported. 2,112 nodes, maximum deviation of cell angles from 90° of 2.219°, no residual NoData after an edge fill explicitly limited to 5 m.
- **Real topobathymetry of case G42** (not included in the repository): 10/30 m curvilinear grid, 20 m alongshore step, EPSG:32633. 51,376 nodes; maximum deviation 0.773°; maximum ratio between adjacent steps 1.095. **1,021 NoData nodes** remain in the rectangle enclosing the footprint, so the export is correctly blocked. The low-frequency shoreline fit has an RMSE of **61.44 m**, to be assessed before using this geometry for a simulation.

These checks concern the preprocessor. The curvilinear grid remains an approach for a single coastal front, not for archipelagos or multi-block domains.

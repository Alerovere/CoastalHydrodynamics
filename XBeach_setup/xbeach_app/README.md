# XBeach Setup

A web app, run with Docker, that prepares the inputs of an [XBeach](https://xbeach.readthedocs.io) model step by step and (in later versions) packages them as a ZIP you can run anywhere: a laptop, a workstation or an HPC cluster.

| Step | Tab | Status |
|---|---|---|
| 1 | **Topobathymetry**: merge LiDAR DTMs, contours, survey points and coastline into one surface inside an AOI | ✅ available |
| 2 | **Grid**: rotated rectilinear or curvilinear XBeach grid, with spacing finest at the coast and islands; publication-ready maps | ✅ available |
| 3 | **Bottom cover & layers**: habitat or seabed maps (GeoPackage, GeoJSON, Shapefile) clipped to the grid, one value per class: bed friction, erodibility, D50/D90; a base value for everything not defined; rasters | ✅ available |
| 4 | **Forcing**: waves → JONSWAP table, water level and sea-level rise, simulation dates | planned |
| 5 | **Run package**: `params.txt` presets, ZIP with launch scripts for Docker, Linux/SLURM and Windows | planned |
| 6 | **Results**: load `xboutput.nc`, maps, profiles and time series, export | planned |

Set a **Site / run ID** at the top of the app: it names the exports of every step and titles the maps. Every export goes to a new, uniquely named folder in the workspace, so nothing is ever overwritten.

## Quick start (Docker)

Requirements: [Docker Desktop](https://www.docker.com/products/docker-desktop/) (macOS/Windows) or Docker Engine with the compose plugin (Linux).

```bash
cd xbeach_app
docker compose up --build
```

Then open <http://localhost:8866>. The first build downloads the Python dependencies and takes a few minutes; later starts are immediate. Stop the app with `Ctrl+C`, or `docker compose down`.

- **Workspace.** `xbeach_app/workspace/` on your computer is mounted at `/workspace` in the container. Exports (`output_topobathy/`, `output_grid/`, `output_layers/`) and uploads (`uploads/`) appear there, owned by your own user: at start-up the container switches to the owner of this folder. To use your own large files, copy them into `workspace/` and enter their path (e.g. `/workspace/my_site/dtm.tif`).
- **Example data.** The repository's `Example/` folder is mounted read-only at `/workspace/Example`, so **Read example folder** in steps 1 and 3 works out of the box (step 3 reads every vector or raster outside `Topography/`, e.g. `Bottom_Cover/` and `Non_Erodible/`).
- **Access.** The app has no login and is published only on `127.0.0.1`. Do not expose port 8866 to a network without adding authentication in front of it.
- **Base maps** are loaded from OpenStreetMap and need an internet connection; data and computations stay on your computer.

## Typical workflow

1. **Topobathymetry**: load the AOI and the elevation sources, set role, elevation field and an explicit vertical offset for each, build the surface and export it. See [docs/topobathymetry.md](docs/topobathymetry.md).
2. **Grid**: the exported project is filled in automatically; load it, choose the offshore side, generate the grid and check it. See [docs/grid_and_layers.md](docs/grid_and_layers.md).
3. **Bottom cover & layers**: add the habitat or cover map, give each class its roughness (and, if wanted, erodibility or grain size), interpolate and export the grid with its layers. See [docs/bottom_cover.md](docs/bottom_cover.md).

The step 3 bundle (`x.grd`, `y.grd`, `bed.dep`, `layers/*.grd`, `spatial_params.json`, `manifest.json`) is spatial only. It is not yet a complete XBeach run: forcing and `params.txt` come with steps 4 and 5.

## Development without Docker

Python 3.10 or newer:

```bash
cd xbeach_app
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v          # 55 tests
XBSETUP_WORKSPACE=$PWD/workspace voila app.ipynb # http://localhost:8866
```

`app.ipynb` only calls `xbsetup.app.main()`. You can also open it in JupyterLab (`pip install jupyterlab`) and work with the same panels.

## Layout

```
xbeach_app/
├── app.ipynb              # page served by Voilà
├── xbsetup/
│   ├── app.py             # tabbed shell; wires step 1 → step 2
│   ├── topobathy/         # step 1 (formerly module1)
│   └── grid/              # step 2 (formerly module2)
├── examples/grid_demo/    # synthetic data for step 2 (recreate with create_demo.py)
├── tests/
├── docs/                  # user guides and validation notes
├── workspace/             # mounted at /workspace; ignored by git
├── Dockerfile
└── docker-compose.yml
```

## Relation to the parent folder

`xbeach_app/` is the English, app-based successor of the notebooks in the parent `XBeach_setup/` folder (`01_Topobatimetria.ipynb`, `02_Griglia_e_layer.ipynb`, `module1/`, `module2/` and the older Colab notebook `XBeach_preprocessing.ipynb`). The modelling logic of steps 1 and 2 is the same; text, output file names and inter-step contract names are now in English. Exports of the old notebooks use Italian file names and the old contract names, so they are not interchangeable with this app's exports.

| Old | New |
|---|---|
| `module2_input.json` | `grid_input.json` |
| `params_spaziali.json` | `spatial_params.json` |
| `layers/<name>_classi.json` | `layers/<name>_classes.json` |
| `griglia_e_layers.nc`, `griglia.geojson`, `anteprima.png` | `grid_and_layers.nc`, `grid.geojson`, `preview.png` |
| `copertura.tif`, `costa.geojson`, `vincolo_costiero.geojson` | `coverage.tif`, `coastline.geojson`, `coastal_constraint.geojson` |
| `LEGGIMI.txt` | `README.txt` |

## Validation

See [docs/validation.md](docs/validation.md). In short: the test suite passes and the app renders in a browser. The real-data validation of steps 1–2 dates from the original modules and has not been repeated after the translation. The Docker image still has to be built and tried on a real machine.

## Acknowledgments

Developed by Alessio Rovere (Ca' Foscari University of Venice). Earlier versions were part of the WARMCOASTS project, funded by the European Research Council (ERC) under grant agreement n. 802414.

> Disclaimer: this code is intended for educational and research use. Users are responsible for verifying results before operational use.

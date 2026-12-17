"""Unique preprocessing bundle, explicit contract for the forcing and run-package steps."""
from pathlib import Path
from datetime import datetime,timezone
import json,re,uuid
import numpy as np
import xarray as xr
from shapely.geometry import LineString
from .sampling import require
from .geometry import geojson_geometry
from .figures import overview_figure, layers_figure, load_coastline

FIGURE_FORMATS = {"png": dict(dpi=300), "pdf": dict(dpi=300), "svg": dict(dpi=300)}


def export_bundle(grid,layers,output_root,name,figure_format="png",classes=None):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*",name or "") is not None,
            "Run name: letters, digits, hyphens and underscores only.")
    require(np.isfinite(grid["z"]).all(),"Export blocked: the topobathymetry contains NoData.")
    require(figure_format in FIGURE_FORMATS,"Map format: png, pdf or svg.")
    for layer in layers:
        require(layer["values"].shape==grid["z"].shape and np.isfinite(layer["values"]).all(),
                f"Layer {layer['name']}: missing data or a different grid.")
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out=Path(output_root).expanduser()/f"{name}_{stamp}_{uuid.uuid4().hex[:6]}"
    out.mkdir(parents=True,exist_ok=False)
    for fname,a in [("x.grd",grid["x"]),("y.grd",grid["y"]),("bed.dep",grid["z"])]:
        np.savetxt(out/fname,a,fmt="%.5f" if fname=="bed.dep" else "%.4f")
    params={"gridform":"xbeach","vardx":1,"xfile":"x.grd","yfile":"y.grd","depfile":"bed.dep",
            "nx":grid["x"].shape[1]-1,"ny":grid["x"].shape[0]-1,"posdwn":-1,
            "xori":0,"yori":0,"alfa":0,"projection":grid["crs"]}
    records=[]
    (out/"layers").mkdir()
    for layer in layers:
        np.savetxt(out/"layers"/layer["filename"],layer["values"],fmt="%.10g")
        for key,value in layer["params"].items():
            require(key not in params or params[key]==value,f"Incompatible parameters for {key}.")
            params[key]=value
        records.append({k:v for k,v in layer.items() if k!="values"})
        if layer["metadata"].get("class_mapping"):
            table={"layer":layer["name"],"role":layer["role"],"class_field":layer["metadata"]["class_field"],
                   "input_units":layer["input_units"],"output_units":layer["units"],
                   "default_value_input_units":layer["metadata"]["default_value_in_input_units"],
                   "mapping":layer["metadata"]["class_mapping"]}
            (out/"layers"/f"{layer['name']}_classes.json").write_text(json.dumps(table,indent=2,ensure_ascii=False),encoding="utf-8")
    (out/"spatial_params.json").write_text(json.dumps(params,indent=2))
    domain=grid["domain"]
    if grid.get("aoi_geometry") is not None:
        import geopandas as gpd
        gpd.GeoDataFrame({"name":[name]},geometry=[grid["aoi_geometry"]],crs=grid["crs"]).to_file(out/"AOI.geojson",driver="GeoJSON")
    meta={"schema":"xbsetup_grid/v1","name":name,"created_utc":stamp,"status":"spatial_inputs_only",
          "simulation_start":None,"simulation_end":None,
          "next_steps":["step 3 (forcing): waves, water levels and simulation dates","step 4 (run package): params.txt and launch scripts"],
          "crs":grid["crs"],"source":grid["source"],"grid_kind":grid["grid_kind"],
          "aoi_source":grid.get("aoi_path"),
          "origin_used_for_generation_m":domain["origin"].tolist(),"alfa_used_for_generation_deg":domain["alfa_deg"],
          "offshore_side_id":domain["side_id"],"lengths_m":[domain["L"],domain["W"]],
          "coordinate_strategy":"projected world coordinates already rotated; params xori=yori=alfa=0",
          "quality":grid["quality"],"configuration":grid["config"],"layers":records,"spatial_params":params}
    (out/"manifest.json").write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding="utf-8")
    ds=xr.Dataset({"bed_elevation":(("ny","nx"),grid["z"],{"units":"m"}),
                   "globalx":(("ny","nx"),grid["x"],{"units":"m"}),
                   "globaly":(("ny","nx"),grid["y"],{"units":"m"}),
                   **{l["name"]:(("ny","nx"),l["values"],{"units":l["units"]}) for l in layers}},
                  attrs={"crs":grid["crs"],"source":grid["source"],"module":"2"})
    ds.to_netcdf(out/"grid_and_layers.nc",engine="scipy")
    features=[]
    for axis in [0,1]:
        xx,yy=(grid["x"],grid["y"]) if axis==0 else (grid["x"].T,grid["y"].T)
        for i in range(0,len(xx),max(1,len(xx)//50)):
            features.append({"type":"Feature","properties":{"axis":axis,"index":i},
                             "geometry":geojson_geometry(LineString(np.c_[xx[i],yy[i]]),grid["crs"])})
    (out/"grid.geojson").write_text(json.dumps({"type":"FeatureCollection","features":features}))
    import matplotlib.pyplot as plt
    coastline=load_coastline(grid)
    (out/"figures").mkdir()
    fig=overview_figure(grid,name,coastline=coastline)
    fig.savefig(out/"figures"/f"grid_overview.{figure_format}",**FIGURE_FORMATS[figure_format])
    fig.savefig(out/"preview.png",dpi=150)
    plt.close(fig)
    for cover in classes or []:
        stem=cover["name"]
        np.savetxt(out/"layers"/f"{stem}.grd",cover["codes"],fmt="%d")
        (out/"layers"/f"{stem}.json").write_text(json.dumps({
            "description":"Cover class of every grid node (same layout as bed.dep): 0 = outside every polygon. "
                          "Not read by XBeach; kept to relate model results to the cover map.",
            "source":cover.get("source"),"class_field":cover.get("class_field"),"label_field":cover.get("label_field"),
            "codes":[{"code":k,"class":c,"label":l} for k,(c,l) in enumerate(zip(cover["classes"],cover["labels"]),start=1)]},
            indent=2,ensure_ascii=False))
    fig=layers_figure(grid,layers,coastline=coastline,classes=classes)
    if fig is not None:
        fig.savefig(out/"figures"/f"layers.{figure_format}",**FIGURE_FORMATS[figure_format],bbox_inches="tight")
        plt.close(fig)
    (out/"README.txt").write_text(
        "STEP 2: grid and spatial layers, not yet a complete XBeach run.\n"
        "spatial_params.json and manifest.json are the interface to the forcing and run-package steps.\n"
        "The run-package step writes params.txt, the forcing files and the launch scripts.\n"
        "Coordinates are already rotated: do not apply a second rotation.\n"
        "non_erodible holds the erodible thickness in metres: 0 prevents erosion.\n"
        "Gridded D50/D90 need a consistent sediment definition in the run-package step.\n"
        "figures/grid_overview.*: publication-ready map of the grid (full page width, 7.2 in); preview.png: quick look.\n")
    return out

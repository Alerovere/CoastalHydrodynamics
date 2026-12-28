"""Unique preprocessing bundle, explicit contract for modules 3 and 4."""
from pathlib import Path
from datetime import datetime,timezone
import json,re,uuid
import numpy as np
import xarray as xr
from shapely.geometry import LineString
from .sampling import require
from .geometry import geojson_geometry
from .grid import preview_figure


def export_bundle(grid,layers,output_root,name):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*",name or "") is not None,
            "Nome elaborazione: lettere, numeri, trattini e underscore.")
    require(np.isfinite(grid["z"]).all(),"Export bloccato: la topobatimetria contiene NoData.")
    for layer in layers:
        require(layer["values"].shape==grid["z"].shape and np.isfinite(layer["values"]).all(),
                f"Layer {layer['name']}: dati mancanti o griglia diversa.")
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
            require(key not in params or params[key]==value,f"Parametri incompatibili per {key}.")
            params[key]=value
        records.append({k:v for k,v in layer.items() if k!="values"})
        if layer["metadata"].get("class_mapping"):
            table={"layer":layer["name"],"role":layer["role"],"class_field":layer["metadata"]["class_field"],
                   "input_units":layer["input_units"],"output_units":layer["units"],
                   "default_value_input_units":layer["metadata"]["default_value_in_input_units"],
                   "mapping":layer["metadata"]["class_mapping"]}
            (out/"layers"/f"{layer['name']}_classi.json").write_text(json.dumps(table,indent=2,ensure_ascii=False),encoding="utf-8")
    (out/"params_spaziali.json").write_text(json.dumps(params,indent=2))
    domain=grid["domain"]
    if grid.get("aoi_geometry") is not None:
        import geopandas as gpd
        gpd.GeoDataFrame({"name":[name]},geometry=[grid["aoi_geometry"]],crs=grid["crs"]).to_file(out/"AOI.geojson",driver="GeoJSON")
    meta={"schema":"xbeach_module2/v1","name":name,"created_utc":stamp,"status":"spatial_inputs_only",
          "simulation_start":None,"simulation_end":None,
          "next_steps":["module3: forcing and coverage dates","module4: params.txt and Docker/Windows launchers"],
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
    ds.to_netcdf(out/"griglia_e_layers.nc",engine="scipy")
    features=[]
    for axis in [0,1]:
        xx,yy=(grid["x"],grid["y"]) if axis==0 else (grid["x"].T,grid["y"].T)
        for i in range(0,len(xx),max(1,len(xx)//50)):
            features.append({"type":"Feature","properties":{"axis":axis,"index":i},
                             "geometry":geojson_geometry(LineString(np.c_[xx[i],yy[i]]),grid["crs"])})
    (out/"griglia.geojson").write_text(json.dumps({"type":"FeatureCollection","features":features}))
    fig=preview_figure(grid,layers)
    fig.savefig(out/"anteprima.png",dpi=160,bbox_inches="tight")
    import matplotlib.pyplot as plt
    plt.close(fig)
    (out/"LEGGIMI.txt").write_text(
        "MODULO 2: griglia e layer spaziali, non ancora un run XBeach completo.\n"
        "params_spaziali.json e manifest.json sono l'interfaccia verso i moduli 3 e 4.\n"
        "Il modulo 4 dovra scrivere params.txt, forzanti e comandi di avvio.\n"
        "Coordinate gia orientate: non applicare una seconda rotazione.\n"
        "non_erodible contiene spessore erodibile in metri: 0 blocca l'erosione.\n"
        "D50/D90 grigliati richiedono una definizione sedimentaria coerente nel modulo 4.\n")
    return out

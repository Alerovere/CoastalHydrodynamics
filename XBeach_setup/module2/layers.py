"""Raster and polygon properties evaluated on the SAME curvilinear nodes."""
from pathlib import Path
import re
import numpy as np
import shapely
from .sampling import require,sample_raster
from .vector_classes import VECTOR_SUFFIXES,read_polygons,mapped_classes,class_key

ROLES={
 "manning":("s m^-1/3","bedfriction","manning"),
 "chezy":("m^0.5 s^-1","bedfriction","chezy"),
 "cf":("1","bedfriction","cf"),
 "nikuradse":("m","bedfriction","white-colebrook"),
 "non_erodible":("m","ne_layer",None),
 "D50":("m",None,None),"D90":("m",None,None),
 "continuous":("user",None,None),"categorical":("class_id",None,None),
}


def validate_values(values,role):
    values=np.asarray(values)
    if role in ["manning","chezy","cf","nikuradse","D50","D90"]:
        require((values>0).all(),f"{role}: richiesti valori strettamente positivi.")
    if role=="non_erodible":require((values>=0).all(),"Lo spessore erodibile non puo essere negativo.")
    if role=="categorical":require(np.allclose(values,np.round(values)),"Classi non intere.")


def interpolate_layer(grid,spec):
    role=spec["role"];require(role in ROLES,"Tipo di layer non riconosciuto.")
    name=spec.get("name") or role
    require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*",name) is not None,"Nome layer: lettere, numeri e underscore.")
    path=Path(spec["path"]).expanduser().resolve()
    require(path.is_file(),f"Layer non trovato: {path}")
    x,y=grid["x"],grid["y"]
    method=spec.get("method","nearest" if role=="categorical" else "bilinear")
    require(role!="categorical" or method=="nearest","Classi: usa nearest.")
    raw_unit=spec.get("input_units","m" if role in ["D50","D90","non_erodible","nikuradse"] else ROLES[role][0])
    if role in ["D50","D90","non_erodible","nikuradse"]:
        require(raw_unit in ["m","mm"],"Per questo layer specifica unita m oppure mm.")
    elif role not in ["continuous","categorical"]:
        require(raw_unit==ROLES[role][0],f"Unita attese per {role}: {ROLES[role][0]}.")
    scale=.001 if role in ["D50","D90","non_erodible","nikuradse"] and raw_unit=="mm" else 1.
    if path.suffix.lower() in VECTOR_SUFFIXES:
        gdf=read_polygons(path)
        if spec.get("source_sha256"):
            import hashlib
            require(hashlib.sha256(path.read_bytes()).hexdigest()==spec["source_sha256"],
                    "Il GeoJSON è cambiato sul disco: ricarica le classi e i valori.")
        gdf=gdf.to_crs(grid["crs"])
        field=spec.get("field") or None
        require(field is None or field in gdf.columns,f"Attributo {field!r} assente.")
        class_field=spec.get("class_field") or None
        require(not (class_field and field),"Scegli una sola modalità: classi oppure attributo numerico diretto.")
        require(class_field is not None or "class_values" not in spec,"Specifica l'attributo delle classi.")
        class_lookup={};class_records=[]
        if class_field is not None:
            class_lookup,class_records=mapped_classes(gdf,class_field,spec.get("class_values"))
            validate_values([r["value"]*scale for r in class_records],role)
        outside=spec.get("default_value")
        values=np.full(x.shape,np.nan if outside is None else float(outside)*scale)
        assigned=np.zeros(x.shape,bool);overlaps=0
        points=shapely.points(x,y)
        for _,row in gdf.iterrows():
            mask=shapely.intersects(row.geometry,points)
            if class_field is not None:
                value=class_lookup[class_key(row[class_field])]
            else:
                value=float(row[field]) if field else float(spec.get("inside_value",0))
            require(np.isfinite(value),"Attributi del layer non finiti.")
            conflict=mask&assigned&(~np.isclose(values,value*scale))
            if conflict.any():
                require(spec.get("overlap_policy","error")=="last_wins",
                        "Poligoni sovrapposti con valori diversi: correggi o scegli esplicitamente ultimo poligono prevalente.")
                overlaps+=int(conflict.sum())
            values[mask]=value*scale;assigned[mask]=True
        require(np.isfinite(values).all(),"Poligoni non coprono tutta la griglia: indica un valore fuori dai poligoni.")
        meta={"source":str(path),"method":"point-in-polygon (boundaries included)","field":field,
              "default_value_in_input_units":outside,"outside_nodes":int((~assigned).sum()),
              "overlap_policy":spec.get("overlap_policy","error"),"overwritten_nodes":overlaps,
              "class_field":class_field,
              "class_mapping":[{"class":r["class"],"feature_count":r["feature_count"],
                                "value_input_units":r["value"],"value_output_units":r["value"]*scale}
                               for r in class_records]}
        if spec.get("source_sha256"):meta["source_sha256"]=spec["source_sha256"]
    else:
        require(not spec.get("class_field") and "class_values" not in spec,"L'assegnazione per classi richiede un file di poligoni.")
        missing=spec.get("default_value")
        values,meta=sample_raster(path,x,y,grid["crs"],method=method,scale=scale,
                                   categorical=role=="categorical",
                                   missing_value=None if missing is None else float(missing)*scale)
    validate_values(values,role)
    params={}
    filename=f"{name}.grd"
    if ROLES[role][1]=="bedfriction":
        params={"bedfriction":ROLES[role][2],"bedfricfile":f"layers/{filename}"}
    elif role=="non_erodible":
        params={"struct":1,"ne_layer":f"layers/{filename}"}
    units=spec.get("input_units","unspecified") if role=="continuous" else ROLES[role][0]
    return {"name":name,"role":role,"units":units,"input_units":raw_unit,"values":values,
            "filename":filename,"params":params,"metadata":meta,
            "integration_note":"D50/D90 spaziali: il modulo 4 dovra definire classi e distribuzioni sedimentarie; nessuna keyword D50file viene inventata."
                if role in ["D50","D90"] else ""}


def interpolate_layers(grid,specs):
    out=[interpolate_layer(grid,s) for s in specs]
    names=[s["name"] for s in out]
    require(len(names)==len(set(names)),"Nomi layer duplicati.")
    require(not set(names)&{"globalx","globaly","bed_elevation"},"Nome layer riservato ai dati della griglia.")
    for role in ["non_erodible","D50","D90"]:
        require(sum(s["role"]==role for s in out)<=1,f"Un solo layer {role} puo essere attivo.")
    require(sum(s["role"] in ["manning","chezy","cf","nikuradse"] for s in out)<=1,
            "Un solo tipo di attrito puo essere attivo nello stesso modello.")
    by_role={s["role"]:s["values"] for s in out}
    if "D50" in by_role and "D90" in by_role:
        require((by_role["D90"]>=by_role["D50"]).all(),"D90 inferiore a D50 in alcuni nodi.")
    return out

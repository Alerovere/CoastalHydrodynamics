"""Read polygon attributes and preserve class identities through JSON exports."""
from pathlib import Path
from decimal import Decimal
import json
import numpy as np
import pandas as pd
import geopandas as gpd
from .sampling import require

VECTOR_SUFFIXES={".geojson",".json",".gpkg",".shp"}


def read_polygons(path):
    path=Path(path).expanduser().resolve()
    require(path.is_file(),f"File vettoriale non trovato: {path}")
    gdf=gpd.read_file(path)
    require(gdf.crs is not None,"Il file vettoriale deve dichiarare il CRS.")
    require(len(gdf)>0 and gdf.geometry.notna().all() and not gdf.is_empty.any() and gdf.is_valid.all(),
            "Poligoni vuoti o non validi.")
    require(gdf.geom_type.isin(["Polygon","MultiPolygon"]).all(),"Questo layer deve contenere poligoni.")
    return gdf


def class_scalar(value):
    if isinstance(value,np.generic):value=value.item()
    if value is None or value is pd.NA:return None
    require(isinstance(value,(str,int,float,bool)),"Le classi devono essere testo, numeri o valori mancanti; scegli un altro attributo.")
    if isinstance(value,float):
        if np.isnan(value):return None
        require(np.isfinite(value),"Classe numerica non finita.")
    return value


def class_key(value):
    value=class_scalar(value)
    if value is None:return "null"
    if isinstance(value,bool):return "boolean:"+str(value)
    if isinstance(value,(int,float)):return "number:"+str(Decimal(str(value)).normalize())
    return "text:"+value


def class_label(value):
    value=class_scalar(value)
    return "(valore mancante)" if value is None else json.dumps(value,ensure_ascii=False)


def polygon_classes(gdf,field):
    require(field in gdf.columns and field!=gdf.geometry.name,f"Attributo classi {field!r} assente.")
    records={}
    for raw in gdf[field]:
        value=class_scalar(raw);key=class_key(value)
        if key not in records:records[key]={"class":value,"label":class_label(value),"feature_count":0}
        records[key]["feature_count"]+=1
    return list(records.values())


def mapped_classes(gdf,field,records):
    classes=polygon_classes(gdf,field)
    require(isinstance(records,list) and len(records)>0,"Assegna un valore a ciascuna classe del GeoJSON.")
    lookup={}
    for record in records:
        require(isinstance(record,dict) and "class" in record and "value" in record,"Tabella classi non valida: richiesti class e value.")
        key=class_key(record["class"])
        require(key not in lookup,"Classe duplicata nella tabella dei valori.")
        require(record["value"] is not None and not isinstance(record["value"],bool),"Valore di classe mancante o non numerico.")
        try:value=float(record["value"])
        except (ValueError,TypeError):raise ValueError(f"Valore non numerico per la classe {class_label(record['class'])}.") from None
        require(np.isfinite(value),f"Valore non finito per la classe {class_label(record['class'])}.")
        lookup[key]=value
    expected={class_key(c["class"]) for c in classes}
    missing=[c["label"] for c in classes if class_key(c["class"]) not in lookup]
    require(not missing,"Valori mancanti per le classi: "+", ".join(missing)+".")
    require(set(lookup)==expected,"Le classi del GeoJSON sono cambiate: ricarica il file e aggiorna la tabella.")
    return lookup,[dict(c,value=lookup[class_key(c["class"])]) for c in classes]

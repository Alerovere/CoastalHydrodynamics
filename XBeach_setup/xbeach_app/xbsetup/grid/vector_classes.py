"""Read polygon attributes and preserve class identities through JSON exports."""
from pathlib import Path
from decimal import Decimal
import json
import numpy as np
import pandas as pd
import geopandas as gpd
from .sampling import require

VECTOR_SUFFIXES={".geojson",".json",".gpkg",".shp"}


def read_polygons(path,layer=None):
    path=Path(path).expanduser().resolve()
    require(path.is_file(),f"Vector file not found: {path}")
    gdf=gpd.read_file(path,layer=layer) if layer else gpd.read_file(path)
    require(gdf.crs is not None,"The vector file must declare its CRS.")
    require(len(gdf)>0 and gdf.geometry.notna().all() and not gdf.is_empty.any(),"Empty polygons in the file.")
    require(gdf.geom_type.isin(["Polygon","MultiPolygon"]).all(),"This layer must contain polygons.")
    return repair_polygons(gdf)


def repair_polygons(gdf):
    """Drop Z values and repair invalid rings (self-intersections, bow-ties) with GEOS make_valid.

    Only the polygonal part of a repaired shape is kept. The number of repaired features is stored in
    ``gdf.attrs["repaired"]`` so that the interface can report it."""
    from shapely import force_2d,make_valid
    from shapely.geometry import MultiPolygon
    gdf=gdf.copy()
    if gdf.has_z.any():
        gdf=gdf.set_geometry(force_2d(gdf.geometry.values))
    invalid=~gdf.is_valid
    def polygonal(geometry):
        geometry=make_valid(geometry)
        if geometry.geom_type in ("Polygon","MultiPolygon"):return geometry
        parts=[g for g in getattr(geometry,"geoms",[]) if g.geom_type in ("Polygon","MultiPolygon")]
        flat=[q for g in parts for q in (g.geoms if g.geom_type=="MultiPolygon" else [g])]
        return MultiPolygon(flat) if flat else None
    if invalid.any():
        fixed=gdf.geometry[invalid].apply(polygonal)
        require(fixed.notna().all() and not fixed.is_empty.any(),"Some polygons are invalid and cannot be repaired.")
        gdf.loc[invalid,gdf.geometry.name]=fixed
    gdf.attrs["repaired"]=int(invalid.sum())
    return gdf


def grid_footprint(x,y,buffer_m=1.0):
    """Outline of a structured grid (its boundary nodes), slightly buffered."""
    import shapely
    ring=np.r_[np.c_[x[0,:],y[0,:]],np.c_[x[1:,-1],y[1:,-1]],np.c_[x[-1,-2::-1],y[-1,-2::-1]],np.c_[x[-2:0:-1,0],y[-2:0:-1,0]]]
    return shapely.Polygon(ring).buffer(buffer_m)


def clip_polygons(gdf,region,label="area"):
    """Polygons, and the parts of them, inside ``region`` (same CRS as gdf). Edge-only contacts are dropped."""
    import shapely
    import geopandas as gpd
    def polygonal(geometry):
        if geometry.geom_type in ("Polygon","MultiPolygon"):return geometry
        parts=[q for g in getattr(geometry,"geoms",[]) if g.geom_type in ("Polygon","MultiPolygon") for q in getattr(g,"geoms",[g])]
        return shapely.MultiPolygon(parts) if parts else None
    inside=gdf[gdf.intersects(region)]
    clipped=[polygonal(g) for g in shapely.intersection(inside.geometry.values,region)]
    keep=[g is not None and not g.is_empty and g.area>0 for g in clipped]
    out=inside.set_geometry(gpd.GeoSeries(clipped,index=inside.index,crs=gdf.crs))[keep]
    require(len(out)>0,f"No polygon falls inside the {label}.")
    out.attrs.update(gdf.attrs)
    return out


def class_scalar(value):
    if isinstance(value,np.generic):value=value.item()
    if value is None or value is pd.NA:return None
    require(isinstance(value,(str,int,float,bool)),"Classes must be text, numbers or missing values; choose another attribute.")
    if isinstance(value,float):
        if np.isnan(value):return None
        require(np.isfinite(value),"Non-finite numeric class.")
    return value


def class_key(value):
    value=class_scalar(value)
    if value is None:return "null"
    if isinstance(value,bool):return "boolean:"+str(value)
    if isinstance(value,(int,float)):return "number:"+str(Decimal(str(value)).normalize())
    return "text:"+value


def class_label(value):
    value=class_scalar(value)
    return "(missing value)" if value is None else json.dumps(value,ensure_ascii=False)


def polygon_classes(gdf,field):
    require(field in gdf.columns and field!=gdf.geometry.name,f"Class attribute {field!r} missing.")
    records={}
    for raw in gdf[field]:
        value=class_scalar(raw);key=class_key(value)
        if key not in records:records[key]={"class":value,"label":class_label(value),"feature_count":0}
        records[key]["feature_count"]+=1
    return list(records.values())


def mapped_classes(gdf,field,records):
    classes=polygon_classes(gdf,field)
    require(isinstance(records,list) and len(records)>0,"Assign a value to every class of the GeoJSON.")
    lookup={}
    for record in records:
        require(isinstance(record,dict) and "class" in record and "value" in record,"Invalid class table: class and value are required.")
        key=class_key(record["class"])
        require(key not in lookup,"Duplicate class in the value table.")
        require(record["value"] is not None and not isinstance(record["value"],bool),"Missing or non-numeric class value.")
        try:value=float(record["value"])
        except (ValueError,TypeError):raise ValueError(f"Non-numeric value for class {class_label(record['class'])}.") from None
        require(np.isfinite(value),f"Non-finite value for class {class_label(record['class'])}.")
        lookup[key]=value
    expected={class_key(c["class"]) for c in classes}
    missing=[c["label"] for c in classes if class_key(c["class"]) not in lookup]
    require(not missing,"Missing values for classes: "+", ".join(missing)+".")
    require(set(lookup)==expected,"The GeoJSON classes have changed: reload the file and update the table.")
    return lookup,[dict(c,value=lookup[class_key(c["class"])]) for c in classes]

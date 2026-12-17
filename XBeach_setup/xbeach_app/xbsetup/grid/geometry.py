"""Data footprint and selectable offshore sides; never crop valid data."""
from pathlib import Path
import numpy as np
import rasterio
from pyproj import CRS, Transformer
from shapely.geometry import MultiPoint, mapping
from .sampling import require, metric_crs, sample_raster


def inspect_topobathy(path, work_crs=None, *, z_sign="positive_up", z_offset=0.,aoi_path=None):
    path = Path(path).expanduser().resolve()
    require(z_sign in ["positive_up", "positive_down"], "Unrecognised elevation sign.")
    with rasterio.open(path) as src:
        require(src.crs is not None, "The topobathymetry must declare its CRS.")
        crs = metric_crs(work_crs or src.crs)
        mask = (src.read_masks(1) > 0) & np.isfinite(src.read(1))
        # Row extrema contain the hull of ALL valid pixels, including small lobes.
        rows = np.flatnonzero(mask.any(axis=1))
        require(len(rows) > 1, "Empty or degenerate data footprint.")
        left = np.argmax(mask[rows], axis=1)
        right = mask.shape[1]-np.argmax(mask[rows, ::-1], axis=1)
        rr = np.r_[rows, rows+1, rows, rows+1]
        cc = np.r_[left, left, right, right]
        x, y = src.transform*(cc, rr)
        x, y = Transformer.from_crs(src.crs, crs, always_xy=True).transform(x, y)
        hull = MultiPoint(np.c_[x,y]).convex_hull
        aoi_geometry=None
        if aoi_path:
            import geopandas as gpd
            import shapely
            region=gpd.read_file(aoi_path)
            require(region.crs is not None and len(region)>0,'The AOI must declare its CRS and contain polygons.')
            require(region.geom_type.isin(['Polygon','MultiPolygon']).all() and region.is_valid.all(),'Invalid AOI.')
            aoi_geometry=shapely.union_all(region.to_crs(crs).geometry.to_numpy())
            require(hull.intersects(aoi_geometry),'The AOI does not intersect the topobathymetry.')
            hull=aoi_geometry.convex_hull
        rectangle = hull.minimum_rotated_rectangle
        require(rectangle.geom_type == "Polygon" and rectangle.area > 0, "Footprint is not two-dimensional.")
        corners = np.asarray(rectangle.exterior.coords)[:-1]
        center = np.array([rectangle.centroid.x, rectangle.centroid.y])
        # Inward depth samples, away from half-pixel NoData fringes.
        probe_offset = .025*min(np.linalg.norm(np.roll(corners,-1,axis=0)-corners,axis=1))
    scale = 1. if z_sign == "positive_up" else -1.
    sides = []
    for i, p0 in enumerate(corners):
        p1 = corners[(i+1) % 4]; tangent = (p1-p0)/np.linalg.norm(p1-p0)
        inward = np.array([-tangent[1],tangent[0]])
        if np.dot(inward,center-(p0+p1)/2) < 0: inward = -inward
        f = np.linspace(.1,.9,31)
        probes = p0[None,:]+f[:,None]*(p1-p0)+probe_offset*inward
        try:
            z, _ = sample_raster(path,probes[:,0],probes[:,1],crs,scale=scale,offset=z_offset,allow_nodata=True)
            depth = float(np.nanmedian(z))
        except ValueError:
            depth = None
        sides.append({"id":i,"start":p0.tolist(),"end":p1.tolist(),"inward":inward.tolist(),
                      "alfa_deg":float(np.degrees(np.arctan2(inward[1],inward[0])) % 360),
                      "length_m":float(np.linalg.norm(p1-p0)),"median_bed_level_m":depth})
    finite = [s for s in sides if s["median_bed_level_m"] is not None and np.isfinite(s["median_bed_level_m"])]
    suggested = min(finite,key=lambda s:s["median_bed_level_m"])["id"] if finite else 0
    return {"path":str(path),"crs":crs.to_string(),"z_sign":z_sign,"z_offset":float(z_offset),
            "hull":hull,"rectangle":rectangle,"corners":corners,"sides":sides,"suggested_side":suggested,
            "footprint_method":"AOI convex envelope" if aoi_path else "convex hull of extrema of every valid pixel row; pixel-corner support",
            "aoi_path":str(Path(aoi_path).resolve()) if aoi_path else None,"aoi_geometry":aoi_geometry,
            "valid_pixels":int(mask.sum())}


def domain_from_side(info, side_id, alfa_override=None):
    side = info["sides"][int(side_id)]
    alfa = side["alfa_deg"] if alfa_override is None else float(alfa_override) % 360
    es = np.array([np.cos(np.radians(alfa)),np.sin(np.radians(alfa))])
    en = np.array([-es[1],es[0]])
    points = np.asarray(info["hull"].exterior.coords)
    ps, pn = points@es, points@en
    origin = ps.min()*es+pn.min()*en
    L,W = float(np.ptp(ps)),float(np.ptp(pn))
    boundary = np.array([origin,origin+L*es,origin+L*es+W*en,origin+W*en,origin])
    return {"origin":origin,"es":es,"en":en,"L":L,"W":W,"alfa_deg":alfa,
            "side_id":int(side_id),"boundary":boundary,"alfa_overridden":alfa_override is not None}


def geojson_geometry(geometry, crs):
    import shapely
    transformer=Transformer.from_crs(crs,4326,always_xy=True)
    return mapping(shapely.transform(geometry,lambda xy: np.column_stack(transformer.transform(xy[:,0],xy[:,1]))))

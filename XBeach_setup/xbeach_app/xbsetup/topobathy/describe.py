"""Readable one-glance summaries of source metadata for the panel."""
from html import escape
from pathlib import Path
import math

from pyproj import CRS

METRES_PER_DEGREE = 111_320.0
GEOMETRY_NAMES = {"Point": "points", "MultiPoint": "multipoints", "LineString": "lines",
                  "MultiLineString": "multilines", "Polygon": "polygons", "MultiPolygon": "multipolygons"}


def _crs_text(crs_text):
    if not crs_text:
        return "<span style='color:#a42635'><b>CRS missing</b>: enter it in <i>CRS if missing</i>.</span>", None
    try:
        crs = CRS.from_user_input(crs_text)
    except Exception:
        return f"CRS {escape(crs_text)}", None
    kind = "geographic, degrees" if crs.is_geographic else "projected, metres" if crs.is_projected else "other"
    name = escape(crs.name) if crs.name and crs.name.lower() != "unknown" else ""
    code = escape(crs.to_string() if crs.to_epsg() is None else f"EPSG:{crs.to_epsg()}")
    return f"CRS {code}{' · ' + name if name else ''} ({kind})", crs


def _number(value, digits=4):
    return f"{value:,.{digits}f}".rstrip("0").rstrip(".") if abs(value) < 1e6 else f"{value:,.0f}"


def _extent(bounds, crs):
    west, south, east, north = bounds
    if crs is not None and crs.is_geographic:
        return f"extent {west:.4f}–{east:.4f}° E, {south:.4f}–{north:.4f}° N"
    return f"extent X {_number(west, 1)}–{_number(east, 1)}, Y {_number(south, 1)}–{_number(north, 1)}"


def _pixel(resolution, bounds, crs):
    rx, ry = resolution
    if crs is not None and crs.is_geographic:
        latitude = math.radians((bounds[1] + bounds[3]) / 2)
        mx, my = rx * METRES_PER_DEGREE * math.cos(latitude), ry * METRES_PER_DEGREE
        return f"pixel {rx:.6g}° × {ry:.6g}° (≈ {mx:.2g} × {my:.2g} m)"
    return f"pixel {rx:.6g} × {ry:.6g} m" if rx != ry else f"pixel {rx:.6g} m"


def _list(items, limit=8):
    items = [escape(str(item)) for item in items]
    return ", ".join(items[:limit]) + (f" … (+{len(items) - limit})" if len(items) > limit else "")


def source_summary(meta):
    """HTML summary of the dictionary returned by ``io.inspect_source``."""
    name = escape(Path(meta["path"]).name)
    crs_line, crs = _crs_text(meta.get("crs"))
    kind = meta["kind"]
    if kind == "raster":
        rows, cols = meta["shape"]
        bands = meta.get("bands", 1)
        head = f"Raster · {bands} band{'s' if bands != 1 else ''} · {cols:,} × {rows:,} pixels"
        details = [crs_line, _pixel(meta["resolution"], meta["bounds"], crs), _extent(meta["bounds"], crs)]
        z = meta.get("z_range")
        values = ("Values in file (band 1, sampled): "
                  f"{z[0]:.2f} to {z[1]:.2f}, before sign, units and offset" if z else
                  "<span style='color:#a42635'>No valid values found in band 1.</span>")
        lines = [" · ".join(details), values]
    elif kind == "vector":
        geometry = ", ".join(GEOMETRY_NAMES.get(g, g) for g in meta.get("geometry_types", [])) or "no geometry"
        head = f"Vector · {meta.get('features', 0):,} features ({geometry})"
        layers = meta.get("layers") or []
        layer = f"layer <b>{escape(str(meta.get('layer')))}</b>" + (f" of {len(layers)}" if len(layers) > 1 else "")
        lines = [" · ".join([crs_line, layer, _extent(meta["bounds"], crs)]),
                 "Attribute fields: " + (_list(meta["fields"]) if meta["fields"] else "none")]
    else:
        head = f"Table · {meta.get('features', 0):,} rows"
        lines = ["Columns: " + (_list(meta["fields"]) if meta["fields"] else "none"),
                 "Tables carry no CRS: enter the CRS of the X/Y columns in <i>CRS if missing</i>."]
    body = "<br>".join(lines)
    return (f"<div style='line-height:1.45;margin:4px 0'><b>{name}</b> — {head}<br>"
            f"<span style='color:#3d4b52'>{body}</span></div>")

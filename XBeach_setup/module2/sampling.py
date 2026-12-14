"""CRS-aware pixel-centre sampling with explicit missing-data policies."""
from pathlib import Path
import numpy as np
import rasterio
from rasterio.windows import Window
from scipy.ndimage import map_coordinates, distance_transform_edt
from pyproj import CRS, Transformer


def require(condition, message):
    if not condition:
        raise ValueError(message)


def metric_crs(value):
    crs = CRS.from_user_input(value)
    require(crs.is_projected and all(abs(a.unit_conversion_factor-1) < 1e-10 for a in crs.axis_info[:2]),
            "Scegli un CRS proiettato con coordinate in metri.")
    return crs


def sample_raster(path, x, y, work_crs, *, method="bilinear", band=1,
                  scale=1., offset=0., missing_value=None, categorical=False,
                  nodata_policy="block", max_fill_distance_m=0., allow_nodata=False):
    path = Path(path).expanduser().resolve()
    require(path.is_file(), f"File non trovato: {path}")
    require(method in ["nearest", "bilinear"], "Metodo: nearest oppure bilinear.")
    require(not categorical or method == "nearest", "I layer categorici richiedono nearest.")
    require(nodata_policy in ["block", "nearest"], "Politica NoData non riconosciuta.")
    x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float))
    require(np.isfinite(x).all() and np.isfinite(y).all(), "Coordinate non finite.")
    with rasterio.open(path) as src:
        require(src.crs is not None, f"CRS assente in {path.name}.")
        require(1 <= band <= src.count, "Banda raster inesistente.")
        tr = Transformer.from_crs(work_crs, src.crs, always_xy=True)
        xx, yy = tr.transform(x, y)
        col, row = (~src.transform)*(xx, yy)
        col, row = np.asarray(col)-.5, np.asarray(row)-.5
        c0, r0 = max(0, int(np.floor(col.min()))-3), max(0, int(np.floor(row.min()))-3)
        c1, r1 = min(src.width, int(np.ceil(col.max()))+4), min(src.height, int(np.ceil(row.max()))+4)
        require(c1 > c0 and r1 > r0, f"{path.name} non interseca la griglia.")
        a = src.read(band, window=Window(c0, r0, c1-c0, r1-r0), masked=True).astype(float).filled(np.nan)
        a = a*src.scales[band-1]+src.offsets[band-1]
        a[~np.isfinite(a)] = np.nan
        values = map_coordinates(a, [row-r0, col-c0], order=0 if method == "nearest" else 1,
                                 mode="constant", cval=np.nan, prefilter=False)
        values = values*float(scale)+float(offset)
        missing = ~np.isfinite(values)
        original_missing = int(missing.sum())
        filled = 0; max_distance = 0.
        if missing.any() and missing_value is not None:
            require(np.isfinite(missing_value), "Il valore sostitutivo deve essere finito e nelle unità finali.")
            values[missing] = float(missing_value); filled = original_missing
        elif missing.any() and nodata_policy == "nearest":
            require(max_fill_distance_m > 0, "Indica una distanza massima positiva per il riempimento.")
            valid = np.isfinite(a)
            require(valid.any(), "Nessun dato valido disponibile per il riempimento.")
            nearest = distance_transform_edt(~valid, return_distances=False, return_indices=True)
            rr = np.clip(np.rint(row[missing]-r0).astype(int), 0, a.shape[0]-1)
            cc = np.clip(np.rint(col[missing]-c0).astype(int), 0, a.shape[1]-1)
            nr, nc = nearest[0, rr, cc], nearest[1, rr, cc]
            sx, sy = src.transform*(nc+c0+.5, nr+r0+.5)
            wx, wy = Transformer.from_crs(src.crs, work_crs, always_xy=True).transform(sx, sy)
            distance = np.hypot(wx-x[missing], wy-y[missing])
            close = distance <= float(max_fill_distance_m)
            loc = np.flatnonzero(missing)
            values.flat[loc[close]] = a[nr[close], nc[close]]*scale+offset
            filled = int(close.sum())
            max_distance = float(distance[close].max()) if close.any() else 0.
        remaining = int((~np.isfinite(values)).sum())
        require(allow_nodata or remaining == 0,
                f"{path.name}: {remaining} nodi senza dati. Correggi la copertura o scegli esplicitamente "
                "un riempimento limitato/valore sostitutivo.")
        finite = values[np.isfinite(values)]
        require(finite.size > 0, "Nessun valore valido sulla griglia.")
        require(not categorical or np.allclose(finite, np.round(finite)), "Classi con valori non interi.")
        meta = {"source": str(path), "source_crs": str(src.crs), "method": method,
                "source_resolution": list(src.res), "scale": float(scale), "offset": float(offset),
                "nodata_policy": nodata_policy, "original_missing_nodes": original_missing,
                "filled_nodes": filled, "remaining_missing_nodes": remaining,
                "max_fill_distance_m": max_distance, "explicit_missing_value": missing_value,
                "min": float(finite.min()), "max": float(finite.max())}
    return values, meta

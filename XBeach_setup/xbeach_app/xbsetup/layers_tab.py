"""Step 3 · Bottom cover and spatial layers.

Sources are added like elevation sources in step 1 (workspace paths, uploads or the example folder).
A polygon file (e.g. a habitat or seabed-cover map) gets one row per class and one column per property
to assign: bed friction, erodibility and grain size (D50/D90). A raster gets one property. Every
property becomes one aligned layer on the nodes of the step 2 grid; the engine is grid.layers.
"""
from pathlib import Path
import html
import re

import numpy as np
import ipywidgets as w
from IPython.display import display, clear_output, Image

from .grid.class_ui import ERODIBILITY_STATES
from .grid.layers import interpolate_layers, ROLES
from .grid.vector_classes import (VECTOR_SUFFIXES, polygon_classes, class_key, class_label, read_polygons,
                                  grid_footprint, clip_polygons)
from .grid.export import export_bundle
from .grid.figures import layers_figure, load_coastline
from .grid.sampling import require
from .topobathy.uploads import save_uploads

RASTER_SUFFIXES = {".tif", ".tiff", ".asc", ".vrt", ".img"}
FRICTION = [("Manning n (s m^-1/3)", "manning"), ("Chézy C (m^0.5 s^-1)", "chezy"), ("cf (–)", "cf"),
            ("Nikuradse ks (m)", "nikuradse")]
RASTER_PROPERTIES = FRICTION + [("Erodible thickness (m)", "non_erodible"), ("D50 (mm)", "D50"), ("D90 (mm)", "D90")]
# base value offered for the friction types: typical sandy-bed values, to be checked for each site
BASE_DEFAULTS = {"manning": "0.02", "chezy": "55", "cf": "0.003", "nikuradse": "0.01"}
CLASS_HINTS = ("classe", "class", "class_name", "code", "codice", "tipo", "type", "habitat", "cover")
LABEL_HINTS = ("descrizione", "description", "desc", "name", "nome", "label")


def _number(text):
    text = str(text).strip().replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _safe_name(stem):
    name = re.sub(r"[^A-Za-z0-9_]", "_", stem).strip("_") or "layer"
    return name if name[0].isalpha() else f"L_{name}"


class VectorSource:
    """One polygon file: class attribute, optional description, properties and a class table."""

    def __init__(self, app, path):
        self.app, self.path = app, Path(path)
        self.title = w.HTML(f"<b>{html.escape(self.path.name)}</b>")
        self.remove = w.Button(description="Remove", layout=w.Layout(width="auto"))
        self.layer = w.Dropdown(description="Layer", layout=w.Layout(width="360px"))
        self.class_field = w.Dropdown(description="Classes", layout=w.Layout(width="300px"))
        self.label_field = w.Dropdown(description="Names", layout=w.Layout(width="300px"))
        self.friction = w.Checkbox(description="Bed friction", value=True, indent=False, layout=w.Layout(width="120px"))
        self.friction_type = w.Dropdown(options=FRICTION, value="manning", layout=w.Layout(width="230px"))
        self.erodibility = w.Checkbox(description="Erodibility", value=False, indent=False, layout=w.Layout(width="120px"))
        self.grain = w.Checkbox(description="Grain size D50 / D90 (mm)", value=False, indent=False, layout=w.Layout(width="230px"))
        self.overlap = w.Dropdown(description="Overlaps", options=[("Error", "error"), ("Last polygon wins", "last_wins")],
                                  layout=w.Layout(width="260px"))
        self.info = w.HTML()
        self.table = w.VBox()
        self.values = {}                                 # (class key or "base", property) -> widget value
        self.defaulted = []                              # classes that took the base value at the last build
        self.gdf = self.full = None
        self.area_key = None
        self.box = w.VBox([w.HBox([self.title, self.remove], layout=w.Layout(justify_content="space-between")),
                           self.info, w.HBox([self.layer, self.class_field, self.label_field], layout=w.Layout(flex_flow="row wrap")),
                           w.HBox([w.HTML("<b>Assign:</b>&nbsp;"), self.friction, self.friction_type, self.erodibility, self.grain],
                                  layout=w.Layout(flex_flow="row wrap", align_items="center")),
                           self.table, self.overlap],
                          layout=w.Layout(border="1px solid #dfe6ea", padding="10px", margin="0 0 10px 0"))
        self.box.add_class("xb-source")
        self.remove.on_click(lambda _: app.remove_source(self))
        self.layer.observe(self._layer_changed, names="value")
        for control in [self.class_field, self.label_field, self.friction, self.friction_type, self.erodibility,
                        self.grain]:
            control.observe(self._rebuild, names="value")
        self._read_layers()

    # -- reading ------------------------------------------------------------------------------
    def _read_layers(self):
        import pyogrio
        layers = [str(name) for name, _ in pyogrio.list_layers(self.path)]
        self.layer.options = layers
        self.layer.disabled = len(layers) < 2
        self.layer.value = layers[0]
        if self.gdf is None:
            self._layer_changed()

    def _layer_changed(self, _=None):
        try:
            self.full = read_polygons(self.path, self.layer.value if len(self.layer.options) > 1 else None)
            self.gdf, area_note = self._clip(self.full)
        except Exception as exc:
            self.gdf = None
            self.info.value = f"<span style='color:#a42635'>{html.escape(str(exc))}</span>"
            self.table.children = ()
            return
        fields = [c for c in self.gdf.columns if c != self.gdf.geometry.name]
        def pick(hints, default):
            lower = {c.lower(): c for c in fields}
            return next((lower[h] for h in hints if h in lower), default)
        candidates = [c for c in fields if 1 < self.gdf[c].nunique(dropna=False) <= 200]
        self.app._busy = True
        self.class_field.options = fields
        self.class_field.value = pick(CLASS_HINTS, candidates[0] if candidates else (fields[0] if fields else None))
        self.label_field.options = [("(none)", None)] + [(c, c) for c in fields]
        self.label_field.value = pick(LABEL_HINTS, None)
        self.app._busy = False
        repaired = self.gdf.attrs.get("repaired", 0)
        self.info.value = (f"<span style='color:#3d4b52'>{area_note} · CRS {html.escape(str(self.full.crs.to_string()))} · "
                           f"fields: {html.escape(', '.join(fields)) or 'none'}"
                           + (f" · <b>{repaired} invalid polygon{'s' if repaired > 1 else ''} repaired</b>" if repaired else "")
                           + "</span>")
        self._rebuild()

    def _clip(self, full):
        """Keep only the polygons, and the parts of them, inside the working area (grid or AOI)."""
        area = self.app.area()
        self.area_key = None if area is None else area["key"]
        if area is None:
            return full, (f"{len(full):,} polygons (whole file: generate the grid in step 2, or load a "
                          "step 1 project there, to keep only the classes in the area)")
        try:
            # clipped in the grid CRS, exactly as the interpolation does, so both see the same classes
            inside = clip_polygons(full.to_crs(area["crs"]), area["geometry"], area["label"])
        except ValueError as exc:
            raise ValueError(f"{self.path.name}: {exc}") from None
        inside.attrs["repaired"] = full.attrs.get("repaired", 0)
        return inside, f"{len(inside):,} of {len(full):,} polygons inside the {area['label']}"

    def area_changed(self):
        area = self.app.area()
        if self.full is not None and (None if area is None else area["key"]) != self.area_key:
            self._layer_changed()

    # -- table --------------------------------------------------------------------------------
    def properties(self):
        props = []
        if self.friction.value:
            props.append(self.friction_type.value)
        if self.erodibility.value:
            props.append("non_erodible")
        if self.grain.value:
            props += ["D50", "D90"]
        return props

    def _remember(self, key, prop, widget):
        self.values[(key, prop)] = widget.value

    def _input(self, key, prop):
        stored = self.values.get((key, prop))
        if prop == "non_erodible":
            empty = "Choose…" if key == "base" else "Base value"
            widget = w.Dropdown(options=[(empty, None)] + ERODIBILITY_STATES, value=stored, layout=w.Layout(width="170px"))
        else:
            widget = w.Text(value=stored or "", placeholder="value" if key == "base" else "empty = base",
                            layout=w.Layout(width="110px"))
        widget.observe(lambda change, k=key, p=prop, wd=widget: self._remember(k, p, wd), names="value")
        return widget

    def _rebuild(self, _=None):
        if self.app._busy or self.gdf is None or not self.class_field.value:
            return
        self.friction_type.disabled = not self.friction.value
        classes = polygon_classes(self.gdf, self.class_field.value)
        labels = {}
        if self.label_field.value:
            for value, label in zip(self.gdf[self.class_field.value], self.gdf[self.label_field.value]):
                labels.setdefault(class_key(value), str(label))
        props = self.properties()
        heads = ["Class", "Name" if self.label_field.value else "", "Polygons"] + [self._unit_label(p) for p in props]
        widths = ["110px", "1fr" if self.label_field.value else "0px", "70px"] + [
            "175px" if p == "non_erodible" else "115px" for p in props]
        cells = [w.HTML(f"<b style='color:#3d4b52'>{html.escape(h)}</b>") for h in heads]
        self.inputs = {}
        for c in classes:
            key = class_key(c["class"])
            name = labels.get(key, "")
            cells += [w.HTML(f"<code>{html.escape(c['label'].strip(chr(34)))}</code>"),
                      w.HTML(f"<span title='{html.escape(name)}'>{html.escape(name)}</span>"),
                      w.HTML(f"{c['feature_count']}")]
            for prop in props:
                widget = self._input(key, prop); self.inputs[(key, prop)] = widget; cells.append(widget)
        if props:
            cells += [w.HTML("<b>Base value</b>"),
                      w.HTML("<i style='color:#5b6b73'>everything not defined: classes left empty and nodes "
                             "outside every polygon</i>"), w.HTML("")]
            for prop in props:
                if ("base", prop) not in self.values and prop in BASE_DEFAULTS:
                    self.values[("base", prop)] = BASE_DEFAULTS[prop]
                widget = self._input("base", prop); self.inputs[("base", prop)] = widget; cells.append(widget)
        self.classes, self.labels = classes, labels
        self.table.children = (w.GridBox(cells, layout=w.Layout(grid_template_columns=" ".join(widths),
                                                                 grid_gap="4px 10px", align_items="center",
                                                                 width="100%")),) if props else (
            w.HTML("<p style='color:#5b6b73'>Tick at least one property to assign.</p>"),)
        self.app.invalidate()

    @staticmethod
    def _unit_label(prop):
        return {"manning": "Manning n", "chezy": "Chézy C", "cf": "cf", "nikuradse": "ks (m)",
                "non_erodible": "Erodibility", "D50": "D50 (mm)", "D90": "D90 (mm)"}[prop]

    # -- class map --------------------------------------------------------------------------
    def class_map(self, grid):
        """Cover class of every node (0 = outside every polygon; later polygons win), for maps and export."""
        import shapely
        gdf = self.gdf.to_crs(grid["crs"])
        order = {class_key(c["class"]): k for k, c in enumerate(self.classes, start=1)}
        points = shapely.points(grid["x"], grid["y"])
        codes = np.zeros(grid["x"].shape, int)
        for geometry, value in zip(gdf.geometry, gdf[self.class_field.value]):
            codes[shapely.intersects(geometry, points)] = order[class_key(value)]
        labels = []
        for c in self.classes:
            code = c["label"].strip('"')
            name = self.labels.get(class_key(c["class"]), "")
            labels.append(f"{code} · {name}" if name and name != code else code)
        return {"name": f"{_safe_name(self.path.stem)}_cover", "title": f"Cover classes ({self.class_field.value})",
                "codes": codes, "labels": labels, "classes": [c["class"] for c in self.classes],
                "source": str(self.path), "class_field": self.class_field.value, "label_field": self.label_field.value}

    # -- specifications -----------------------------------------------------------------------
    def specs(self):
        require(self.gdf is not None, f"{self.path.name}: the file could not be read.")
        props = self.properties()
        require(props, f"{self.path.name}: tick at least one property to assign.")
        stem = _safe_name(self.path.stem)
        layer = self.layer.value if len(self.layer.options) > 1 else None
        out, by_class, self.defaulted = [], {}, []
        for prop in props:
            raw = self.inputs[("base", prop)].value
            base = raw if prop == "non_erodible" else _number(raw)
            require(prop == "non_erodible" or not str(raw).strip() or base is not None,
                    f"{self.path.name}: the base {self._unit_label(prop)} must be a number.")
            records = []
            for c in self.classes:
                key = class_key(c["class"])
                raw = self.inputs[(key, prop)].value
                value = raw if prop == "non_erodible" else _number(raw)
                if value is None and base is not None:
                    value = base
                    if c["label"] not in self.defaulted:
                        self.defaulted.append(c["label"])
                require(value is not None, f"{self.path.name}: enter {self._unit_label(prop)} for class {c['label']}, "
                                           "or a base value for everything not defined.")
                records.append({"class": c["class"], "value": float(value)})
                by_class.setdefault(key, {})[prop] = float(value)
            if base is not None:
                by_class.setdefault("base", {})[prop] = float(base)
            spec = dict(role=prop, name=f"{stem}_{prop}", path=str(self.path), layer=layer,
                        class_field=self.class_field.value, class_values=records, overlap_policy=self.overlap.value,
                        input_units="mm" if prop in ("D50", "D90") else ("m" if prop in ("non_erodible", "nikuradse") else ROLES[prop][0]))
            if base is not None:
                spec["default_value"] = float(base)
            out.append(spec)
        if "D50" in props:
            for key, values in by_class.items():
                if not {"D50", "D90"} <= set(values):
                    continue
                label = "the base value" if key == "base" else class_label(next(c["class"] for c in self.classes if class_key(c["class"]) == key))
                require(values["D90"] >= values["D50"] > 0, f"{self.path.name}: D90 ≥ D50 > 0 required for {label}.")
        return out


class RasterSource:
    """One raster: one property, sampled on the grid nodes."""

    def __init__(self, app, path):
        self.app, self.path = app, Path(path)
        self.title = w.HTML(f"<b>{html.escape(self.path.name)}</b>")
        self.remove = w.Button(description="Remove", layout=w.Layout(width="auto"))
        self.prop = w.Dropdown(description="Property", options=RASTER_PROPERTIES, value="manning", layout=w.Layout(width="330px"))
        self.method = w.Dropdown(description="Method", options=["bilinear", "nearest"], layout=w.Layout(width="220px"))
        self.missing = w.Text(description="NoData value", placeholder="empty = block", layout=w.Layout(width="230px"))
        self.box = w.VBox([w.HBox([self.title, self.remove], layout=w.Layout(justify_content="space-between")),
                           w.HBox([self.prop, self.method, self.missing], layout=w.Layout(flex_flow="row wrap"))],
                          layout=w.Layout(border="1px solid #dfe6ea", padding="10px", margin="0 0 10px 0"))
        self.box.add_class("xb-source")
        self.remove.on_click(lambda _: app.remove_source(self))
        for control in [self.prop, self.method, self.missing]:
            control.observe(lambda _: app.invalidate(), names="value")

    def specs(self):
        prop = self.prop.value
        spec = dict(role=prop, name=f"{_safe_name(self.path.stem)}_{prop}", path=str(self.path), method=self.method.value,
                    input_units="mm" if prop in ("D50", "D90") else ("m" if prop in ("non_erodible", "nikuradse") else ROLES[prop][0]))
        missing = _number(self.missing.value)
        if self.missing.value.strip():
            require(missing is not None, f"{self.path.name}: the NoData value must be a number.")
            spec["default_value"] = missing
        return [spec]


class LayersApp:
    """Panel of step 3. Reads the grid of the step 2 panel (``grid_app.grid``) when it is needed."""

    def __init__(self, base_dir, grid_app):
        self.base = Path(base_dir).expanduser().resolve()
        self.grid_app = grid_app
        self.sources, self.layers, self.covers, self.last_export, self._busy = [], [], [], None, False
        self.grid_status = w.HTML()
        self.refresh_grid = w.Button(description="Check grid from step 2", layout=w.Layout(width="auto"))
        self.folder = w.Text(description="Data folder", value=str(self.base / "Example"), layout=w.Layout(width="90%"))
        self.scan = w.Button(description="Read example folder", layout=w.Layout(width="auto"))
        self.paths = w.Textarea(description="Data paths", placeholder="One path per line; GeoPackage, GeoJSON, Shapefile or GeoTIFF",
                                layout=w.Layout(width="90%", height="64px"))
        self.add_paths = w.Button(description="Add listed files", layout=w.Layout(width="auto"))
        self.upload = w.FileUpload(description="Upload files", multiple=True,
                                   accept=",".join(sorted(VECTOR_SUFFIXES | RASTER_SUFFIXES | {".shx", ".dbf", ".prj", ".cpg", ".zip"})))
        self.import_upload = w.Button(description="Import uploads", layout=w.Layout(width="auto"))
        self.upload_status = w.HTML()
        self.rows = w.VBox()
        self.run = w.Button(description="Interpolate layers on the grid", button_style="primary", layout=w.Layout(width="auto"))
        self.name = w.Text(description="Run name", value="bottom_cover")
        self.destination = w.Text(description="Output folder", value=str(self.base / "output_layers"), layout=w.Layout(width="90%"))
        self.figure_format = w.Dropdown(description="Map format", options=[("PNG, 300 dpi", "png"), ("PDF, vector", "pdf"),
                                                                           ("SVG, vector", "svg")])
        self.export = w.Button(description="Export grid with layers", button_style="success", disabled=True, layout=w.Layout(width="auto"))
        self.status = w.HTML(); self.output = w.Output()
        self.widget = w.VBox([
            w.HTML("<h2>Step 3 · Bottom cover and layers</h2><p>Spatial properties on the nodes of the step 2 grid: bed "
                   "friction, erodibility and grain size, from polygon maps (one value per class) or rasters.</p>"),
            w.HTML("<h3>Grid</h3>"), self.grid_status, self.refresh_grid,
            w.HTML("<h3>Layer sources</h3><p>Add files like the elevation sources of step 1: paths in the workspace, "
                   "uploads, or the example folder. For Shapefiles upload .shp/.shx/.dbf/.prj together, or a ZIP.</p>"),
            self.folder, self.scan, self.paths, self.add_paths, w.HBox([self.upload, self.import_upload]), self.upload_status,
            self.rows,
            w.HTML("<h3>Interpolate</h3>"), self.run, self.output,
            w.HTML("<h3>Export</h3><p>A complete spatial bundle: the step 2 grid with every layer, its class tables and "
                   "the maps.</p>"),
            self.name, self.destination, self.figure_format, self.export, self.status], layout=w.Layout(width="100%"))
        self.refresh_grid.on_click(lambda _: self.refresh())
        self.scan.on_click(self.load_example); self.add_paths.on_click(self.add_listed)
        self.import_upload.on_click(self.load_uploads); self.run.on_click(self.interpolate); self.export.on_click(self.save)
        self.refresh()

    # -- grid ---------------------------------------------------------------------------------
    @property
    def grid(self):
        return self.grid_app.grid

    def area(self):
        """Working area used to clip the polygon files: the grid footprint, else the AOI loaded in step 2."""
        import shapely
        g = self.grid
        if g is not None:
            footprint = grid_footprint(g["x"], g["y"])
            return {"geometry": footprint, "crs": g["crs"], "label": "grid footprint",
                    "key": ("grid", id(g), g["x"].shape)}
        info = getattr(self.grid_app, "info", None)
        if info and info.get("aoi_geometry") is not None:
            return {"geometry": info["aoi_geometry"], "crs": info["crs"], "label": "AOI",
                    "key": ("aoi", id(info["aoi_geometry"]))}
        return None

    def refresh(self):
        g = self.grid
        if g is None:
            self.grid_status.value = ("<p style='color:#a42635'>No grid yet: generate one in <b>2 · Grid</b>, "
                                      "then come back.</p>")
        else:
            q = g["quality"]
            self.grid_status.value = (f"<p style='color:#245c48'>Using the step 2 grid: {q['nx']} × {q['ny']} cells, "
                                      f"{q['nodes']:,} nodes, {html.escape(g['crs'])}.</p>")
        if self.layers and g is not None and self.layers[0]["values"].shape != g["x"].shape:
            self.invalidate()
        for source in self.sources:
            if isinstance(source, VectorSource):
                source.area_changed()

    # -- sources ------------------------------------------------------------------------------
    def add_source(self, path):
        path = Path(path).expanduser()
        path = path if path.is_absolute() else self.base / path
        require(path.is_file(), f"File not found: {path}")
        suffix = path.suffix.lower()
        if suffix in VECTOR_SUFFIXES:
            source = VectorSource(self, path)
        elif suffix in RASTER_SUFFIXES:
            source = RasterSource(self, path)
        else:
            raise ValueError(f"Unsupported format: {path.name}. Use GeoPackage, GeoJSON, Shapefile or a raster.")
        self.sources.append(source)
        self.rows.children = tuple(s.box for s in self.sources)
        self.invalidate()
        return source

    def remove_source(self, source):
        self.sources.remove(source)
        self.rows.children = tuple(s.box for s in self.sources)
        self.invalidate()

    def _add_many(self, paths):
        added, errors = 0, []
        for path in paths:
            try:
                self.add_source(path); added += 1
            except Exception as exc:
                errors.append(f"{Path(path).name}: {exc}")
        return added, errors

    def load_example(self, _=None):
        root = Path(self.folder.value).expanduser()
        if not root.is_dir():
            self.message(f"Folder not found: {root}", True)
            return
        found = sorted(p for p in root.rglob("*") if p.suffix.lower() in VECTOR_SUFFIXES | RASTER_SUFFIXES
                       and "Topography" not in p.parts and not any(part.startswith("_") for part in p.parts)
                       and p.suffix.lower() != ".json")
        added, errors = self._add_many(found)
        self.message(f"Added {added} layer sources from {root}." + (" " + " ".join(errors) if errors else ""),
                     bool(errors) or not added)

    def add_listed(self, _=None):
        added, errors = self._add_many([line.strip() for line in self.paths.value.splitlines() if line.strip()])
        self.message(f"Added {added} files." + (" " + " ".join(errors) if errors else ""), bool(errors))

    def load_uploads(self, _=None):
        try:
            items = [{"name": item["name"], "content": bytes(item["content"])} for item in self.upload.value]
            paths = save_uploads(items, self.base / "uploads")
            main = [p for p in paths if Path(p).suffix.lower() in VECTOR_SUFFIXES | RASTER_SUFFIXES]
            added, errors = self._add_many(main)
            self.upload.value = ()
            self.message(f"Saved and added {added} files." + (" " + " ".join(errors) if errors else ""), bool(errors))
        except Exception as exc:
            self.message(f"Upload failed: {exc}", True)
        self.upload_status.value = self.status.value

    # -- run ----------------------------------------------------------------------------------
    def invalidate(self):
        self.layers, self.covers = [], []; self.export.disabled = True

    def specs(self):
        require(self.sources, "Add at least one layer source.")
        out = []
        for source in self.sources:
            out += source.specs()
        return out

    def interpolate(self, _=None):
        try:
            self.refresh()
            require(self.grid is not None, "Generate a grid in step 2 first.")
            self.layers = interpolate_layers(self.grid, self.specs())
            self.covers = [s.class_map(self.grid) for s in self.sources if isinstance(s, VectorSource)]
            self.export.disabled = not np.isfinite(self.grid["z"]).all()
            self._preview()
            names = ", ".join(layer["name"] for layer in self.layers)
            defaulted = [f"{s.path.name}: {', '.join(l.strip(chr(34)) for l in s.defaulted)}"
                         for s in self.sources if getattr(s, "defaulted", None)]
            self.message(f"{len(self.layers)} layer{'s' if len(self.layers) > 1 else ''} on the grid: {names}."
                         + (" Base value used for the empty classes of " + "; ".join(defaulted) + "." if defaulted else ""))
        except Exception as exc:
            self.invalidate(); self.message(str(exc), True)

    def _preview(self):
        import io
        import matplotlib.pyplot as plt
        with self.output:
            clear_output(wait=True)
            fig = layers_figure(self.grid, self.layers, coastline=load_coastline(self.grid), classes=self.covers)
            if fig is not None:
                buffer = io.BytesIO(); fig.savefig(buffer, format="png", dpi=110, bbox_inches="tight"); plt.close(fig)
                display(Image(data=buffer.getvalue(), width=1000))

    def save(self, _=None):
        try:
            require(self.layers, "Interpolate the layers first.")
            self.last_export = export_bundle(self.grid, self.layers, self.destination.value, self.name.value,
                                             self.figure_format.value, classes=self.covers)
            self.message(f"Exported: {self.last_export}")
        except Exception as exc:
            self.message(str(exc), True)

    def message(self, text, error=False):
        self.status.value = f'<p style="color:{"#a52233" if error else "#245c48"}">{html.escape(text)}</p>'

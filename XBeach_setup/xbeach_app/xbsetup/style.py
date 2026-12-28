"""Look of the web app: one style sheet, section cards and small (?) help panels.

Everything here is presentation only. ``cardify`` regroups a panel's widgets into cards at each <h3>
heading; ``attach_help`` puts a (?) panel next to a given control without changing the panel's code.
"""
import html
import re

import ipywidgets as w

ACCENT = "#0f6b8f"
CSS = """
<style>
.xb-app { --xb-accent:#0f6b8f; --xb-accent-dark:#0b5470; --xb-ink:#17262d; --xb-muted:#5b6b73;
          --xb-line:#dfe6ea; --xb-bg:#f3f6f8; font-family: Inter, "Segoe UI", system-ui, -apple-system, sans-serif;
          color: var(--xb-ink); }
body, .jp-Notebook, .jp-Cell, .jp-OutputArea-output { background: #f3f6f8 !important; }
.xb-app h1, .xb-app h2, .xb-app h3 { font-family: inherit; color: var(--xb-ink); letter-spacing: -.01em; }
.xb-header { background: linear-gradient(120deg, #0b5470 0%, #0f6b8f 55%, #2f8fbd 100%); color: white;
             border-radius: 14px; padding: 18px 22px 14px 22px; margin: 4px 0 12px 0;
             box-shadow: 0 6px 18px rgba(11, 84, 112, .18); }
.xb-header h1 { color: white !important; margin: 0 0 2px 0; font-size: 26px; font-weight: 700; }
.xb-header p { color: rgba(255,255,255,.88); margin: 4px 0 0 0; }
.xb-header code { background: rgba(255,255,255,.16); color: white; padding: 1px 6px; border-radius: 6px; }
.xb-header .xb-version { color: rgba(255,255,255,.75); font-size: 12px; }
.xb-site { background: white; border: 1px solid var(--xb-line); border-radius: 12px; padding: 8px 12px;
           margin-bottom: 10px; box-shadow: 0 1px 3px rgba(23,38,45,.05); }
.xb-card { background: white; border: 1px solid var(--xb-line); border-radius: 12px; padding: 6px 16px 12px 16px !important;
           margin: 0 0 12px 0; box-shadow: 0 1px 3px rgba(23,38,45,.05); }
.xb-hero { background: transparent; padding: 0 2px 4px 2px; }
.xb-hero h2 { font-size: 20px; margin: 4px 0 2px 0; }
.xb-hero p, .xb-card p { color: var(--xb-muted); line-height: 1.45; }
.xb-card h3 { font-size: 15.5px; font-weight: 650; margin: 10px 0 4px 0; display: flex; align-items: center; gap: 8px; }
.xb-step { display: inline-flex; align-items: center; justify-content: center; width: 22px; height: 22px;
           border-radius: 50%; background: var(--xb-accent); color: white; font-size: 12px; font-weight: 700; }
/* Tabs as pills, wide enough for their titles */
.xb-app .lm-TabBar-tab, .xb-app .p-TabBar-tab { flex: 0 0 auto !important; max-width: none !important; min-width: 0 !important; }
.xb-app .lm-TabBar, .xb-app .p-TabBar { border-bottom: none !important; margin-bottom: 8px; }
.xb-app .lm-TabBar-tab, .xb-app .p-TabBar-tab { border: 1px solid var(--xb-line) !important; border-radius: 999px !important;
           background: white !important; margin-right: 6px !important; padding: 0 14px !important; min-height: 30px;
           line-height: 30px !important; color: var(--xb-muted) !important; font-weight: 550; }
.xb-app .lm-TabBar-tab.lm-mod-current, .xb-app .p-TabBar-tab.p-mod-current { background: var(--xb-accent) !important;
           color: white !important; border-color: var(--xb-accent) !important; }
.xb-app .lm-TabBar-tab:hover { border-color: var(--xb-accent) !important; }
.xb-app .widget-tab-contents, .xb-app .p-TabPanel-tabContents, .xb-app .lm-TabPanel-tabContents { border: none !important;
           background: transparent !important; padding: 2px !important; }
/* Buttons */
.xb-app .jupyter-button, .xb-app .widget-button { border-radius: 8px !important; border: 1px solid var(--xb-line) !important;
           background: white !important; color: var(--xb-ink) !important; font-weight: 550; padding: 0 14px !important;
           box-shadow: 0 1px 2px rgba(23,38,45,.06); transition: all .12s ease-in-out; }
.xb-app .jupyter-button:hover:enabled, .xb-app .widget-button:hover:enabled { border-color: var(--xb-accent) !important;
           color: var(--xb-accent) !important; box-shadow: 0 2px 6px rgba(15,107,143,.18); }
.xb-app .jupyter-button.mod-primary, .xb-app .jupyter-button.mod-success, .xb-app .jupyter-button.mod-info {
           background: var(--xb-accent) !important; border-color: var(--xb-accent) !important; color: white !important; }
.xb-app .jupyter-button.mod-primary:hover:enabled, .xb-app .jupyter-button.mod-success:hover:enabled {
           background: var(--xb-accent-dark) !important; color: white !important; }
.xb-app .jupyter-button:disabled { opacity: .45; }
/* Buttons keep their natural width instead of stretching across a card */
.xb-app .widget-vbox > .jupyter-button, .xb-app .widget-vbox > .widget-button { align-self: flex-start; min-width: 200px; }
/* Inputs */
.xb-app input[type=text], .xb-app input[type=number], .xb-app select, .xb-app textarea {
           border-radius: 7px !important; border: 1px solid #cfd9de !important; }
.xb-app input:focus, .xb-app select:focus, .xb-app textarea:focus { border-color: var(--xb-accent) !important;
           box-shadow: 0 0 0 3px rgba(15,107,143,.15) !important; outline: none; }
.xb-app .widget-label, .xb-app .widget-label-basic { color: #3d4b52; }
/* Help (?) panels */
.xb-help { display: inline-block; vertical-align: middle; margin-left: 4px; position: relative; }
.xb-help > summary { list-style: none; cursor: pointer; width: 20px; height: 20px; border-radius: 50%;
           background: #e8f1f5; color: var(--xb-accent); font-weight: 700; font-size: 12px; text-align: center;
           line-height: 20px; border: 1px solid #c7dde6; user-select: none; }
.xb-help > summary::-webkit-details-marker { display: none; }
.xb-help[open] > summary { background: var(--xb-accent); color: white; border-color: var(--xb-accent); }
/* Opens as a small popover over the content, so nothing below moves. */
.xb-help > div { position: absolute; left: -6px; top: 26px; z-index: 1000; width: min(560px, 78vw);
           padding: 10px 14px; background: white; border: 1px solid #c7dde6; border-left: 4px solid var(--xb-accent);
           border-radius: 8px; color: #2c3b42; font-weight: 400; font-size: 13px; line-height: 1.5;
           box-shadow: 0 8px 24px rgba(23,38,45,.16); white-space: normal; }
.xb-card, .widget-hbox, .widget-vbox, .widget-box { overflow: visible !important; }
.xb-tip { margin: -2px 0 2px 0; }
/* Leaflet (1,1) label; no default white box around text markers */
.xb-app .leaflet-div-icon { background: transparent !important; border: none !important; }
.xb-origin { background: white; border: 2px solid #b3203a; color: #b3203a; border-radius: 8px; font: 700 12px/1.2 Inter, system-ui, sans-serif;
           padding: 2px 6px; white-space: nowrap; box-shadow: 0 2px 6px rgba(0,0,0,.25); }
.xb-axis { color: #b3203a; font: 700 13px/1 Inter, system-ui, sans-serif; text-shadow: 0 0 3px white, 0 0 3px white; }
</style>
"""

SECTION_HELP = {
    "Area of interest": "The AOI polygon bounds the model area; the app picks its UTM zone as the working metric CRS "
               "(or use the one you enter). <b>Read example folder</b> loads the example data mounted in the workspace. "
               "Your own files go in the workspace folder, or are uploaded below.",
    "Input and offshore side": "Load the project exported by step 1 (filled in automatically after its export), or any "
               "projected GeoTIFF of elevations. Then choose the offshore side by clicking a blue side on the map: the "
               "grid is the rectangle around all valid data, oriented on that side.",
    "Sources": "Each row is one file. <b>Role</b>: topography (land, LiDAR), bathymetry, mixed elevations or coastline. "
               "<b>Elevation from</b>: an attribute field, the geometry's Z or a constant. Every source needs a "
               "<b>vertical offset</b>: final elevation = value read × unit conversion × sign + offset. Enter 0 to keep "
               "the file's values; no datum conversion is ever applied. Enter the CRS only if the file has none.",
    "Surface and blending": "Land and sea surfaces are interpolated separately. With the <b>coastal constraint</b> the "
               "coastline gets the elevation you set, topography is used on the land side and bathymetry on the sea side; "
               "islands seen in the DTMs keep their surveyed elevations. <b>Junction blending</b> is the width over which "
               "the two surfaces are joined. The <b>offshore extension</b> continues the seabed linearly to the AOI where "
               "surveys stop. <b>Max TIN edge</b> and <b>data distance</b> stop interpolation across large gaps.",
    "Export": "Each export goes to a new folder named after the Site / run ID and the time, so nothing is overwritten.",
    "Grid": "The grid is a rectangle around all the data. <b>Cross-shore</b> is the direction from the offshore side to "
            "land (XBeach index i), <b>alongshore</b> the other one (index j). Cell (1,1) is the offshore corner marked on "
            "the map. Generate the grid, check the preview and the numbers, then add layers and export.",
    "Layer sources": "Each polygon file gets one row per class, read from the attribute you choose (e.g. CLASSE); "
            "pick an attribute with readable names (e.g. DESCRIZIONE) to show next to the codes. Tick the properties to "
            "assign and type a value for every class: bed friction (one friction type for the whole model), erodibility "
            "(non-erodible = 0 m of erodible sediment, e.g. rock or seagrass on matte), grain size D50/D90 in mm. The "
            "base value applies to everything not defined: classes left empty and nodes no polygon covers (land, or "
            "sea beyond the map). For friction it starts at a typical sandy-bed value: check it for your site. "
            "Only the classes inside the grid (or the AOI) are listed. A raster gives one property.",
    "Optional layers": "Spatial values on the same grid nodes: Manning roughness, erodible thickness (non_erodible: "
            "0 m stops erosion), grain size D50/D90 and other physical fields. From a raster (bilinear for continuous "
            "values, nearest for classes) or from polygons, with one value per class read from your GeoJSON.",
}

CONTROL_HELP = {
    "zero_offsets": "The vertical offset is added after units and sign, e.g. to move a survey from its own datum to "
                    "mean sea level. 0 m keeps the file's elevations. This button sets 0 m on every row explicitly.",
    "coast_constraint": "Forces the surface to the coastline elevation along the coastline, keeps topography on land "
                    "and bathymetry at sea, and preserves islands found in the DTMs. Untick only if the coastline is "
                    "unreliable.",
    "overlap": "Only used without the coastal constraint, where land and sea surveys overlap: interpolate between them, "
               "or let topography or bathymetry prevail.",
    "fill": "Fills remaining gaps with the nearest value up to this distance. 0 = off; gaps then stay visible on the "
            "coverage map.",
    "side": "The offshore side is where XBeach imposes the waves. The red arrow points from sea to land. "
            "<b>alfa</b> is the grid's rotation, counter-clockwise from East; it is not a wave direction. Exported "
            "coordinates are already rotated, so XBeach uses alfa = 0.",
    "policy": "What to do with grid nodes where the topobathymetry has no data: block the export (safest), or fill "
              "them with the nearest value within the maximum distance, which is recorded in the manifest.",
    "figure_format": "Format of the publication map in figures/: PNG at 300 dpi for slides and documents, PDF or SVG "
                     "(vector) to edit or print. A quick PNG preview is always saved too.",
    "add_layer": "Adds one spatial layer. For GeoJSON polygons choose <b>Assign by class</b>, read the classes and "
                 "type a value for each; or use a numeric attribute, or one uniform value inside the polygons.",
}


def help_html(text):
    return f"<details class='xb-help'><summary title='Help'>?</summary><div>{text}</div></details>"


def tip(text):
    widget = w.HTML(help_html(text)); widget.add_class("xb-tip")
    return widget


def _heading(value):
    match = re.match(r"\s*<h3>(.*?)</h3>(.*)", value, re.S)
    return (re.sub("<[^>]+>", "", match.group(1)).strip(), match.group(2)) if match else (None, None)


def cardify(panel, step=None):
    """Group the children of ``panel`` into cards that start at each <h3> heading."""
    cards, current, hero = [], [], []
    for child in panel.children:
        value = getattr(child, "value", None)
        title, rest = _heading(value) if isinstance(value, str) else (None, None)
        if isinstance(value, str) and value.lstrip().startswith("<h2>") and not cards and not current:
            if step is not None:
                child.value = value.replace("<h2>", f"<h2><span class='xb-step'>{step}</span> ", 1)
            child.add_class("xb-hero"); hero.append(child); continue
        if title is not None:
            if current:
                cards.append(current)
            help_part = help_html(SECTION_HELP[title]) if title in SECTION_HELP else ""
            child.value = f"<h3>{html.escape(title)}{help_part}</h3>{rest}"
            current = [child]
        else:
            current.append(child)
    if current:
        cards.append(current)
    boxes = []
    for group in cards:
        box = w.VBox(group, layout=w.Layout(width="100%")); box.add_class("xb-card"); boxes.append(box)
    panel.children = tuple(hero + boxes)
    return panel


def attach_help(root, control, text):
    """Insert a (?) panel right after ``control`` in whichever box holds it."""
    def walk(box):
        children = list(getattr(box, "children", ()))
        for i, child in enumerate(children):
            if child is control:
                box.children = tuple(children[:i + 1] + [tip(text)] + children[i + 1:])
                return True
            if walk(child):
                return True
        return False
    return walk(root)

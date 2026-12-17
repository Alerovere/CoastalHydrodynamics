"""Tabbed web application: one page that chains every XBeach setup step.

The app is served by Voilà (see ``app.ipynb``). Each step keeps its own panel and
its own exported folder inside the workspace, so a step can be repeated without
touching the others.
"""
from pathlib import Path
import html
import re

import ipywidgets as w
from IPython.display import display

from . import __version__
from .grid.ui import GridApp, default_workspace
from .topobathy.ui import TopobathyApp
from .layers_tab import LayersApp
from . import style

PLANNED = {
    "Forcing": (
        "Step 4 · Forcing",
        [
            "Offshore waves from a time series (CSV, CMEMS or ERA5) converted to an XBeach JONSWAP table.",
            "Water level: tide series or constant level, with an optional sea-level-rise offset.",
            "Simulation start and end dates, checked against the forcing coverage.",
        ],
    ),
    "Run package": (
        "Step 5 · Run package",
        [
            "Validated params.txt presets (e.g. storm impact with surfbeat, non-hydrostatic run-up) plus an advanced editor.",
            "One downloadable ZIP with every XBeach input, a manifest and launch scripts for Docker, Linux/HPC (SLURM) and Windows.",
            "Optional local run in the XBeach engine container for small cases.",
        ],
    ),
    "Results": (
        "Step 6 · Results",
        [
            "Upload xboutput.nc (or the finished run folder) and check that it matches its run package.",
            "Maps, cross-shore profiles and time series: bed change, maximum water level, wave height, inundation.",
            "Export to GeoTIFF, NetCDF, CSV and PNG.",
        ],
    ),
}


def _planned_panel(title, items):
    bullets = "".join(f"<li style='margin:4px 0'>{html.escape(item)}</li>" for item in items)
    hero = w.HTML(f"<h2>{html.escape(title)}</h2>"); hero.add_class("xb-hero")
    card = w.VBox([w.HTML("<h3>Coming next</h3><p>This step is planned and will appear here.</p>"
                          f"<ul style='color:#3d4b52;line-height:1.5'>{bullets}</ul>")]); card.add_class("xb-card")
    return w.VBox([hero, card])


def _refresh_map(map_widget):
    """Leaflet maps created in a hidden tab need a resize once the tab is shown."""
    height = map_widget.layout.height or "400px"
    if height.endswith("px"):
        pixels = float(height[:-2])
        # Alternate by one pixel: a real size change makes Leaflet recompute its tiles.
        map_widget.layout.height = f"{pixels + 1:g}px" if pixels % 2 == 0 else f"{pixels - 1:g}px"


class XBeachSetupApp:
    """Container for the step panels; holds no modelling logic itself."""

    def __init__(self, workspace=None):
        self.workspace = Path(workspace or default_workspace()).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.topobathy = TopobathyApp(self.workspace)
        self.grid = GridApp(self.workspace)
        self.layers = LayersApp(self.workspace, self.grid)
        # Registered after the panel's own handler, so it runs once the export exists.
        self.topobathy.export.on_click(self._handoff_to_grid)
        self._style_panels()

        self.handoff = w.HTML()
        self.site_id = w.Text(description="Site / run ID", placeholder="e.g. G42 or Liguria_2026",
                              style={"description_width": "110px"}, layout=w.Layout(width="420px"))
        self.site_note = w.HTML("<span style='color:#5b6b73'>Used for export folders, map titles and the run package. "
                                "Letters, digits, hyphens and underscores.</span>")
        self.site_id.observe(self._site_changed, names="value")
        names = ["Topobathymetry", "Grid", "Bottom cover & layers"] + list(PLANNED)
        panels = [self.topobathy.widget, w.VBox([self.handoff, self.grid.widget]), self.layers.widget]
        panels += [_planned_panel(*PLANNED[name]) for name in PLANNED]
        self.tabs = w.Tab(children=panels, titles=[f"{i + 1} · {name}" for i, name in enumerate(names)])
        self.tabs.observe(self._tab_changed, names="selected_index")

        header = w.HTML(
            "<div class='xb-header'>"
            "<div style='display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px'>"
            "<h1>XBeach Setup</h1>"
            f"<span class='xb-version'>v{__version__} · workspace <code>{html.escape(str(self.workspace))}</code></span>"
            "</div>"
            "<p>Prepare XBeach inputs step by step: topobathymetry, grid and layers, forcing, run package, results. "
            "Every export goes to a new folder in the workspace.</p></div>"
        )
        site = w.HBox([self.site_id, style.tip("A short name for the site or run, e.g. G42 or Liguria_2026. It names "
                       "the export folders of every step, titles the maps and will name the run package."), self.site_note],
                      layout=w.Layout(align_items="center", flex_flow="row wrap"))
        site.add_class("xb-site")
        self.widget = w.VBox([w.HTML(style.CSS), header, site, self.tabs], layout=w.Layout(width="100%"))
        self.widget.add_class("xb-app")

    def _style_panels(self):
        """Cards, section help and (?) panels; presentation only."""
        for panel, first in [(self.topobathy.widget, "Area of interest"), (self.grid.widget, "Input and offshore side"),
                             (self.layers.widget, None)]:
            if first:
                children = list(panel.children)
                children.insert(1, w.HTML(f"<h3>{first}</h3>"))
                panel.children = tuple(children)
            style.cardify(panel)
        t, g = self.topobathy, self.grid
        for root, control, key in [(t.widget, t.zero_offsets, "zero_offsets"), (t.widget, t.coast_constraint, "coast_constraint"),
                                   (t.widget, t.overlap, "overlap"), (t.widget, t.fill, "fill"),
                                   (g.widget, g.side, "side"), (g.widget, g.policy, "policy"),
                                   (g.widget, g.figure_format, "figure_format"),
                                   (self.layers.widget, self.layers.figure_format, "figure_format")]:
            style.attach_help(root, control, style.CONTROL_HELP[key])
        for button in [t.run, g.generate]:
            button.button_style = "primary"

    def _site_changed(self, change):
        """Propagate the site / run ID to every step that names an export."""
        value = change["new"].strip()
        if not value:
            self.site_note.value = "<span style='color:#5b6b73'>Used for export folders, map titles and the run package.</span>"
            return
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", value) is None:
            self.site_note.value = ("<span style='color:#a42635'>Use only letters, digits, hyphens and underscores, "
                                    "starting with a letter or digit.</span>")
            return
        self.site_note.value = "<span style='color:#245c48'>Applied to steps 1, 2 and 3.</span>"
        self.topobathy.name.value = value
        self.grid.name.value = value
        self.layers.name.value = value

    def _handoff_to_grid(self, _=None):
        exported = self.topobathy.last_export
        if exported is None:
            return
        self.grid.project_path.value = str(exported)
        self.handoff.value = (
            "<p style='color:#245c48'>Topobathymetry project from step 1 filled in below: "
            f"<code>{html.escape(str(exported))}</code>. Press <b>Load project from Topobathymetry</b>.</p>"
        )

    def _tab_changed(self, change):
        if change["new"] == 2:
            self.layers.refresh()
        if change["new"] == 0:
            _refresh_map(self.topobathy.map)
        elif change["new"] == 1:
            _refresh_map(self.grid.map)


def main(workspace=None):
    """Build and display the application (used by ``app.ipynb``)."""
    app = XBeachSetupApp(workspace)
    display(app.widget)
    return app

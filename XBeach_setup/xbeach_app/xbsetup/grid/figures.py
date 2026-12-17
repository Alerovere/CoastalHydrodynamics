"""Maps of the XBeach grid: in-app preview and a publication-ready overview figure.

Conventions shared by every map:
- elevations use a diverging scale centred on 0 m (blues at sea, sand to olive on land);
- the band usually resolved by XBeach is outlined: −5 m (dashed), 0 m (solid), +5 m (dotted);
- the coastline from step 1, when available, is drawn as a magenta dash-dot line;
- the offshore boundary is a thick crimson line with the grid origin as a dot.
"""
from pathlib import Path
import numpy as np

BAND = (-5., 5.)
SEA = ["#0b2f4f", "#1f5f8b", "#2f8fbd", "#8cc7d8", "#d9eef0"]
LAND = ["#efe3bd", "#d4cf9f", "#a9b582", "#6f8a5a", "#3f5a36"]
CONTOUR_STYLE = {BAND[0]: dict(colors="#12384f", linestyles="--", linewidths=.9),
                 0.: dict(colors="#111111", linestyles="-", linewidths=1.1),
                 BAND[1]: dict(colors="#3f4a1f", linestyles=":", linewidths=1.2)}
OFFSHORE = "#b3203a"
COAST = "#b0179f"
MESH = "#1d3340"
BOX_B, BOX_C = "#c26a00", "#6a3d9a"


def elevation_scale(z):
    """Colormap and a norm that gives the −5…+5 m band half of the colours, centred on 0 m.

    Breakpoints zmin, −5, 0, +5, zmax map to 0, 0.25, 0.5, 0.75, 1: the band usually resolved by
    XBeach stays readable even when the land rises tens of metres or the sea is deep.
    """
    import matplotlib.colors as mcolors
    finite = np.asarray(z)[np.isfinite(z)]
    zmin = float(min(finite.min(), BAND[0] - 1)) if finite.size else BAND[0] - 1
    zmax = float(max(finite.max(), BAND[1] + 1)) if finite.size else BAND[1] + 1
    levels = [zmin, BAND[0], 0., BAND[1], zmax]
    fractions = [0., .25, .5, .75, 1.]
    norm = mcolors.FuncNorm((lambda v: np.interp(v, levels, fractions),
                             lambda u: np.interp(u, fractions, levels)), vmin=zmin, vmax=zmax)
    cmap = mcolors.LinearSegmentedColormap.from_list("xbsetup_topobathy", SEA + LAND, N=256)
    return cmap, norm


def load_coastline(grid):
    """Coastline exported by step 1 (if the grid came from a step 1 project), in the grid CRS."""
    path = grid.get("coastline_path")
    if not path or not Path(path).is_file():
        return None
    import geopandas as gpd
    import shapely
    coast = gpd.read_file(path).to_crs(grid["crs"])
    footprint = shapely.convex_hull(shapely.multipoints(np.c_[grid["x"].ravel(), grid["y"].ravel()]))
    geometry = shapely.union_all(coast.geometry.to_numpy()).intersection(footprint)
    return None if geometry.is_empty else geometry


def _lines(geometry):
    if geometry is None:
        return []
    parts = getattr(geometry, "geoms", [geometry])
    return [np.asarray(p.coords)[:, :2] for p in parts if p.geom_type in ("LineString", "LinearRing")]


def draw_map(ax, grid, *, coastline=None, every=None, box=None, mesh=True, mesh_width=.3):
    """Elevation, ±5 m band contours, coastline, offshore boundary and mesh on ``ax``.

    ``box`` = (x0, x1, y0, y1) restricts drawing to nodes near that window (zoom panels).
    Returns the pcolormesh, for a colour bar.
    """
    from matplotlib.collections import LineCollection
    x, y, z = grid["x"], grid["y"], grid["z"]
    if box is not None:
        x0, x1, y0, y1 = box
        pad = .5 * max(x1 - x0, y1 - y0)
        inside = (x >= x0 - pad) & (x <= x1 + pad) & (y >= y0 - pad) & (y <= y1 + pad)
        rows, cols = np.flatnonzero(inside.any(axis=1)), np.flatnonzero(inside.any(axis=0))
        sl = (slice(max(rows.min() - 1, 0), rows.max() + 2), slice(max(cols.min() - 1, 0), cols.max() + 2))
        x, y, z = x[sl], y[sl], z[sl]
    cmap, norm = elevation_scale(grid["z"])
    image = ax.pcolormesh(x, y, np.ma.masked_invalid(z), shading="gouraud" if box is None else "nearest",
                          cmap=cmap, norm=norm, rasterized=True)
    if mesh:
        step_j = every or 1
        step_i = every or 1
        lines = [np.c_[x[j], y[j]] for j in range(0, len(x), step_j)]
        lines += [np.c_[x[:, i], y[:, i]] for i in range(0, x.shape[1], step_i)]
        ax.add_collection(LineCollection(lines, linewidths=mesh_width, colors=MESH, alpha=.55, zorder=2))
    zz = np.where(np.isfinite(z), z, np.nan)
    if np.isfinite(zz).sum() > 3:
        for level, style in CONTOUR_STYLE.items():
            if np.nanmin(zz) < level < np.nanmax(zz):
                ax.contour(x, y, zz, levels=[level], zorder=3, **style)
    for line in _lines(coastline):
        ax.plot(line[:, 0], line[:, 1], color=COAST, lw=1.3, ls="-.", zorder=4)
    gx, gy = grid["x"], grid["y"]
    ax.plot(gx[:, 0], gy[:, 0], color=OFFSHORE, lw=2.6, solid_capstyle="butt", zorder=5)
    missing = ~np.isfinite(z)
    if missing.any():
        ax.scatter(x[missing], y[missing], s=4, color=OFFSHORE, marker="x", zorder=6)
    ax.set_aspect("equal")
    return image


def legend_handles(coastline=None, *, fine_band=False):
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], label="0 m", **_line(0.)),
               Line2D([], [], label="−5 m", **_line(BAND[0])),
               Line2D([], [], label="+5 m", **_line(BAND[1]))]
    if coastline is not None:
        handles.append(Line2D([], [], color=COAST, lw=1.3, ls="-.", label="Coastline (step 1)"))
    if fine_band:
        handles.append(Line2D([], [], color="#555555", lw=.9, ls=(0, (1, 1.5)), label="Fine-step band limits"))
    handles.append(Line2D([], [], color=OFFSHORE, lw=2.6, label="Offshore boundary"))
    return handles


def _line(level):
    style = CONTOUR_STYLE[level]
    return dict(color=style["colors"], ls=style["linestyles"], lw=style["linewidths"])


def _fine_band_lines(ax, grid):
    """Outline the cross-shore bands kept at the finest step (coast spacing mode)."""
    intervals = grid["quality"].get("fine_band_intervals_m")
    if not intervals:
        return False
    s = np.asarray(grid["s"])
    for a, b in intervals:
        for bound in (a, b):
            if 0 < bound < s[-1]:
                i = int(np.argmin(abs(s - bound)))
                ax.plot(grid["x"][:, i], grid["y"][:, i], color="#ffffff", lw=1.6, zorder=3.5)
                ax.plot(grid["x"][:, i], grid["y"][:, i], color="#555555", lw=.8, ls=(0, (1, 1.5)), zorder=3.6)
    return True


def _metres(ax):
    ax.ticklabel_format(style="plain", useOffset=False)
    ax.tick_params(axis="x", rotation=30)
    for label in ax.get_xticklabels():
        label.set_horizontalalignment("right")


def _km(ax):
    from matplotlib.ticker import FuncFormatter
    fmt = FuncFormatter(lambda v, _: f"{v / 1000:g}")
    ax.xaxis.set_major_formatter(fmt); ax.yaxis.set_major_formatter(fmt)
    ax.set_xlabel("Easting (km)"); ax.set_ylabel("Northing (km)")


def colour_ticks(vmin, vmax, norm=None):
    """0 and ±5 m always, plus round values outside the band that do not crowd them on the bar."""
    position = (lambda v: float(norm(v))) if norm is not None else (lambda v: (v - vmin) / (vmax - vmin))
    def side(limit):
        span = abs(limit)
        step = next(v for v in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000) if span / v <= 3)
        return [np.sign(limit) * k * step for k in range(1, int(span // step) + 1)]
    ticks = {0., *[t for t in BAND if vmin <= t <= vmax]}
    for t in sorted(side(vmin) + side(vmax), key=abs, reverse=True):
        if abs(t) > BAND[1] and vmin <= t <= vmax and all(abs(position(t) - position(u)) > .07 for u in ticks):
            ticks.add(float(t))
    return sorted(ticks)


def zoom_windows(grid):
    """Two square windows in map units: one on the coast, one offshore, on the middle grid row."""
    x, y, z = grid["x"], grid["y"], grid["z"]
    j = x.shape[0] // 2
    dx = np.hypot(np.diff(x[j]), np.diff(y[j]))
    row = z[j]
    crossing = np.flatnonzero((row[:-1] < 0) & (row[1:] >= 0))
    i_coast = int(crossing[0]) if crossing.size else int(np.nanargmin(abs(row)))
    half_b = float(np.clip(40 * np.median(dx[max(0, i_coast - 20):i_coast + 20]), 20, .12 * grid["domain"]["L"]))
    i_off = int(np.clip(np.argmax(dx[: max(1, i_coast)]), 3, max(3, i_coast - 1))) if i_coast > 6 else 3
    i_off = min(i_off, max(3, int(.25 * i_coast)) if i_coast > 12 else i_off)
    half_c = float(np.clip(8 * dx[i_off], 20, .12 * grid["domain"]["L"]))
    centre_b, centre_c = (x[j, i_coast], y[j, i_coast]), (x[j, i_off], y[j, i_off])
    if np.hypot(centre_b[0] - centre_c[0], centre_b[1] - centre_c[1]) < 1.5 * (half_b + half_c):
        j2 = x.shape[0] // 4
        centre_c = (x[j2, i_off], y[j2, i_off])
    import shapely
    outline = shapely.Polygon(np.r_[np.c_[x[0], y[0]], np.c_[x[:, -1], y[:, -1]], np.c_[x[-1, ::-1], y[-1, ::-1]],
                                    np.c_[x[::-1, 0], y[::-1, 0]]]).buffer(0)
    def inside(centre, half):
        # Keep the zoom window on the grid: shrink it, and move offshore windows inland if needed.
        return min(half, .7 * outline.exterior.distance(shapely.Point(centre)) or half)
    if outline.exterior.distance(shapely.Point(centre_c)) < .5 * half_c:
        for i in range(i_off, max(i_off + 1, i_coast)):
            centre = (x[x.shape[0] // 2, i], y[x.shape[0] // 2, i])
            if outline.exterior.distance(shapely.Point(centre)) >= .7 * half_c:
                centre_c = centre; break
    half_b, half_c = inside(centre_b, half_b), inside(centre_c, half_c)
    win = lambda c, h: (c[0] - h, c[0] + h, c[1] - h, c[1] + h)
    return win(centre_b, half_b), win(centre_c, half_c)


def local_step(grid, box):
    """Median cross-shore spacing of the cells whose centre lies in ``box``."""
    x, y = grid["x"], grid["y"]
    cx, cy = .5 * (x[:, 1:] + x[:, :-1]), .5 * (y[:, 1:] + y[:, :-1])
    d = np.hypot(np.diff(x, axis=1), np.diff(y, axis=1))
    x0, x1, y0, y1 = box
    inside = (cx >= x0) & (cx <= x1) & (cy >= y0) & (cy <= y1)
    return float(np.median(d[inside])) if inside.any() else float("nan")


def _num(value):
    """Number with a true minus sign, as in print."""
    return f"{value:g}".replace("-", "−")


def describe_spacing(grid):
    cfg = grid["config"]
    if cfg.get("spacing_mode") == "coast":
        if np.isclose(cfg["max_sea_step_m"], cfg["max_land_step_m"]):
            largest = f"up to {_num(cfg['max_sea_step_m'])} m"
        else:
            largest = f"up to {_num(cfg['max_sea_step_m'])} m seaward and {_num(cfg['max_land_step_m'])} m landward"
        return (f"{_num(cfg['coast_step_m'])} m where the bed is {_num(cfg['band_low_m'])} to {_num(cfg['band_high_m'])} m "
                f"(coast and islands), growing ×{_num(cfg['growth_ratio'])} per cell {largest} · "
                f"{_num(cfg['along_step_m'])} m alongshore")
    if np.isclose(cfg["fine_step_m"], cfg["deep_step_m"]):
        return f"Uniform {cfg['fine_step_m']:g} m cross-shore · {cfg['along_step_m']:g} m alongshore"
    return (f"{cfg['fine_step_m']:g} m from bed ≥ {_num(cfg['fine_bed_level_m'])} m to the land side · "
            f"{cfg['deep_step_m']:g} m offshore · {cfg['along_step_m']:g} m alongshore")


def _source_resolution(grid):
    try:
        import rasterio
        with rasterio.open(grid["source"]) as src:
            return float(abs(src.res[0])) if src.crs and src.crs.is_projected else None
    except Exception:
        return None


def overview_figure(grid, name="XBeach grid", *, coastline=None, sizes=(9, 8, 7)):
    """Publication-ready overview: A whole footprint, B near-coast zoom, C offshore zoom.

    Drawn at a full page width (7.2 in); the smallest text is 7 pt in print.
    """
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    from matplotlib.ticker import FuncFormatter
    base, mid, small = sizes
    if coastline is None:
        coastline = load_coastline(grid)
    q, d = grid["quality"], grid["domain"]
    kind = "Curvilinear" if grid["grid_kind"] == "curvilinear" else "Rectilinear"
    with plt.rc_context({"font.size": base, "axes.titlesize": base, "axes.labelsize": mid,
                         "xtick.labelsize": small, "ytick.labelsize": small, "legend.fontsize": small,
                         "axes.titlelocation": "left", "axes.titleweight": "regular",
                         "axes.spines.top": False, "axes.spines.right": False,
                         "pdf.fonttype": 42, "svg.fonttype": "none"}):
        fig = plt.figure(figsize=(7.2, 6.0))
        gs = fig.add_gridspec(3, 2, width_ratios=[1.55, 1], height_ratios=[1, 1, .075],
                              left=.09, right=.97, top=.79, bottom=.20, wspace=.34, hspace=.72)
        ax_a = fig.add_subplot(gs[0:2, 0]); ax_b = fig.add_subplot(gs[0, 1]); ax_c = fig.add_subplot(gs[1, 1])
        cax = fig.add_subplot(gs[2, 0])
        every = max(1, int(np.ceil(max(grid["x"].shape) / 45)))
        image = draw_map(ax_a, grid, coastline=coastline, every=every, mesh_width=.25)
        band = _fine_band_lines(ax_a, grid)
        box_b, box_c = zoom_windows(grid)
        for box, colour, letter in [(box_b, BOX_B, "B"), (box_c, BOX_C, "C")]:
            ax_a.add_patch(Rectangle((box[0], box[2]), box[1] - box[0], box[3] - box[2], fill=False,
                                     edgecolor=colour, lw=1.4, zorder=7))
            ax_a.annotate(letter, (box[1], box[3]), xytext=(2, 2), textcoords="offset points",
                          color=colour, fontsize=mid, fontweight="bold", zorder=7)
        origin = np.asarray(d["origin"]); es = np.asarray(d["es"]); en = np.asarray(d["en"])
        ax_a.scatter(*origin, s=34, color=OFFSHORE, edgecolor="white", linewidth=1.2, zorder=9)
        # XBeach grid point (1,1) and the directions of the indices i (cross-shore) and j (alongshore).
        import matplotlib.patheffects as pe
        halo = [pe.withStroke(linewidth=3.2, foreground="white")]
        reach = .22 * min(d["L"], d["W"])
        inset = .03 * min(d["L"], d["W"])                      # keep the j arrow off the offshore boundary line
        for axis, other, label in [(es, en, "i"), (en, es, "j")]:
            start = origin + inset * other
            arrow = ax_a.annotate("", xy=start + reach * axis, xytext=start, zorder=9,
                                  arrowprops=dict(arrowstyle="-|>,head_length=.5,head_width=.3", color=OFFSHORE,
                                                  lw=1.6, shrinkA=0, shrinkB=0))
            arrow.arrow_patch.set_path_effects(halo)
            ax_a.text(*(start + 1.14 * reach * axis), label, color=OFFSHORE, fontsize=base, fontweight="bold",
                      style="italic", ha="center", va="center", zorder=9, path_effects=halo)
        outward = -(es + en) / np.hypot(*(es + en))
        ax_a.annotate("(1,1)", xy=origin, xytext=origin + .07 * min(d["L"], d["W"]) * outward, color=OFFSHORE,
                      fontsize=mid, fontweight="bold", ha="center", va="center", zorder=10,
                      bbox=dict(boxstyle="round,pad=.25", fc="white", ec=OFFSHORE, lw=1),
                      arrowprops=dict(arrowstyle="-", color=OFFSHORE, lw=.8))
        # Arrow inside the domain, parallel to the cross-shore axis, away from the offshore corner.
        centres = [np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2]) for b in (box_b, box_c)]
        candidates = [origin + .06 * d["L"] * es + f * d["W"] * en for f in (.85, .15, .5, .7, .3)]
        tail = max(candidates, key=lambda t: min(np.hypot(*(t + .1 * d["L"] * es - c)) for c in centres))
        ax_a.annotate("sea → land", xy=tail + .2 * d["L"] * es, xytext=tail, color=OFFSHORE,
                      fontsize=small, ha="center", va="center", zorder=8,
                      bbox=dict(boxstyle="round,pad=.2", fc="white", ec="none", alpha=.9),
                      arrowprops=dict(arrowstyle="-|>", color=OFFSHORE, lw=1.4, shrinkA=0))
        ax_a.margins(.03); _km(ax_a)
        ax_a.set_title("Grid covers the whole topobathymetry footprint", pad=6)
        handles = legend_handles(coastline, fine_band=band)
        # The legend sits beside the colour bar, under panel C, never on the map.
        fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(ax_c.get_position().x0 - .06, cax.get_position().y1 + .01),
                   ncol=2, frameon=False, handlelength=2.2, columnspacing=1.2, fontsize=small)
        for ax, box, colour, label in [(ax_b, box_b, BOX_B, "Near the coast"), (ax_c, box_c, BOX_C, "Offshore")]:
            draw_map(ax, grid, coastline=coastline, box=box, mesh_width=.35)
            ax.set_xlim(box[0], box[1]); ax.set_ylim(box[2], box[3])
            for spine in ax.spines.values():
                spine.set_visible(True); spine.set_edgecolor(colour); spine.set_linewidth(1.4)
            step = local_step(grid, box)
            ax.set_title(label, pad=8)
            ax.text(.03, .04, f"median step {step:.2f} m", transform=ax.transAxes, fontsize=small,
                    va="bottom", ha="left", bbox=dict(boxstyle="round,pad=.25", fc="white", ec="none", alpha=.9), zorder=9)
            from matplotlib.ticker import MaxNLocator
            ax.xaxis.set_major_locator(MaxNLocator(3, prune="lower")); ax.yaxis.set_major_locator(MaxNLocator(4))
            ax.ticklabel_format(style="plain", useOffset=False)
            ax.set_xlabel("Easting (m)", labelpad=1); ax.set_ylabel("Northing (m)")
        for ax, letter in [(ax_a, "A"), (ax_b, "B"), (ax_c, "C")]:
            ax.text(-.02 if ax is ax_a else -.36, 1.035 if ax is ax_a else 1.06, letter, transform=ax.transAxes, fontsize=base + 1, fontweight="bold",
                    ha="right", va="bottom")
        bar = fig.colorbar(image, cax=cax, orientation="horizontal")
        bar.set_label("Bed elevation (m, positive up); −5 to +5 m fills half the scale", fontsize=mid)
        bar.set_ticks(colour_ticks(image.norm.vmin, image.norm.vmax, image.norm))
        bar.ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: _num(round(v, 6))))
        fig.text(.09, .965, f"{name} · {kind} XBeach grid", fontsize=base + 3, fontweight="bold", va="top")
        import textwrap
        fig.text(.09, .92, "\n".join(textwrap.wrap(describe_spacing(grid), 96)), fontsize=mid, va="top", color="#3d4b52",
                 linespacing=1.3)
        x11, y11 = grid["x"][0, 0], grid["y"][0, 0]
        fig.text(.09, .855, f"{q['nx']:,} × {q['ny']:,} cells · {q['nodes']:,} nodes · alfa = {d['alfa_deg']:.2f}° · "
                 f"(1,1) at {x11:,.1f} E, {y11:,.1f} N · {grid['crs']}",
                 fontsize=mid, va="top")
        filled = q.get("source_topobathy", {}).get("filled_nodes", 0)
        footer = [f"Cell angles {q['angle_min_deg']:.2f}–{q['angle_max_deg']:.2f}° · most elongated cell 1:{q.get('max_cell_aspect_ratio', float('nan')):.1f} · largest step jump ×"
                  f"{q['max_adjacent_spacing_ratio']:.3f} · NoData nodes {q['remaining_missing_nodes']} · filled nodes {filled:,}"]
        resolution = _source_resolution(grid)
        note = f"Panel A shows every {every}th grid line; B and C show every cell."
        finest = min(q["cross_shore_spacing_m"][0], q["alongshore_spacing_m"][0])
        if resolution and finest < resolution:
            note += f" Source raster {resolution:g} m: steps finer than that add no surveyed detail."
        footer.append(note)
        for k, text in enumerate(footer):
            fig.text(.09, .065 - .032 * k, text, fontsize=small, va="top", color="#3d4b52" if k else "#111111", wrap=True)
    return fig


ROLE_TITLES = {"manning": "Bed friction, Manning n", "chezy": "Bed friction, Chézy C", "cf": "Bed friction, cf",
               "nikuradse": "Bed roughness, Nikuradse ks", "non_erodible": "Erodibility",
               "D50": "Median grain size D50", "D90": "Grain size D90"}
ROLE_UNITS = {"manning": "Manning n (s m$^{-1/3}$)", "chezy": "Chézy C (m$^{1/2}$ s$^{-1}$)", "cf": "cf (–)",
              "nikuradse": "ks (m)", "D50": "D50 (mm)", "D90": "D90 (mm)"}
ERODIBLE, NON_ERODIBLE, OUTSIDE = "#e3cf94", "#4d4d4d", "#d9d9d9"


def class_colours(n):
    """Distinct colours for n cover classes: tab10 without its grey (kept for "outside"), then tab20's light shades."""
    import matplotlib.pyplot as plt
    dark = [c for k, c in enumerate(plt.get_cmap("tab10").colors) if k != 7]
    light = [c for k, c in enumerate(plt.get_cmap("tab20").colors) if k % 2 and k != 15]
    palette = dark + light
    return [palette[k % len(palette)] for k in range(n)]


def _context(ax, grid, coastline):
    zz = grid["z"]
    for level, style in CONTOUR_STYLE.items():
        if np.nanmin(zz) < level < np.nanmax(zz):
            ax.contour(grid["x"], grid["y"], zz, levels=[level], **{**style, "colors": "#ffffff" if level == 0 else style["colors"]})
    for line in _lines(coastline):
        ax.plot(line[:, 0], line[:, 1], color=COAST, lw=1.1, ls="-.")
    ax.set_aspect("equal"); _km(ax)


def layers_figure(grid, layers, *, coastline=None, classes=None, sizes=(9, 8, 7)):
    """Maps of the cover classes and of every interpolated property, at a full page width (7.2 in).

    ``classes``: optional list of class maps, each ``{"title", "codes", "labels"}`` with ``codes`` an integer
    array on the grid nodes (0 = outside every polygon, k = labels[k-1]). Maps go three per row, class maps
    first; each class map's legend follows the maps in a full-width row. Erodibility is drawn in two colours,
    the other properties on a colour bar.
    """
    import textwrap
    import matplotlib.pyplot as plt
    import matplotlib.colors as mcolors
    from matplotlib.patches import Patch
    classes, layers = list(classes or []), list(layers)
    if not classes and not layers:
        return None
    base, mid, small = sizes
    ncol = 3
    panels = [("cover", c) for c in classes] + [("layer", l) for l in layers]
    map_rows = -(-len(panels) // ncol)
    legend_heights = [.22 * (-(-len(c["labels"]) // 2) + 1) + .25 for c in classes]
    heights = [3.0] * map_rows + legend_heights
    with plt.rc_context({"font.size": base, "axes.titlesize": base, "axes.labelsize": mid, "xtick.labelsize": small,
                         "ytick.labelsize": small, "legend.fontsize": small, "axes.titlelocation": "left"}):
        fig = plt.figure(figsize=(7.2, sum(heights)))
        rows = fig.add_gridspec(len(heights), ncol, height_ratios=heights, hspace=.62, wspace=.18)
        letters = "abcdefghijklmnopqrstuvwxyz"
        cover_letters = []
        for k, (kind, item) in enumerate(panels):
            ax = fig.add_subplot(rows[k // ncol, k % ncol])
            if kind == "cover":
                colours = [OUTSIDE] + class_colours(len(item["labels"]))
                item["_colours"] = colours
                ax.pcolormesh(grid["x"], grid["y"], item["codes"], shading="nearest", rasterized=True,
                              cmap=mcolors.ListedColormap(colours),
                              norm=mcolors.BoundaryNorm(np.arange(len(colours) + 1) - .5, len(colours)))
                title = item["title"]; cover_letters.append(letters[k])
            elif item["role"] == "non_erodible":
                state = (item["values"] > 0).astype(int)
                ax.pcolormesh(grid["x"], grid["y"], state, shading="nearest", rasterized=True,
                              cmap=mcolors.ListedColormap([NON_ERODIBLE, ERODIBLE]), vmin=-.5, vmax=1.5)
                handles = [Patch(facecolor=ERODIBLE, edgecolor="#555555", lw=.4, label="Erodible"),
                           Patch(facecolor=NON_ERODIBLE, edgecolor="#555555", lw=.4, label="Non-erodible")]
                ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(.5, -.22), ncol=2, frameon=False,
                          handlelength=1.2, columnspacing=.8)
                title = ROLE_TITLES["non_erodible"]
            else:
                role, values = item["role"], item["values"]
                shown = values * 1000. if role in ("D50", "D90") else values
                image = ax.pcolormesh(grid["x"], grid["y"], shown, shading="nearest", cmap="viridis", rasterized=True)
                # the bar sits in an inset under the map, so every map keeps the same size
                bar = fig.colorbar(image, cax=ax.inset_axes([.05, -.36, .9, .045]), orientation="horizontal")
                bar.set_label(ROLE_UNITS.get(role, item["units"]), fontsize=mid)
                bar.ax.tick_params(labelsize=small)
                title = ROLE_TITLES.get(role, item["name"])
            _context(ax, grid, coastline)
            ax.set_title(title)
            if k % ncol:
                # every map has the same extent: the northing is labelled once per row
                ax.set_ylabel(""); ax.tick_params(labelleft=False)
            ax.text(-.36 if k % ncol == 0 else -.1, 1.04, letters[k], transform=ax.transAxes, fontsize=base + 1,
                    fontweight="bold", va="bottom", ha="right" if k % ncol else "left")
        for r, (cover, letter) in enumerate(zip(classes, cover_letters)):
            legend_ax = fig.add_subplot(rows[map_rows + r, :]); legend_ax.axis("off")
            present = set(np.unique(cover["codes"]).tolist())
            colours = cover.pop("_colours")
            handles = [Patch(facecolor=colours[k], edgecolor="#555555", lw=.4,
                             label="\n".join(textwrap.wrap(label + ("" if k in present else " (not on the grid)"), 52)))
                       for k, label in enumerate(cover["labels"], start=1)]
            if 0 in present:
                handles.append(Patch(facecolor=OUTSIDE, edgecolor="#555555", lw=.4, label="Not covered by the map (base value)"))
            legend_ax.legend(handles=handles, loc="upper left", frameon=False, ncol=2, handlelength=1.4,
                             columnspacing=1.5, borderaxespad=0, title=f"{letter} · {cover['title']}",
                             title_fontsize=mid, alignment="left")
    return fig

"""Grid generation separated from UI and from the downstream run assembler."""
import numpy as np
from .sampling import require, sample_raster
from .geometry import domain_from_side
from .curvilinear import make_grid as make_curvilinear, grid_quality
from .spacing import cross_axis, coast_axis, band_intervals


def cell_sides(x, y):
    """Mean cross-shore and alongshore side length of every cell."""
    cross = np.hypot(np.diff(x, axis=1), np.diff(y, axis=1)); cross = .5 * (cross[1:] + cross[:-1])
    along = np.hypot(np.diff(x, axis=0), np.diff(y, axis=0)); along = .5 * (along[:, 1:] + along[:, :-1])
    return cross, along


def cell_aspect_ratio(x, y):
    """Largest ratio between the two side lengths of any cell (1 = square)."""
    cross, along = cell_sides(x, y)
    return float(np.max(np.maximum(cross / along, along / cross)))


def generate_grid(info, side_id, *, max_aspect_ratio=None, **options):
    """Structured grid over the data footprint (see ``_generate`` for the options).

    ``max_aspect_ratio`` (e.g. 3): limit cell elongation. The alongshore step starts as the geometric mean
    of the smallest and largest cross-shore steps, and the largest step is capped at smallest × ratio².
    The real cell sizes are then measured: where the curvilinear warp makes cells smaller or uneven, the
    alongshore step (and if needed the largest step) is reduced and the grid generated again, so that no
    cell is longer than ``ratio`` times its width in either direction. ``along_step_m`` is then ignored.
    """
    if not max_aspect_ratio:
        return _generate(info, side_id, **options)
    R = float(max_aspect_ratio)
    require(R >= 1., "Maximum cell aspect ratio must be at least 1.")
    coast = options.get("spacing_mode", "threshold") == "coast"
    smallest = float(options.get("coast_step_m", 2.) if coast else options.get("fine_step_m", 30.))
    max_sea = float(options.get("max_sea_step_m", 30.))
    max_land = float(options.get("max_land_step_m") or max_sea)
    requested = max(max_sea, max_land) if coast else float(options.get("deep_step_m", 30.))
    largest = min(requested, smallest * R * R)
    along = float(np.sqrt(smallest * largest))
    for attempt in range(4):
        trial = dict(options, along_step_m=along)
        if coast:
            trial.update(max_sea_step_m=min(max_sea, largest), max_land_step_m=min(max_land, largest))
        else:
            trial.update(deep_step_m=largest)
        grid = _generate(info, side_id, **trial)
        cross, alongshore = cell_sides(grid["x"], grid["y"])
        worst = float(np.max(np.maximum(cross / alongshore, alongshore / cross)))
        if worst <= R * 1.005:
            break
        # Shorten the alongshore step until the finest cells fit, then cap the largest cells to it.
        f = min(1., R * cross.min() / alongshore.max()) * .995
        along *= f
        largest *= min(1., R * alongshore.min() * f / cross.max()) * .995
    grid["quality"]["aspect_limit"] = dict(max_aspect_ratio=R, requested_max_step_m=requested, used_max_step_m=largest,
                                           alongshore_step_m=along, attempts=attempt + 1)
    grid["quality"]["max_cell_aspect_ratio"] = worst
    return grid


def _generate(info, side_id, *, grid_kind="rectilinear", fine_step_m=30., deep_step_m=30.,
                  along_step_m=30., fine_level_m=-5., nodata_policy="block", max_fill_distance_m=0.,
                  max_nodes=400000, alfa_override=None, spacing_mode="threshold", coast_step_m=2.,
                  growth_ratio=1.05, max_sea_step_m=30., max_land_step_m=None, band_low_m=-5., band_high_m=5.,
                  ):
    """Structured grid over the data footprint.

    ``spacing_mode="threshold"``: fine from ``fine_level_m`` to the landward side, growing offshore.
    ``spacing_mode="coast"``: ``coast_step_m`` wherever any profile lies between ``band_low_m`` and
    ``band_high_m`` (mainland shore and islands alike), growing by ``growth_ratio`` per cell away
    from those bands, up to ``max_sea_step_m`` seaward and ``max_land_step_m`` landward.
    ``max_land_step_m`` defaults to ``max_sea_step_m``: one maximum cell for the whole grid.
    """
    max_land_step_m = max_sea_step_m if max_land_step_m is None else max_land_step_m
    domain = domain_from_side(info,side_id,alfa_override)
    origin,es,en,L,W = [domain[k] for k in ["origin","es","en","L","W"]]
    fine,deep,along = map(float,[fine_step_m,deep_step_m,along_step_m])
    require(0 < fine <= deep and along > 0, "Required: 0 < fine step <= offshore step; positive alongshore step.")
    require(grid_kind in ["rectilinear","curvilinear"], "Unrecognised grid type.")
    require(spacing_mode in ["threshold","coast"], "Unrecognised spacing mode.")
    if spacing_mode == "coast":
        require(coast_step_m > 0 and max_sea_step_m >= coast_step_m and max_land_step_m >= coast_step_m,
                "Required: 0 < coast step <= maximum seaward and landward steps.")
        require(band_low_m <= band_high_m, "Fine band: the lower elevation must not exceed the upper one.")
    cfg = dict(crs=info["crs"], sea_origin_xy_m=origin.tolist(), offshore_angle_deg=(270-domain["alfa_deg"]) % 360,
               cross_shore_length_m=L, alongshore_length_m=W, z_sign=info["z_sign"], z_offset_m=info["z_offset"],
               fine_step_m=fine, deep_step_m=deep, along_step_m=along, fine_bed_level_m=fine_level_m,
               max_nodes=max_nodes, nodata_policy=nodata_policy, max_fill_distance_m=max_fill_distance_m,
               shore_profiles=121, shore_sampling_m=max(1.,L/1200), max_angle_deviation_deg=3.,
               spacing_mode=spacing_mode, coast_step_m=float(coast_step_m), growth_ratio=float(growth_ratio),
               max_sea_step_m=float(max_sea_step_m), max_land_step_m=float(max_land_step_m),
               band_low_m=float(band_low_m), band_high_m=float(band_high_m))
    if grid_kind == "curvilinear":
        grid = make_curvilinear(info["path"],cfg)
    else:
        def world(S,N):
            return origin[0]+S*es[0]+N*en[0],origin[1]+S*es[1]+N*en[1]
        def sample(x,y):
            return sample_raster(info["path"],x,y,info["crs"],scale=1 if info["z_sign"]=="positive_up" else -1,
                                 offset=info["z_offset"],nodata_policy=nodata_policy,
                                 max_fill_distance_m=max_fill_distance_m,allow_nodata=True)
        intervals = None
        if spacing_mode == "coast":
            ps,pn = np.meshgrid(np.linspace(0,L,min(4001,int(np.ceil(L/min(5.,coast_step_m)))+1)),np.linspace(0,W,121))
            px,py = world(ps,pn);z,_ = sample(px,py)
            intervals = band_intervals(ps[0],z,band_low_m,band_high_m,pad=3*coast_step_m)
            s = coast_axis(L,intervals,coast_step_m,growth_ratio,max_sea_step_m,max_land_step_m,max_nodes=max_nodes)
        elif np.isclose(fine,deep):
            s = cross_axis(L,fine,deep,max_nodes=max_nodes)
        else:
            ps,pn = np.meshgrid(np.linspace(0,L,min(1501,int(np.ceil(L/5))+1)),np.linspace(0,W,121))
            px,py = world(ps,pn);z,_ = sample(px,py)
            selected = ps[z >= fine_level_m]
            require(selected.size > 0, "No elevation in the fine band. Change the threshold or use a uniform step.")
            start = max(0.,float(selected.min())-3*deep)
            s=cross_axis(L,fine,deep,start,max_nodes)
        require(int(np.ceil(W/along))+1<=max_nodes,"Too many nodes along the side: increase the step.")
        n=np.linspace(0,W,int(np.ceil(W/along))+1)
        require(len(s)*len(n) <= max_nodes,f"Grid of {len(s)*len(n):,} nodes exceeds the limit of {max_nodes:,}.")
        S,N=np.meshgrid(s,n);x,y=world(S,N);z,meta=sample(x,y)
        x,y,z=np.round(x,4),np.round(y,4),np.round(z,5)
        quality,_,_=grid_quality(x,y)
        quality["source_topobathy"]=meta
        if intervals is not None:
            quality["fine_band_intervals_m"]=[[float(a),float(b)] for a,b in intervals]
        grid=dict(x=x,y=y,z=z,s=s,n=n,quality=quality,crs=info["crs"],config=cfg)
    grid["quality"]["max_cell_aspect_ratio"]=cell_aspect_ratio(grid["x"],grid["y"])
    grid["domain"]=domain
    grid["grid_kind"]=grid_kind
    grid["source"]=info["path"]
    grid["aoi_path"]=info.get("aoi_path")
    grid["aoi_geometry"]=info.get("aoi_geometry")
    grid["coastline_path"]=info.get("coastline_path")
    if grid["aoi_geometry"] is not None:
        import shapely
        inside=shapely.intersects(grid["aoi_geometry"].buffer(.001),shapely.points(grid["x"],grid["y"]))
        grid["quality"]["nodes_outside_aoi_envelope_rectangle"]=int((~inside).sum())
    grid["quality"]["remaining_missing_nodes"]=int((~np.isfinite(grid["z"])).sum())
    grid["quality"]["footprint_fully_enclosed"]=True
    grid["quality"]["alfa_generated_deg"]=domain["alfa_deg"]
    return grid


def preview_figure(grid,layers=(),name="XBeach grid"):
    """Overview map of the grid (see figures.overview_figure); layers are drawn by figures.layers_figure."""
    from .figures import overview_figure
    return overview_figure(grid,name)

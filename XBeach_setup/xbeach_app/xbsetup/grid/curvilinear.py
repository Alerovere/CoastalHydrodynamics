"""Smooth single-front curvilinear mapping; fixed rectangular footprint envelope."""
import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.integrate import cumulative_trapezoid
from scipy.optimize import least_squares, minimize_scalar
from .sampling import require, metric_crs, sample_raster
from .spacing import cross_axis, coast_axis, band_intervals

def offshore_axes(angle_deg, convention="nautical_from_north"):
    """Offshore is a TO bearing; waves separately use a FROM bearing."""
    require(np.isfinite(angle_deg), "Offshore angle is not finite.")
    if convention == "nautical_from_north":
        bearing = float(angle_deg) % 360
    elif convention == "math_from_east":
        bearing = (90 - float(angle_deg)) % 360
    else:
        raise ValueError("Angle convention: nautical_from_north or math_from_east.")
    a = np.radians(bearing)
    offshore = np.array([np.sin(a), np.cos(a)])
    landward = -offshore
    alongshore = np.array([-landward[1], landward[0]])
    return {"offshore": offshore, "landward": landward, "alongshore": alongshore,
            "offshore_bearing_deg": bearing, "landward_bearing_deg": (bearing + 180) % 360}

def grid_quality(x, y):
    p = np.stack([x, y], axis=-1)
    a, b, c, d = p[:-1, :-1], p[:-1, 1:], p[1:, 1:], p[1:, :-1]
    cross = lambda u, v: u[..., 0]*v[..., 1] - u[..., 1]*v[..., 0]
    edges = [b-a, c-b, d-c, a-d]
    turns = np.stack([cross(edges[i], edges[(i+1) % 4]) for i in range(4)])
    areas = .5*(cross(b-a, c-a) + cross(c-a, d-a))
    angles=[]
    for i in range(4):
        u,v=-edges[i],edges[(i+1)%4]
        cosine=np.sum(u*v,axis=-1)/(np.linalg.norm(u,axis=-1)*np.linalg.norm(v,axis=-1))
        angles.append(np.degrees(np.arccos(np.clip(cosine,-1,1))))
    angles=np.asarray(angles)
    dx, dy = np.linalg.norm(np.diff(p, axis=1), axis=-1), np.linalg.norm(np.diff(p, axis=0), axis=-1)
    ratio_x = np.maximum(dx[:, 1:]/dx[:, :-1], dx[:, :-1]/dx[:, 1:])
    ratio_y = np.maximum(dy[1:]/dy[:-1], dy[:-1]/dy[1:])
    require(np.isfinite(p).all(), "Non-finite nodes.")
    require(np.all(turns > 0) and np.all(areas > 0), "Inverted, concave or degenerate cells.")
    return {"shape": list(x.shape), "nx": x.shape[1]-1, "ny": x.shape[0]-1,
            "nodes": int(x.size), "min_cell_area_m2": float(areas.min()),
            "angle_min_deg": float(angles.min()), "angle_max_deg": float(angles.max()),
            "max_angle_deviation_deg": float(np.max(abs(angles-90))),
            "cross_shore_spacing_m": [float(dx.min()), float(dx.max())],
            "alongshore_spacing_m": [float(dy.min()), float(dy.max())],
            "max_adjacent_spacing_ratio": float(max(ratio_x.max(initial=1.), ratio_y.max(initial=1.)))}, dx, dy

def make_grid(topo_path, cfg):
    """Smooth a single shoreline trend, while preserving all four domain sides."""
    crs = metric_crs(cfg["crs"])
    axes = offshore_axes(cfg["offshore_angle_deg"], cfg.get("angle_convention", "nautical_from_north"))
    origin = np.asarray(cfg["sea_origin_xy_m"], float)
    L, W = float(cfg["cross_shore_length_m"]), float(cfg["alongshore_length_m"])
    fine, deep, along = [float(cfg[n]) for n in ["fine_step_m", "deep_step_m", "along_step_m"]]
    require(origin.shape == (2,) and np.isfinite(origin).all(), "Origin: two finite coordinates, in metres.")
    require(min(L, W, fine, deep, along) > 0 and fine <= deep, "Invalid lengths/steps: 0 < fine <= offshore.")
    require(cfg.get("z_sign", "positive_up") in ["positive_up", "positive_down"], "Unrecognised elevation sign.")
    zscale = 1 if cfg.get("z_sign", "positive_up") == "positive_up" else -1
    zoffset = float(cfg.get("z_offset_m", 0))
    es, en = axes["landward"], axes["alongshore"]
    def world(S, N):
        return origin[0]+S*es[0]+N*en[0], origin[1]+S*es[1]+N*en[1]
    def terrain(x, y):
        return sample_raster(topo_path, x, y, crs, scale=zscale, offset=zoffset,
            nodata_policy=cfg.get("nodata_policy", "block"),
            max_fill_distance_m=cfg.get("max_fill_distance_m", 0), allow_nodata=True)

    fit_n = np.linspace(0, W, int(cfg.get("shore_profiles", 121)))
    sampling = float(cfg.get("shore_sampling_m", 5))
    require(sampling > 0 and len(fit_n) >= 5, "Invalid shoreline sampling.")
    fit_s = np.linspace(0, L, min(2001, int(np.ceil(L/sampling))+1))
    S, N = np.meshgrid(fit_s, fit_n)
    tx, ty = world(S, N)
    tz, _ = terrain(tx, ty)
    level = float(cfg.get("coast_level_m", 0))
    coast_s, sample_n, multiple = [], [], 0
    for j, profile in enumerate(tz):
        hits = np.flatnonzero((profile[:-1] < level) & (profile[1:] >= level))
        if len(hits) == 0:
            continue
        sample_n.append(float(fit_n[j]))
        multiple += int(len(hits) > 1)
        i = hits[0]
        coast_s.append(float(np.interp(level, profile[i:i+2], fit_s[i:i+2])))
    require(len(coast_s) >= max(5, .70*len(fit_n)),
            "The curvilinear grid needs a recognisable sea-land front on at least 70% of the profiles. "
            "Check the offshore side, choose rectilinear or prepare a more complete topobathymetry.")
    fit_n = np.asarray(sample_n)
    coast_s = np.asarray(coast_s)
    require(coast_s.min() > .02*L and coast_s.max() < .98*L,
            "Shoreline too close to the sea/land sides: extend the domain.")
    coastline = PchipInterpolator(fit_n, coast_s)
    sg = np.linspace(0, L, min(6001, int(np.ceil(L))+1))
    center = float(np.median(coast_s))
    basis = (np.exp(-((sg-center)/(.327*L))**2)
             * (1-np.exp(-sg/(.122*L))) * (1-np.exp(-(L-sg)/(.143*L))))
    basis /= np.interp(center, sg, basis)
    shape = CubicSpline(sg, basis)
    k = np.pi/W
    integ = CubicSpline(sg, k*cumulative_trapezoid(basis, sg, initial=0))
    max_a = min(.08*L, .10*W, .6/(k*abs(integ(L))))
    QS, QN = np.meshgrid(np.linspace(0, L, 301), np.linspace(0, W, 101))
    def angle_error(a, b):
        us = 1+a*shape(QS, 1)*np.cos(k*QN)
        vs = a*integ(QS, 1)*np.sin(k*QN)
        un = -k*a*shape(QS)*np.sin(k*QN)
        vn = 1+k*(a*integ(QS)+b)*np.cos(k*QN)
        cosine = (us*un+vs*vn)/np.hypot(us, vs)/np.hypot(un, vn)
        return float(np.max(abs(np.degrees(np.arcsin(np.clip(cosine, -1, 1))))))
    def best_beta(a):
        if abs(a) < 1e-7:
            return 0.
        lo, hi = sorted([0., -a*float(integ(L))])
        return float(minimize_scalar(lambda b: angle_error(a, b), bounds=(lo, hi), method="bounded").x)
    a, b, cc = 0., 0., center
    for _ in range(7):
        def residual(params):
            c, amplitude = params
            physical_s = c+amplitude*shape(c)*np.cos(k*fit_n)
            physical_n = fit_n+(amplitude*integ(c)+b)*np.sin(k*fit_n)
            return physical_s-coastline(physical_n)
        fit = least_squares(residual, [cc, a], bounds=([.02*L, -max_a], [.98*L, max_a]))
        cc, a = map(float, fit.x)
        b = best_beta(a)
    damping = 0
    while angle_error(a, b) > cfg.get("max_angle_deviation_deg", 3) and damping < 12:
        a *= .8; b = best_beta(a); damping += 1
    def warp(S, N):
        return world(S+a*shape(S)*np.cos(k*N), N+(a*integ(S)+b)*np.sin(k*N))

    fine_start = None
    intervals = None
    if cfg.get("spacing_mode", "threshold") == "coast":
        px, py = warp(S, N)
        pz, _ = terrain(px, py)
        intervals = band_intervals(fit_s, pz, float(cfg["band_low_m"]), float(cfg["band_high_m"]), pad=3*float(cfg["coast_step_m"]))
        # Logical steps are scaled by the largest stretch of the warp, so physical steps never exceed the request.
        scale = np.hypot(1+a*shape(QS, 1)*np.cos(k*QN), a*integ(QS, 1)*np.sin(k*QN))
        max_scale = float(scale.max())
        s = coast_axis(L, intervals, float(cfg["coast_step_m"])/max_scale, float(cfg["growth_ratio"]),
                       float(cfg["max_sea_step_m"])/max_scale, float(cfg["max_land_step_m"])/max_scale,
                       max_nodes=cfg.get("max_nodes", 400000))
    elif np.isclose(fine, deep):
        s = cross_axis(L,fine,deep,max_nodes=cfg.get("max_nodes",400000))
    else:
        px, py = warp(S, N)
        pz, _ = terrain(px, py)
        shallows = S[pz >= float(cfg.get("fine_bed_level_m", -5))]
        require(shallows.size > 0, "The refinement threshold does not intersect the bed.")
        fine_start = max(0., float(shallows.min())-max(3*deep, 2*sampling))
        scale = np.hypot(1+a*shape(QS, 1)*np.cos(k*QN), a*integ(QS, 1)*np.sin(k*QN))
        max_scale = float(scale[QS >= fine_start].max())
        s=cross_axis(L,fine/max_scale,deep,fine_start,cfg.get("max_nodes",400000))
    require(int(np.ceil(W/along))+1<=int(cfg.get("max_nodes",400000)),"Too many nodes along the side.")
    n = np.linspace(0, W, int(np.ceil(W/along))+1)
    require(len(s)*len(n) <= int(cfg.get("max_nodes", 400000)),
            f"Grid of {len(s)*len(n):,} nodes exceeds max_nodes. Increase the step, or raise the limit deliberately.")
    ss, nn = np.meshgrid(s, n)
    x, y = warp(ss, nn)
    z, topo_meta = terrain(x, y)
    # Validate exactly the precision that is written to XBeach files.
    x, y, z = np.round(x, 4), np.round(y, 4), np.round(z, 5)
    quality, dx, dy = grid_quality(x, y)
    require(quality["max_angle_deviation_deg"] <= cfg.get("max_angle_deviation_deg", 3),
            "Grid angles out of tolerance. Reduce the curvature or change the domain.")
    require(quality["max_adjacent_spacing_ratio"] <= cfg.get("max_spacing_ratio", 1.16),
            "Step transition too abrupt: check the geometry.")
    if intervals is not None:
        low, high = float(cfg["band_low_m"]), float(cfg["band_high_m"])
        za, zb = z[:, :-1], z[:, 1:]
        band_edges = (np.minimum(za, zb) <= high) & (np.maximum(za, zb) >= low)
        require(not band_edges.any() or dx[band_edges].max() <= float(cfg["coast_step_m"])*1.01,
                "Part of the fine band is not covered by the coast step: use a more conservative domain/resolution profile.")
        quality["fine_band_intervals_m"] = [[float(u), float(v)] for u, v in intervals]
    if fine_start is not None:
        shallow_edges = (z[:, :-1] >= cfg.get("fine_bed_level_m", -5)) | (z[:, 1:] >= cfg.get("fine_bed_level_m", -5))
        require(not shallow_edges.any() or dx[shallow_edges].max() <= fine*1.01,
                "A shallow area is not covered by the fine step: use a more conservative domain/resolution profile.")
    sm = cc+a*shape(cc)*np.cos(k*fit_n)
    nm = fit_n+(a*integ(cc)+b)*np.sin(k*fit_n)
    quality.update({"crs": crs.to_string(), "offshore_angle_deg": axes["offshore_bearing_deg"],
                    "landward_angle_deg": axes["landward_bearing_deg"], "fine_start_logical_m": fine_start,
                    "shoreline_trend_rmse_m": float(np.sqrt(np.mean((sm-coastline(nm))**2))),
                    "profiles_with_multiple_crossings": multiple, "shore_profiles": len(fit_n),
                    "curvature_amplitude_m": a, "curvature_damping_steps": damping,
                    "source_topobathy": topo_meta})
    return {"x": x, "y": y, "z": z, "s": s, "n": n, "axes": axes,
            "quality": quality, "config": dict(cfg), "crs": crs.to_string()}

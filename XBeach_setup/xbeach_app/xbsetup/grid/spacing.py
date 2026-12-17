"""Cross-shore node placement.

``cross_axis``: fine band from a threshold to the landward side, growing offshore.
``coast_axis``: finest steps inside one or more bands (mainland shore, islands), growing
away from them on both sides up to separate seaward and landward maxima.
"""
import numpy as np
from .sampling import require


def cross_axis(length,fine,deep,fine_start=0.,max_nodes=400000):
    # h increases linearly offshore: integral(1/h) and its inverse are analytic.
    start=float(np.clip(fine_start,0,length));growth=.09
    transition=min(start,(deep-fine)/growth)
    qfine=(length-start)/fine
    qtransition=np.log1p(growth*transition/fine)/growth
    total=qfine+qtransition+(start-transition)/deep
    cells=max(1,int(np.ceil(total)))
    require(cells+1<=max_nodes,"Too many nodes along the axis: increase the step.")
    q=np.linspace(0,total,cells+1)
    t=np.minimum(q,qfine)*fine
    qt=np.clip(q-qfine,0,qtransition)
    t+=fine*np.expm1(growth*qt)/growth
    t+=np.maximum(0,q-qfine-qtransition)*deep
    s=(length-t)[::-1];s[0]=0.;s[-1]=length
    return s


def band_intervals(s, z, low, high, pad=0.):
    """Intervals of the axis ``s`` where any profile of ``z`` (profiles × len(s)) is within [low, high].

    A segment between two samples counts when it crosses the band, so a thin band (low == high)
    is still found. Every island or shoal in the band adds its own interval.
    """
    s = np.asarray(s, float); z = np.asarray(z, float)
    require(low <= high, "Fine band: the lower elevation must not exceed the upper one.")
    a, b = z[:, :-1], z[:, 1:]
    valid = np.isfinite(a) & np.isfinite(b)
    hit = valid & (np.minimum(a, b) <= high) & (np.maximum(a, b) >= low)
    segment = hit.any(axis=0)
    intervals = []
    for i in np.flatnonzero(segment):
        lo, hi = max(0., s[i] - pad), min(s[-1], s[i + 1] + pad)
        if intervals and lo <= intervals[-1][1]:
            intervals[-1][1] = max(intervals[-1][1], hi)
        else:
            intervals.append([lo, hi])
    return [tuple(v) for v in intervals]


def coast_axis(length, intervals, step, ratio, max_sea, max_land, land_from=None, max_nodes=400000):
    """Node positions on [0, length] (0 = offshore side) with the finest ``step`` inside ``intervals``.

    Away from the bands the target step grows like a geometric series of ratio ``ratio``
    (step + (ratio - 1) × distance), capped at ``max_sea`` seaward of ``land_from`` and at
    ``max_land`` landward of it. Nodes are placed at equal increments of the integrated
    density 1/h, so the actual ratio between adjacent cells stays close to ``ratio``.
    """
    L, h0, r = float(length), float(step), float(ratio)
    require(L > 0 and h0 > 0, "Coast step and domain length must be positive.")
    require(1. <= r <= 1.15, "Growth ratio must be between 1.00 and 1.15.")
    require(max_sea >= h0 and max_land >= h0, "Maximum steps must be at least the coast step.")
    require(len(intervals) > 0, "No part of the grid lies in the fine band: change the band elevations.")
    land_from = max(b for _, b in intervals) if land_from is None else float(land_from)
    ds = min(h0 / 4., L / 2000.)
    t = np.linspace(0, L, int(np.ceil(L / ds)) + 1)
    distance = np.full_like(t, np.inf)
    for a, b in intervals:
        distance = np.minimum(distance, np.where(t < a, a - t, np.where(t > b, t - b, 0.)))
    cap = np.where(t > land_from, float(max_land), float(max_sea))
    h = np.minimum(cap, h0 + (r - 1.) * distance)
    density = np.concatenate([[0.], np.cumsum(.5 * (1 / h[1:] + 1 / h[:-1]) * np.diff(t))])
    cells = max(1, int(np.ceil(density[-1] - 1e-9)))
    require(cells + 1 <= max_nodes, "Too many nodes along the axis: increase the step.")
    s = np.interp(np.linspace(0, density[-1], cells + 1), density, t)
    s[0], s[-1] = 0., L
    return s

"""2D pen geometry. Every list of control polygons describes ONE continuous stroke.
Only svg_runs needs fontTools. Only clip_runs needs Shapely. Units belong to caller.
"""
import numpy as np


def svg_runs(d, matrix=None):
    """Split even coincident moveto commands. Supply the accumulated affine transform."""
    from fontTools.svgLib.path import parse_path
    from fontTools.pens.recordingPen import RecordingPen
    m = np.eye(3) if matrix is None else np.asarray(matrix, dtype=float)
    if m.shape != (3, 3) or not np.allclose(m[2], [0, 0, 1]):
        raise ValueError("Expected an affine 3x3 matrix")
    pen = RecordingPen()
    parse_path(d, pen)
    strokes, run = [], []
    for op, args in pen.value:
        p = [m[:2, :2] @ xy + m[:2, 2] for xy in args]
        if op == "moveTo":
            run = []
            strokes.append(run)
            here = first = p[0]
        elif op == "closePath":
            if not np.array_equal(here, first):
                run.append(np.array([here, first]))
            here = first
        elif op in ("lineTo", "qCurveTo", "curveTo"):
            run.append(np.array([here] + p))
            here = p[-1]
        elif op != "endPath":
            raise ValueError(op)
    return [s for s in strokes if s]


def split(poly, t):
    """de Casteljau split of a line, quadratic or cubic, retaining control points."""
    p = np.asarray(poly, float)
    if not 0 <= t <= 1 or p.shape not in ((2, 2), (3, 2), (4, 2)):
        raise ValueError("Bad control polygon or t")
    a, b = [p[0]], [p[-1]]
    while len(p) > 1:
        p = (1-t)*p[:-1] + t*p[1:]
        a.append(p[0])
        b.append(p[-1])
    return np.array(a), np.array(b[::-1])


def subpath(run, start, end):
    """Parameter is segment index plus local t, not normalized distance."""
    if not 0 <= start < end <= len(run):
        raise ValueError("Invalid parameter range")
    result = []
    for i in range(int(start), int(np.ceil(end))):
        lo, hi = max(0, start-i), min(1, end-i)
        p = split(run[i], hi)[0]
        result.append(split(p, lo/hi)[1] if lo else p)
    return result


def table(run, step):
    """Build an arc lookup. step bounds length between adjacent parameter samples."""
    if not run or step <= 0:
        raise ValueError("Need one stroke and positive step")
    pts, ts = [], []
    for i, item in enumerate(run):
        p = np.asarray(item, float)
        if i and not np.allclose(run[i-1][-1], p[0], rtol=0, atol=1e-8):
            raise ValueError("Pen lift inside a stroke")
        bound = (len(p)-1)*np.linalg.norm(np.diff(p, axis=0), axis=1).max()
        n = max(len(p), int(np.ceil(bound/step)))
        t = np.arange(n) / n
        a = p[None, :, :]
        while a.shape[1] > 1:
            a = (1-t[:, None, None])*a[:, :-1] + t[:, None, None]*a[:, 1:]
        pts.append(a[:, 0])
        ts.append(t+i)
    xy = np.vstack(pts + [run[-1][-1]])
    param = np.concatenate(ts + [[len(run)]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    if s[-1] == 0:
        raise ValueError("A dot requires a dab, not a curve")
    return s, param, xy


def sample(run, step, pressure=None):
    """Columns x,y,relative width. pressure is [(arc_fraction,value), ...]."""
    s, _, p = table(run, step/2)
    f = np.linspace(0, 1, max(2, int(np.ceil(s[-1]/step))+1))
    q = np.column_stack([np.interp(f*s[-1], s, a) for a in p.T])
    if pressure is None:
        return np.column_stack((q, np.ones(len(q))))
    t, v = np.asarray(pressure, float).T
    if np.any(np.diff(t) <= 0) or t[0] < 0 or t[-1] > 1 or np.min(v) < 0:
        raise ValueError("Pressure anchors must be ordered and nonnegative")
    return np.column_stack((q, np.interp(f, t, v)))


def ribbon(xy, offsets):
    """Normal offset. Inspect tight turns for intersections before using as artwork."""
    p = np.asarray(xy, float)[:, :2]
    v = np.gradient(p, axis=0)
    mag = np.linalg.norm(v, axis=1)
    if np.any(mag < 1e-10):
        raise ValueError("Split the cusp or remove duplicate points")
    normal = np.column_stack((-v[:, 1], v[:, 0])) / mag[:, None]
    return p + normal*np.broadcast_to(offsets, (len(p),))[:, None]


def dashes(run, step, pitch, duty, phase=0):
    """Cut original Beziers. phase = distance along period at the start of this run."""
    if pitch <= 0 or not 0 < duty < 1:
        raise ValueError("Need positive pitch and duty in (0,1)")
    s, t, _ = table(run, step)
    parts = []
    for a in np.arange(-(phase % pitch), s[-1], pitch):
        lo, hi = max(a, 0), min(a+duty*pitch, s[-1])
        if hi > lo:
            parts.append(subpath(run, *np.interp([lo, hi], s, t)))
    return parts, float((phase+s[-1]) % pitch)


def clip_runs(run, step, cover=None, inside=None):
    """Clip centreline by geometry, with fractions on the ORIGINAL stroke for pressure.
    Opaque vector cover only. Soft edges and thick caps require a silhouette mask too.
    """
    from shapely.geometry import LineString
    s, t, xy = table(run, step)
    spans = []
    # Intersect each chord separately so self-crossings retain their own arc coordinate.
    for i, (a, b) in enumerate(zip(xy, xy[1:])):
        if s[i+1] == s[i]:
            continue
        line = LineString([a, b])
        obj = line if inside is None else line.intersection(inside)
        if cover is not None:
            obj = obj.difference(cover)
        pieces = list(getattr(obj, "geoms", (obj,)))
        ranges = []
        for g in pieces:
            if g.is_empty or g.geom_type != "LineString":
                continue
            u = (np.asarray(g.coords)-a) @ (b-a) / np.dot(b-a, b-a)
            ranges.append(np.clip([min(u), max(u)], 0, 1))
        for lo, hi in sorted(ranges, key=lambda z:z[0]):
            start, end = s[i] + np.array([lo, hi])*(s[i+1]-s[i])
            if end <= start:
                continue
            if spans and start <= spans[-1][1]+1e-9:
                spans[-1][1] = max(spans[-1][1], end)
            else:
                spans.append([start, end])
    return [(subpath(run, *np.interp(pair, s, t)), np.asarray(pair)/s[-1])
            for pair in spans]

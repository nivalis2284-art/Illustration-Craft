"""Resolution-independent stroke geometry. Distances refer to the complete centreline."""

import math, json
from functools import lru_cache
import numpy as np
import skia as sk
from fontTools.svgLib.path import parse_path
from fontTools.pens.basePen import BasePen

# belly, edge blur fraction, fibres, grain, normal drift, pressure exponent
PENS = {
    "graphite": (0.60, 0.025, 11, 0.66, 0.025, 0.78),
    "fine_ink": (1, 0, 0, 0, 0, 1),
    "dip_pen": (0.98, 0, 2, 0, 0.007, 1.48),
    "brush_ink": (0.89, 0.008, 14, 0.14, 0.018, 1.2),
    "dry_brush": (0.085, 0, 50, 0.52, 0.025, 1),
    "soft_brush": (0.57, 0.27, 0, 0, 0, 0.84),
    "watercolor": (0.42, 0.032, 0, 0.16, 0.062, 0.8),
    "paint_brush": (0.86, 0.02, 25, 0.08, 0.01, 0.86),
}


class Brush(str):
    def __new__(cls, name):
        if name not in PENS:
            raise ValueError(name)
        return str.__new__(cls, name)


class Pen(BasePen):
    def __init__(self):
        super().__init__(None)
        self.path = sk.Path()

    def _moveTo(self, p):
        self.path.moveTo(*p)

    def _lineTo(self, p):
        self.path.lineTo(*p)

    def _curveToOne(self, a, b, c):
        self.path.cubicTo(*a, *b, *c)

    def _qCurveToOne(self, a, b):
        self.path.quadTo(*a, *b)

    def _closePath(self):
        self.path.close()


@lru_cache(5000)
def path(d):
    pen = Pen()
    parse_path(d, pen)
    return pen.path


def rgb(v, a=1):
    h = v.lstrip("#")
    if len(h) == 3:
        h = "".join(t * 2 for t in h)
    return (round(min(1, max(0, a)) * 255) << 24) | (int(h, 16) & 0xFFFFFF)


def poly(xy, close=True):
    return sk.Path().addPoly([sk.Point(x, y) for x, y in xy.tolist()], close)


def interp(p, t):
    if np.isscalar(p):
        return t * 0 + p
    v = np.array(p)
    if v.ndim == 1:
        return np.interp(t, np.linspace(0, 1, len(v)), v)
    return np.interp(t, v[:, 0], v[:, 1])


def spines(o, f=1):
    m = sk.PathMeasure(path(o["d"]), False, 2)
    runs = []
    while True:
        runs.append(m.getLength())
        if not m.nextContour():
            break
    total = sum(runs)
    remaining = total * f
    offset = 0
    m = sk.PathMeasure(path(o["d"]), False, 2)
    for L in runs:
        if L > 0 and remaining > 0:
            n = min(
                50000, max(4, int(math.ceil(L / min(3, max(0.75, o["width"] * 0.13)))))
            )
            s = np.linspace(0, L, n + 1)
            if remaining < L:
                s = np.r_[s[s < remaining], remaining]
            vals = [m.getPosTan(float(i)) for i in s]
            xy = np.array([(a.fX, a.fY) for a, b in vals])
            t = np.array([(b.fX, b.fY) for a, b in vals])
            yield xy, t[:, ::-1] * [-1, 1], (s + offset) / max(0.00001, total)
        if not m.nextContour():
            break
        remaining -= L
        offset += L


def ribbons(o, f=1, detail=True):
    key = o.get("brush", "fine_ink")
    load, soft, hairs, grain, wander, power = PENS[key]
    hairs = int(o.get("bristles", hairs)) if detail else 0
    seed = o.get("seed", 1)
    w = o["width"]
    rot = math.radians(o.get("rotation", 0))
    for xy, n, t in spines(o, f):
        rng = np.random.default_rng(seed)
        drift = np.interp(t, np.linspace(0, 1, 12), rng.normal(size=12))
        xy = xy + n * (drift * w * o.get("wander", wander))[:, None]
        p = interp(o.get("pressure", 1), t).clip(0, 4)
        for end, v in enumerate(o.get("taper", [0, 0])):
            if v:
                p *= np.minimum(1, (1 - t if end else t) / v)
        tilt = interp(o.get("tilt", 0), t).clip(0, 1)
        speed = interp(o.get("speed", 1), t).clip(0.1, 10)
        r = (
            0.5
            * w
            * (p**power)
            * (
                1
                - tilt * 0.68 * (n[:, 0] * math.cos(rot) + n[:, 1] * math.sin(rot)) ** 2
            )
        )
        r /= speed**0.15
        r = r[:, None]
        arm = n * r
        if o.get("cap") == "square":
            xy[0] -= arm[0, ::-1] * [1, -1]
            xy[-1] += arm[-1, ::-1] * [1, -1]

        def band(a, b):
            return np.vstack((xy + arm * a, (xy + arm * b)[::-1]))

        body = band(1, -1)
        if o.get("cap", "round") == "round":

            def cap(i):
                q = np.linspace(0, np.pi, 12)[:, None]
                x, y = arm[i]
                return xy[i] + (arm[i] * np.cos(q) + np.array([y, -x]) * np.sin(q)) * (
                    1 if i else -1
                )

            body = np.vstack([xy + arm, cap(-1), (xy - arm)[::-1], cap(0)])
        yield body, load, soft * w
        if key == "watercolor":
            for i in (-1, 1):
                yield (
                    band(i, (0.85 + 0.07 * np.cos(t[:, None] * 29)) * i),
                    0.21,
                    w * 0.041,
                )
        for i in range(min(96, hairs)):
            d = rng.uniform(-1.12, 1.12)
            q = d + 0.04 * np.sin(19 * t + rng.uniform(0, 6))
            tooth = rng.uniform(0.015, 0.12) * (1 + 0.48 * np.cos(25 * t + i))
            if key == "dry_brush":
                tooth *= np.maximum(
                    0, np.interp(t, np.linspace(0, 1, 13), rng.uniform(-0.5, 1.5, 13))
                )
            yield band(q[:, None], (q + tooth)[:, None]), rng.uniform(0.14, 0.61), 0


def paint(o, a=1, b=0):
    p = sk.Paint(AntiAlias=True, Color=rgb(o.get("color", "#000000"), a))
    if b > 0.07:
        p.setMaskFilter(sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, float(b)))
    if g := o.get("gradient"):
        colors = [rgb(c, v) for _, c, v in g["stops"]]
        args = (colors, [float(t) for t, _, _ in g["stops"]])
        v = g["coords"]
        if g["kind"] == "radial":
            shader = sk.GradientShader.MakeRadial(
                tuple(v[:2]), max(0.0001, v[2]), *args
            )
        else:
            shader = sk.GradientShader.MakeLinear([tuple(v[:2]), tuple(v[2:])], *args)
        if shader and "matrix" in g:
            u, v, x, y, dx, dy = g["matrix"]
            shader = shader.makeWithLocalMatrix(
                sk.Matrix.MakeAll(u, x, dx, v, y, dy, 0, 0, 1)
            )
        if shader:
            p.setShader(shader)
    return p


@lru_cache(16)
def paper(seed, amount):
    r = np.random.default_rng(seed)
    a = np.full((256, 256, 4), 255, np.uint8)
    a[:, :, 3] = 255 * (1 - amount * np.clip(r.normal(0.48, 0.33, (256, 256)), 0, 1))
    return sk.Image.fromarray(a, colorType=sk.kRGBA_8888_ColorType).makeShader(
        sk.TileMode.kRepeat, sk.TileMode.kRepeat
    )


# Geometry is reusable across crops, visibility changes and output sizes.
# Cache only small ink curves. A textured brush may contain dozens of ribbons.
@lru_cache(16000)
def ink_paths(params):
    o = json.loads(params)
    return tuple(poly(v) for v, _, _ in ribbons(o))


def simple_ink(o):
    return o.get("brush") == "fine_ink" and not o.get("bristles") and not o.get("grain")


def ink_geometry(o):
    keys = (
        "d",
        "width",
        "pressure",
        "tilt",
        "speed",
        "taper",
        "cap",
        "wander",
        "rotation",
        "seed",
    )
    return ink_paths(
        json.dumps({k: o[k] for k in keys if k in o}, separators=(",", ":"))
    )


def stroke(c, o, f):
    name = o["brush"]
    w = o["width"]
    grain = o.get("grain", PENS[name][3])
    bounds = (
        path(o["d"])
        .getBounds()
        .makeOutset(
            w * 4 + o.get("edge", 0) * 4 + 10, w * 4 + o.get("edge", 0) * 4 + 10
        )
    )
    if grain:
        c.saveLayer(bounds, None)
    flow = o.get("flow", 1) * (1 - o.get("dryness", 0) * 0.66)
    softness = o.get("edge", 0) + w * 0.08 * o.get("wetness", 0)
    if f == 1 and simple_ink(o) and len(o["d"]) < 4096:
        for shape in ink_geometry(o):
            c.drawPath(shape, paint(o, flow, softness))
    else:
        for v, a, blur in ribbons(o, f):
            c.drawPath(poly(v), paint(o, a * flow, blur + softness))
    if grain:
        g = sk.Paint(Shader=paper(489, float(grain)), BlendMode=sk.BlendMode.kDstIn)
        c.drawRect(bounds, g)
        c.restore()

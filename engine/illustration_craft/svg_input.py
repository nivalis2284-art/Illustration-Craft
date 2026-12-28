"""Bounded static SVG importer. Coordinates and resources stay local to the Canvas."""

import base64
import hashlib
import io
import json
import math
import re
from pathlib import Path

from fontTools.misc.transform import Transform, Identity
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path
from lxml import etree
from PIL import Image, ImageColor

from .brush import PENS, path as checked_path
from .document import Canvas

_NUM = r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
_REF = re.compile(r"url\(\s*#([\w.-]+)\s*\)\Z")
_ID = re.compile(r"[\w.-]+\Z")
_IDENTITY = (1, 0, 0, 1, 0, 0)
_PROPS = {
    "fill",
    "fill-opacity",
    "fill-rule",
    "stroke",
    "stroke-width",
    "stroke-opacity",
    "stroke-linecap",
    "stroke-linejoin",
    "visibility",
    "color",
    "clip-rule",
    "display",
    "opacity",
    "clip-path",
    "stop-color",
    "stop-opacity",
    "mix-blend-mode",
}
_INHERIT = _PROPS - {"display", "opacity", "clip-path", "mix-blend-mode"}
_DEFAULT = {
    "fill": "#000000",
    "stroke": "none",
    "color": "#000000",
    "fill-rule": "nonzero",
    "visibility": "visible",
}
_SHAPES = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}
_MAX_BYTES = 128 * 1024 * 1024


def _number(s, default=None):
    if s is None and default is not None:
        return default
    if not isinstance(s, str) or not re.fullmatch(_NUM, s.strip()):
        raise ValueError("Invalid SVG number")
    v = float(s)
    if not math.isfinite(v) or abs(v) > 1e7:
        raise ValueError("SVG number out of bounds")
    return v


def _numbers(s):
    tokens = re.findall(_NUM, s)
    if len(tokens) > 100000:
        raise ValueError("SVG number list exceeds limit")
    if re.sub(_NUM, "", s).strip(" ,\t\r\n"):
        raise ValueError("Invalid SVG number list")
    return [_number(t) for t in tokens]


def _check_d(d):
    if len(d) > 1_000_000 or re.sub(_NUM + r"|[MmZzLlHhVvCcSsQqTtAa]", "", d).strip(
        " ,\t\r\n"
    ):
        raise ValueError("Invalid SVG path")
    nums = re.findall(_NUM, d)
    if len(nums) > 100000:
        raise ValueError("SVG path exceeds limit")
    for n in nums:
        _number(n)


def _length(s, default=0, base=1):
    if s is None:
        return default
    s = s.strip()
    if s.endswith("%"):
        return _number(s[:-1]) * base / 100
    m = re.fullmatch("(" + _NUM + r")(px|pt|pc|mm|cm|in)?", s)
    if not m:
        raise ValueError("Unsupported SVG length")
    return (
        _number(m[1])
        * {
            None: 1,
            "px": 1,
            "pt": 96 / 72,
            "pc": 16,
            "mm": 96 / 25.4,
            "cm": 96 / 2.54,
            "in": 96,
        }[m[2]]
    )


def _transform(s):
    t = Identity
    if not s:
        return t
    pattern = r"([A-Za-z]+)\s*\(([^()]*)\)"
    if re.sub(pattern, "", s).strip(" ,\t\r\n"):
        raise ValueError("Invalid SVG transform")
    for name, args in re.findall(pattern, s):
        n = _numbers(args)
        if name == "matrix" and len(n) == 6:
            q = Transform(*n)
        elif name == "translate" and len(n) in (1, 2):
            q = Identity.translate(n[0], n[1] if len(n) == 2 else 0)
        elif name == "scale" and len(n) in (1, 2):
            q = Identity.scale(n[0], n[-1])
        elif name == "rotate" and len(n) in (1, 3):
            x, y = n[1:] if len(n) == 3 else (0, 0)
            q = Identity.translate(x, y).rotate(math.radians(n[0])).translate(-x, -y)
        elif name in ("skewX", "skewY") and len(n) == 1:
            z = math.tan(math.radians(n[0]))
            q = (
                Transform(1, 0, z, 1, 0, 0)
                if name == "skewX"
                else Transform(1, z, 0, 1, 0, 0)
            )
        else:
            raise ValueError("Unsupported SVG transform")
        t = t.transform(q)
        if any(not math.isfinite(v) or abs(v) > 1e8 for v in t):
            raise ValueError("SVG transform out of bounds")
    return t


def _tag(e):
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


def _style(e, parent):
    out = {k: v for k, v in parent.items() if k in _INHERIT}
    out.update({k: v for k, v in e.attrib.items() if k in _PROPS})
    for decl in e.get("style", "").split(";"):
        if ":" in decl:
            k, v = (x.strip() for x in decl.split(":", 1))
            if k in _PROPS:
                out[k] = v
    for k in list(out):
        if out[k] == "inherit":
            if k in parent:
                out[k] = parent[k]
            else:
                del out[k]
    return out


def _alpha(s, default=1):
    if s is None:
        return default
    v = _length(s, base=1)
    return max(0, min(1, v))


def _color(s, current="#000000"):
    if s == "currentColor":
        s = current
    if s == "transparent":
        return "#000000", 0
    try:
        r, g, b, a = ImageColor.getcolor(s, "RGBA")
    except (ValueError, TypeError) as exc:
        raise ValueError("Unsupported SVG color") from exc
    return "#%02x%02x%02x" % (r, g, b), a / 255


def _geometry(e):
    tag = _tag(e)
    n = lambda k, d=0: _length(e.get(k), d)
    f = lambda v: format(v, ".12g")
    if tag == "path":
        d = e.get("d", "")
        _check_d(d)
    elif tag in ("polyline", "polygon"):
        p = _numbers(e.get("points", ""))
        if len(p) < 4 or len(p) % 2:
            return ""
        d = "M" + " L".join(f"{f(x)} {f(y)}" for x, y in zip(p[::2], p[1::2]))
        if tag == "polygon":
            d += " Z"
    elif tag == "line":
        d = f"M{f(n('x1'))} {f(n('y1'))} L{f(n('x2'))} {f(n('y2'))}"
    elif tag in ("circle", "ellipse"):
        x, y = n("cx"), n("cy")
        rx = n("r") if tag == "circle" else n("rx")
        ry = rx if tag == "circle" else n("ry")
        if min(rx, ry) <= 0:
            return ""
        d = f"M{f(x - rx)} {f(y)} A{f(rx)} {f(ry)} 0 1 0 {f(x + rx)} {f(y)} A{f(rx)} {f(ry)} 0 1 0 {f(x - rx)} {f(y)} Z"
    elif tag == "rect":
        x, y, w, h = n("x"), n("y"), n("width"), n("height")
        if min(w, h) <= 0:
            return ""
        rx = min(w / 2, max(0, n("rx", n("ry"))))
        ry = min(h / 2, max(0, n("ry", n("rx"))))
        if rx and ry:
            d = (
                f"M{f(x + rx)} {f(y)} H{f(x + w - rx)} A{f(rx)} {f(ry)} 0 0 1 {f(x + w)} {f(y + ry)} "
                f"V{f(y + h - ry)} A{f(rx)} {f(ry)} 0 0 1 {f(x + w - rx)} {f(y + h)} H{f(x + rx)} "
                f"A{f(rx)} {f(ry)} 0 0 1 {f(x)} {f(y + h - ry)} V{f(y + ry)} A{f(rx)} {f(ry)} 0 0 1 {f(x + rx)} {f(y)} Z"
            )
        else:
            d = f"M{f(x)} {f(y)} H{f(x + w)} V{f(y + h)} H{f(x)} Z"
    else:
        return ""
    if d:
        try:
            checked_path(d)
        except Exception as exc:
            raise ValueError("Invalid SVG path") from exc
    return d


def _mapped(d, t):
    pen = SVGPathPen(None)
    parse_path(d, TransformPen(pen, t))
    return pen.getCommands()


def read_svg(path, assets_root):
    """Read a UTF-8 static SVG into a Canvas; assets_root is the project root.

    Unsupported visual features are reported in data['warnings']. Unsafe XML,
    external references, invalid geometry and excessive inputs raise ValueError.
    Only embedded PNG/JPEG images are written, under assets/ by content hash.
    """
    with Path(path).open("rb") as f:
        raw = f.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ValueError("SVG exceeds size limit")
    try:
        xml = raw.decode("utf-8-sig")
        if "\x00" in xml or re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.I):
            raise ValueError("DTD and entities are forbidden")
        # Keep bulky inline PNGs out of the XML parser's attribute buffer.
        embedded = {}

        def lift(m):
            key = "data:image/png;base64,ICRES" + str(len(embedded))
            embedded[key] = m[0]
            return key

        xml = re.sub(r"data:image/(?:png|jpeg);base64,[A-Za-z0-9+/=]{1500,}", lift, xml)
        root = etree.fromstring(
            xml.encode("utf-8"),
            etree.XMLParser(
                resolve_entities=False,
                no_network=True,
                load_dtd=False,
                huge_tree=False,
                remove_comments=True,
                remove_pis=True,
            ),
        )
    except (UnicodeError, etree.XMLSyntaxError) as exc:
        raise ValueError("Invalid UTF-8 SVG") from exc
    if _tag(root) != "svg" or etree.QName(root).namespace not in (
        None,
        "http://www.w3.org/2000/svg",
    ):
        raise ValueError("Expected SVG root")
    ids = {}
    count = 0
    forbidden = {
        "script",
        "foreignObject",
        "animate",
        "animateMotion",
        "animateTransform",
        "set",
        "style",
        "iframe",
        "object",
        "embed",
    }
    for e in root.iter():
        count += 1
        if count > 20000 or len(list(e.iterancestors())) > 64:
            raise ValueError("SVG structure exceeds limit")
        tag = _tag(e)
        if tag in forbidden:
            raise ValueError("Active SVG content is forbidden")
        for k, v in e.attrib.items():
            key = etree.QName(k).localname
            if key.lower().startswith("on"):
                raise ValueError("Event handlers are forbidden")
            if key == "href" and not (v.startswith("#") and _ID.fullmatch(v[1:])):
                if tag != "image" or not re.fullmatch(
                    r"data:image/(?:png|jpeg);base64,[A-Za-z0-9+/=\s]+", v, re.I
                ):
                    raise ValueError("External SVG references are forbidden")
            if re.search(r"url\s*\(", v, re.I):
                urls = re.findall(r"url\s*\([^)]*\)", v, re.I)
                if not urls or any(not _REF.fullmatch(u) for u in urls):
                    raise ValueError("External SVG URLs are forbidden")
        if keyid := e.get("id"):
            if not _ID.fullmatch(keyid) or keyid in ids:
                raise ValueError("Invalid or duplicate SVG id")
            ids[keyid] = e

    vb = _numbers(root.get("viewBox", ""))
    if vb and (len(vb) != 4 or min(vb[2:]) <= 0):
        raise ValueError("Invalid SVG viewBox")
    w = _length(root.get("width"), vb[2] if vb else 300, vb[2] if vb else 300)
    h = _length(root.get("height"), vb[3] if vb else 150, vb[3] if vb else 150)
    if w < 0.5 or h < 0.5 or w > 32000 or h > 32000 or w * h > 130_000_000:
        raise ValueError("SVG canvas size exceeds limit")
    doc = Canvas(round(w), round(h))
    doc.root = Path(assets_root).resolve()
    doc.data["source"] = "svg"
    warnings = []
    doc.data["warnings"] = warnings

    def warn(msg):
        if msg not in warnings:
            warnings.append(msg)

    viewport = Identity
    if vb:
        x, y, bw, bh = vb
        par = root.get("preserveAspectRatio", "xMidYMid meet").strip().split()
        sx, sy = w / bw, h / bh
        if par and par[0] == "none":
            viewport = Identity.scale(sx, sy).translate(-x, -y)
        else:
            align = par[0] if par else "xMidYMid"
            if not re.fullmatch(r"x(?:Min|Mid|Max)Y(?:Min|Mid|Max)", align) or (
                len(par) > 1 and par[1] not in ("meet", "slice")
            ):
                raise ValueError("Unsupported preserveAspectRatio")
            scale = max(sx, sy) if len(par) > 1 and par[1] == "slice" else min(sx, sy)
            ax = {"Min": 0, "Mid": 0.5, "Max": 1}[align[1:4]]
            ay = {"Min": 0, "Mid": 0.5, "Max": 1}[align[5:8]]
            viewport = (
                Identity.translate((w - bw * scale) * ax, (h - bh * scale) * ay)
                .scale(scale)
                .translate(-x, -y)
            )

    def href(e):
        return e.get("href") or e.get("{http://www.w3.org/1999/xlink}href")

    def gradient(ref, d, seen=()):
        if ref in seen or len(seen) > 16 or ref not in ids:
            raise ValueError("Invalid SVG gradient reference")
        e = ids[ref]
        tag = _tag(e)
        if tag not in ("linearGradient", "radialGradient"):
            raise ValueError("Expected SVG gradient")
        attrs = {}
        stops = []
        chain = []
        cur = e
        visited = set(seen)
        while cur is not None:
            ident = cur.get("id")
            if (
                ident in visited
                or len(chain) >= 16
                or _tag(cur) not in ("linearGradient", "radialGradient")
            ):
                raise ValueError("Invalid SVG gradient chain")
            visited.add(ident)
            chain.append(cur)
            link = href(cur)
            if link and (not link.startswith("#") or link[1:] not in ids):
                raise ValueError("Invalid SVG gradient reference")
            cur = ids[link[1:]] if link else None
        for node in reversed(chain):
            attrs.update(node.attrib)
            children = [c for c in node if _tag(c) == "stop"]
            if children:
                stops = children
        if not stops:
            return "#000000", 0
        rows = []
        for stop in stops:
            st = _style(stop, {})
            color, a = _color(
                st.get("stop-color", "#000000"), st.get("color", "#000000")
            )
            offset = max(rows[-1][0] if rows else 0, _alpha(stop.get("offset"), 0))
            rows.append([offset, color, a * _alpha(st.get("stop-opacity"))])
        if len(rows) == 1:
            return rows[0][1], rows[0][2]
        units = attrs.get("gradientUnits", "objectBoundingBox")
        gt = _transform(attrs.get("gradientTransform"))
        if units == "objectBoundingBox":
            bounds = checked_path(d).computeTightBounds()
            bw, bh = bounds.width(), bounds.height()
            if bw <= 0 or bh <= 0:
                return rows[-1][1], rows[-1][2]
            gt = (
                Identity.translate(bounds.left(), bounds.top())
                .scale(bw, bh)
                .transform(gt)
            )
            bx = by = 1
        elif units == "userSpaceOnUse":
            bx, by = (vb[2], vb[3]) if vb else (w, h)
        else:
            raise ValueError("Invalid gradient units")
        if attrs.get("spreadMethod", "pad") != "pad":
            warn("Gradient spread modes are rendered as pad")

        def coord(k, default, base):
            return _length(attrs.get(k), default * base, base)

        if tag == "linearGradient":
            coords = [
                coord("x1", 0, bx),
                coord("y1", 0, by),
                coord("x2", 1, bx),
                coord("y2", 0, by),
            ]
            kind = "linear"
        else:
            cx, cy = coord("cx", 0.5, bx), coord("cy", 0.5, by)
            radius = coord("r", 0.5, math.hypot(bx, by) / math.sqrt(2))
            if radius <= 0:
                return rows[-1][1], rows[-1][2]
            if ("fx" in attrs and coord("fx", 0.5, bx) != cx) or (
                "fy" in attrs and coord("fy", 0.5, by) != cy
            ):
                warn("Radial gradient focal points are rendered at the center")
            coords, kind = [cx, cy, radius], "radial"
        return dict(kind=kind, coords=coords, stops=rows, matrix=list(gt)), 1

    def paint_value(value, st, d):
        if value == "none":
            return None, 0
        match = _REF.fullmatch(value)
        if match:
            return gradient(match[1], d)
        return _color(value, st.get("color", "#000000"))

    def clip_geometry(ref, transform):
        nonlocal geometry_bytes
        if ref not in ids or _tag(ids[ref]) != "clipPath":
            raise ValueError("Invalid clip-path reference")
        node = ids[ref]
        if node.get("clipPathUnits", "userSpaceOnUse") != "userSpaceOnUse":
            warn("Object bounding box clip paths are unsupported")
            return None
        parts = []
        rules = set()

        def collect(n, t, style):
            nonlocal geometry_bytes
            t = t.transform(_transform(n.get("transform")))
            if any(not math.isfinite(v) or abs(v) > 1e8 for v in t):
                raise ValueError("SVG clip transform out of bounds")
            style = _style(n, style)
            if style.get("display") == "none":
                return
            tag = _tag(n)
            if tag in _SHAPES:
                if style.get("visibility") in ("hidden", "collapse"):
                    return
                geometry_bytes += len(n.get("d", "")) + len(n.get("points", "")) + 100
                if geometry_bytes > 16_000_000:
                    raise ValueError("Expanded SVG geometry exceeds limit")
                d = _geometry(n)
                if d:
                    parts.append(_mapped(d, t))
                    rules.add(style.get("clip-rule", "nonzero"))
            elif tag in ("g", "clipPath"):
                for child in n:
                    collect(child, t, style)
            else:
                warn("Unsupported clip element: " + tag)

        collect(node, transform, {})
        if len(rules) > 1:
            warn("Mixed clip rules are rendered as nonzero")
        return (
            (" ".join(parts), next(iter(rules)) if len(rules) == 1 else "nonzero")
            if parts
            else None
        )

    image_pixels = 0

    def image_asset(e):
        nonlocal image_pixels
        link = href(e) or ""
        link = embedded.get(link, link)
        m = re.fullmatch(
            r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=\s]+)", link, re.I
        )
        if not m:
            raise ValueError("Only embedded PNG/JPEG images are supported")
        try:
            data = base64.b64decode(re.sub(r"\s", "", m[2]), validate=True)
            with Image.open(io.BytesIO(data)) as im:
                if (
                    im.format != m[1].upper()
                    or im.width * im.height > 16_000_000
                    or min(im.size) < 1
                ):
                    raise ValueError("Invalid embedded image size or format")
                image_pixels += im.width * im.height
                if image_pixels > 128_000_000:
                    raise ValueError("Embedded images exceed pixel limit")
                im.verify()
            with Image.open(io.BytesIO(data)) as im:
                im.load()
                iw, ih = im.size
        except Exception as exc:
            raise ValueError("Invalid embedded image") from exc
        name = hashlib.sha256(data).hexdigest() + (
            ".png" if m[1].lower() == "png" else ".jpg"
        )
        folder = (doc.root / "assets").resolve()
        if not folder.is_relative_to(doc.root):
            raise ValueError("Asset directory escapes project root")
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        if target.is_symlink() or (target.exists() and target.read_bytes() != data):
            raise ValueError("Conflicting asset")
        if not target.exists():
            with target.open("xb") as f:
                f.write(data)
        return "assets/" + name, iw, ih

    def metadata(e):
        raw = e.get("data-ic-stroke")
        if raw is None:
            return None
        if len(raw) > 1_000_000:
            raise ValueError("Stroke metadata exceeds limit")
        try:
            m = json.loads(raw)
            if not isinstance(m, dict) or not isinstance(m.get("d"), str):
                raise ValueError()
            d = m["d"]
            _check_d(d)
            checked_path(d)
            color, alpha = _color(m.get("color", "#000000"))
            width = _number(str(m["width"]))
            brush = m.get("brush", "fine_ink")
            if width <= 0 or width > 10000 or brush not in PENS:
                raise ValueError()
            out = dict(d=d, color=color, width=width, brush=brush)

            def bounded(v, lo, hi):
                if (
                    isinstance(v, bool)
                    or not isinstance(v, (float, int))
                    or not math.isfinite(v)
                    or not lo <= v <= hi
                ):
                    raise ValueError()
                return v

            for k in ("pressure", "tilt", "speed"):
                if k in m:
                    v = m[k]
                    if isinstance(v, list):
                        if not 1 <= len(v) <= 4096:
                            raise ValueError()
                        high = 4 if k != "speed" else 10
                        if isinstance(v[0], list):
                            if len(v) < 2 or any(
                                not isinstance(x, list) or len(x) != 2 for x in v
                            ):
                                raise ValueError()
                            out[k] = [
                                [bounded(x[0], 0, 1), bounded(x[1], 0, high)] for x in v
                            ]
                            if any(a[0] >= b[0] for a, b in zip(out[k], out[k][1:])):
                                raise ValueError()
                        else:
                            out[k] = [bounded(x, 0, high) for x in v]
                    else:
                        out[k] = bounded(v, 0, 4 if k != "speed" else 10)
            for k in (
                "flow",
                "grain",
                "dryness",
                "wetness",
                "wander",
                "edge",
                "rotation",
                "seed",
                "bristles",
            ):
                if k in m:
                    out[k] = bounded(
                        m[k],
                        -360 if k == "rotation" else 0,
                        360
                        if k == "rotation"
                        else 100000
                        if k == "seed"
                        else 96
                        if k == "bristles"
                        else 4
                        if k in ("edge", "wander")
                        else 1,
                    )
            if "taper" in m:
                if not isinstance(m["taper"], list) or len(m["taper"]) != 2:
                    raise ValueError()
                out["taper"] = [bounded(v, 0, 1) for v in m["taper"]]
            if "cap" in m:
                if m["cap"] not in ("round", "butt", "square"):
                    raise ValueError()
                out["cap"] = m["cap"]
            return out, alpha
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            raise ValueError("Invalid data-ic-stroke metadata") from exc

    expanded = 0
    geometry_bytes = 0

    named_layers = {}

    def visit(e, parent, st, t, clip=None, refs=()):
        nonlocal expanded, geometry_bytes
        expanded += 1
        if expanded > 30000 or len(refs) > 16:
            raise ValueError("SVG expansion exceeds limit")
        tag = _tag(e)
        if tag in (
            "defs",
            "linearGradient",
            "radialGradient",
            "clipPath",
            "metadata",
            "title",
            "desc",
        ):
            return
        st = _style(e, st)
        hidden = st.get("display") == "none"
        if hidden and e.get("data-ic-layer") != "1":
            return
        for attr in (
            "filter",
            "mask",
            "stroke-dasharray",
            "vector-effect",
            "paint-order",
        ):
            if e.get(attr) and e.get(attr) not in ("none", "normal"):
                warn("Unsupported SVG attribute: " + attr)
        for decl in e.get("style", "").split(";"):
            if ":" in decl:
                prop = decl.split(":", 1)[0].strip()
                if prop in (
                    "filter",
                    "mask",
                    "stroke-dasharray",
                    "vector-effect",
                    "paint-order",
                ):
                    warn("Unsupported SVG attribute: " + prop)
        t = t.transform(_transform(e.get("transform")))
        if any(not math.isfinite(v) or abs(v) > 1e8 for v in t):
            raise ValueError("SVG transform out of bounds")
        opacity = _alpha(st.get("opacity"))
        blend = st.get("mix-blend-mode", "normal").replace("soft-light", "softlight")
        if blend not in (
            "normal",
            "softlight",
            "multiply",
            "screen",
            "overlay",
            "lighten",
            "darken",
        ):
            warn("Unsupported SVG blend: " + blend)
            blend = "normal"
        if opacity == 0 and e.get("data-ic-layer") != "1":
            return
        cp = st.get("clip-path")
        if cp and cp != "none":
            match = _REF.fullmatch(cp)
            if not match:
                raise ValueError("Invalid clip-path")
            if clip is not None:
                warn("Nested clip paths use the innermost clip")
            clip = clip_geometry(match[1], t)
        meta = metadata(e)
        geometry_bytes += (
            len(e.get("d", ""))
            + len(e.get("points", ""))
            + len(e.get("data-ic-stroke", ""))
        )
        if geometry_bytes > 16_000_000:
            raise ValueError("Expanded SVG geometry exceeds limit")
        title = next((c.text for c in e if _tag(c) == "title" and c.text), None)
        name = e.get("aria-label") or title or e.get("id") or tag
        if meta:
            if st.get("visibility") in ("hidden", "collapse"):
                return
            layer = doc.layer(name, parent, opacity=opacity, blend=blend)
            clip_id = attach_clip(layer, clip)
            fields, alpha = meta
            fields.update(matrix=list(t), opacity=alpha)
            if clip_id:
                fields["clip"] = clip_id
            layer.add("stroke", **fields)
            return
        if tag in ("svg", "g", "a", "use"):
            if tag == "svg" and e is not root:
                warn("Nested SVG viewports are unsupported")
                return
            group = doc.group(
                name, parent, opacity=opacity, visible=not hidden, blend=blend
            )
            if e.get("data-ic-layer") == "1":
                named_layers[group.id] = e.get("data-ic-kind")
            st.pop("display", None)
            if tag == "use":
                link = href(e) or ""
                if not link.startswith("#") or link[1:] not in ids or link[1:] in refs:
                    raise ValueError("Invalid SVG use reference")
                target = ids[link[1:]]
                if _tag(target) not in _SHAPES | {"g", "use"}:
                    warn("Unsupported use target")
                    return
                t = t.translate(_length(e.get("x")), _length(e.get("y")))
                visit(target, group, st, t, clip, refs + (link[1:],))
            else:
                for child in e:
                    visit(child, group, st, t, clip, refs)
            return
        if tag not in _SHAPES | {"image"}:
            warn("Unsupported SVG element: " + tag)
            return
        if st.get("visibility") in ("hidden", "collapse"):
            return
        layer = doc.layer(name, parent, opacity=opacity, blend=blend)
        clip_id = attach_clip(layer, clip)
        common = dict(matrix=list(t))
        if clip_id:
            common["clip"] = clip_id
        if tag == "image":
            src, iw, ih = image_asset(e)
            x, y = _length(e.get("x")), _length(e.get("y"))
            w, h = _length(e.get("width"), iw), _length(e.get("height"), ih)
            if min(w, h) <= 0:
                return
            par = e.get("preserveAspectRatio", "xMidYMid meet").strip().split()
            sx, sy = w / iw, h / ih
            if par and par[0] == "none":
                dx = dy = 0
            else:
                align = par[0] if par else "xMidYMid"
                if not re.fullmatch(r"x(?:Min|Mid|Max)Y(?:Min|Mid|Max)", align):
                    raise ValueError("Invalid image aspect ratio")
                if len(par) > 1 and par[1] != "meet":
                    warn("Image slice is rendered as meet")
                sx = sy = min(sx, sy)
                dx = (w - iw * sx) * {"Min": 0, "Mid": 0.5, "Max": 1}[align[1:4]]
                dy = (h - ih * sy) * {"Min": 0, "Mid": 0.5, "Max": 1}[align[5:8]]
            common["matrix"] = list(t.translate(x + dx, y + dy).scale(sx, sy))
            layer.image(src, w=iw, h=ih, **common)
            return
        d = _geometry(e)
        if not d:
            return
        if tag != "line":
            color, a = paint_value(st.get("fill", "#000000"), st, d)
            a *= _alpha(st.get("fill-opacity"))
            if color is not None and a:
                fields = dict(clip=clip_id) if clip_id else {}
                rule = st.get("fill-rule", "nonzero")
                if rule not in ("nonzero", "evenodd"):
                    warn("Unsupported fill rule uses nonzero")
                    rule = "nonzero"
                fields.update(matrix=list(t), opacity=a, fillRule=rule)
                layer.fill(d, color, **fields)
        color, a = paint_value(st.get("stroke", "none"), st, d)
        a *= _alpha(st.get("stroke-opacity"))
        width = _length(st.get("stroke-width"), 1)
        if color is not None and a and width > 0:
            if isinstance(color, dict):
                warn("Gradient strokes use the first stop color")
                color = color["stops"][0][1]
            layer.stroke(
                d,
                color,
                width,
                "fine_ink",
                opacity=a,
                cap=st.get("stroke-linecap", "butt"),
                **common,
            )

    def attach_clip(layer, clip):
        if not clip:
            return None
        d, rule = clip
        obj = layer.add("fill", d=d, color="#000000", visible=False, fillRule=rule)
        return obj["id"]

    visit(root, None, _DEFAULT, viewport)
    # Studio SVGs wrap each editable layer in a named group. Avoid turning
    # every stroke into its own user-facing layer on import. Geometry and
    # clip IDs remain per object. Leave generic SVG grouping untouched.
    if named_layers:
        records = {row["id"]: row for row in doc.layers}

        def named_parent(key):
            while key and key not in named_layers:
                key = records[key].get("parent")
            return key

        parents = {k: named_parent(records[k].get("parent")) for k in named_layers}
        containers = set(parents.values())
        # Collapse only when all non-layer groups are plain wrappers.
        owners = {row["id"]: named_parent(row["id"]) for row in doc.layers}
        wrappers = [l for l in doc.layers if l["id"] not in named_layers]
        valid = all(
            l["blend"] == "normal"
            and l["visible"]
            and (not l.get("group") or l["opacity"] == 1)
            for l in wrappers
        )
        valid = valid and all(
            owners[o["layer"]] and owners[o["layer"]] not in containers
            for o in doc.objects
        )
        if valid:
            for o in doc.objects:
                k = o["layer"]
                if k not in named_layers:
                    o["opacity"] *= records[k]["opacity"]
                o["layer"] = owners[k]
            doc.data["layers"] = [l for l in doc.layers if l["id"] in named_layers]
            for row in doc.layers:
                k = row["id"]
                row["parent"] = parents[k]
                row["group"] = k in containers or named_layers[k] == "group"
    return doc.validate()

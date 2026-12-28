"""Static SVG exchange. Expanded pressure remains editable as an outline.
Pixel-only leaf effects can be baked without flattening other layers.
"""

import base64, io, json, re
from collections import defaultdict
from xml.etree import ElementTree as E
from PIL import Image
from .brush import ribbons
from .render import dependencies_visible


def svg(doc, file, outline=True):
    root = E.Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        viewBox=f"0 0 {doc.width} {doc.height}",
        width=str(doc.width),
        height=str(doc.height),
    )
    defs = E.SubElement(root, "defs")
    objs = {o["id"]: o for o in doc.objects}
    children = defaultdict(list)
    items = defaultdict(list)
    for l in doc.layers:
        children[l["parent"]].append(l)
    for o in doc.objects:
        items[o["layer"]].append(o)

    def safe(key):
        return (
            key if re.fullmatch("[a-zA-Z0-9_.-]+", key) else "_id_" + key.encode().hex()
        )

    def transform(q):
        return "translate(%s %s) rotate(%s) scale(%s) matrix(%s)" % (
            q.get("x", 0),
            q.get("y", 0),
            q.get("angle", 0),
            q.get("scale", 1),
            " ".join(map(str, q.get("matrix", [1, 0, 0, 1, 0, 0]))),
        )

    def embed(g, im, attrs, w, h):
        buf = io.BytesIO()
        im.save(buf, "PNG", compress_level=3)
        E.SubElement(
            g,
            "image",
            **attrs,
            width=str(w),
            height=str(h),
            preserveAspectRatio="none",
            href="data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
        )

    def blur(attrs, amount, id):
        if amount > 0.07:
            fx = E.SubElement(
                defs,
                "filter",
                id="b" + id,
                x="-100%",
                y="-100%",
                width="300%",
                height="300%",
                **{"color-interpolation-filters": "sRGB"},
            )
            E.SubElement(fx, "feGaussianBlur", stdDeviation=str(amount))
            attrs["filter"] = "url(#b" + id + ")"

    def emit(g, o):
        k = o["kind"]
        id = "o" + safe(o["id"])
        attrs = dict(id=id, opacity=str(o.get("opacity", 1)), transform=transform(o))
        if not o.get("visible", True):
            attrs["display"] = "none"
        if o.get("clip"):
            ref = objs[o["clip"]]
            cid = "c" + id
            E.SubElement(
                E.SubElement(defs, "clipPath", id=cid, clipPathUnits="userSpaceOnUse"),
                "path",
                d=ref["d"],
                transform=transform(ref),
                **{"clip-rule": ref.get("fillRule", "nonzero")},
            )
            g = E.SubElement(g, "g", {"clip-path": "url(#" + cid + ")"})
        if k == "image":
            with Image.open(doc.asset(o["src"])) as im:
                embed(g, im, attrs, o.get("w", im.width), o.get("h", im.height))
            return
        color = o.get("color", "#000000")
        if grad := o.get("gradient"):
            rad = grad["kind"] == "radial"
            gg = E.SubElement(
                defs,
                "radialGradient" if rad else "linearGradient",
                id="g" + id,
                gradientUnits="userSpaceOnUse",
                **dict(
                    zip(
                        ("cx", "cy", "r") if rad else ("x1", "y1", "x2", "y2"),
                        map(str, grad["coords"]),
                    )
                ),
            )
            if "matrix" in grad:
                gg.set(
                    "gradientTransform",
                    "matrix(" + " ".join(map(str, grad["matrix"])) + ")",
                )
            for t, c, a in grad["stops"]:
                E.SubElement(
                    gg,
                    "stop",
                    {"offset": str(t), "stop-color": c, "stop-opacity": str(a)},
                )
            color = "url(#g" + id + ")"
        blur(attrs, o.get("edge", 0) + o.get("blur", 0), id)
        if k == "fill":
            E.SubElement(
                g,
                "path",
                **attrs,
                d=o["d"],
                fill=color,
                **{"fill-rule": o.get("fillRule", "nonzero")},
            )
            return
        if not o.get("gradient"):
            keys = "d color width brush pressure tilt speed grain flow wander rotation seed bristles cap taper wetness dryness edge".split()
            attrs["data-ic-stroke"] = json.dumps(
                {k: o[k] for k in keys if k in o}, separators=(",", ":")
            )
        if not outline:
            E.SubElement(
                g,
                "path",
                **attrs,
                d=o["d"],
                fill="none",
                stroke=color,
                **{
                    "stroke-width": str(o["width"]),
                    "stroke-linecap": o.get("cap", "round"),
                },
            )
        else:
            node = E.SubElement(g, "g", **attrs)
            for i, (xy, a, b) in enumerate(ribbons(o)):
                part = {
                    "fill-opacity": str(
                        a * o.get("flow", 1) * (1 - o.get("dryness", 0) * 0.66)
                    )
                }
                blur(
                    part, b + o["width"] * 0.08 * o.get("wetness", 0), id + "_" + str(i)
                )
                points = " ".join("%.3f,%.3f" % tuple(pt) for pt in xy)
                if i:
                    E.SubElement(node, "polygon", fill=color, points=points, **part)
                else:
                    E.SubElement(node, "path", fill=color, d="M" + points + "Z", **part)

    layer_map = {row["id"]: row for row in doc.layers}

    def group(l, parent):
        key = l["id"]
        id = "l" + safe(key)
        attrs = {
            "id": id,
            "aria-label": l["name"],
            "opacity": str(l["opacity"]),
            "data-ic-layer": "1",
            "data-ic-kind": "group" if l.get("group") or children[key] else "paint",
        }
        if not l.get("visible", True) or not dependencies_visible(l, layer_map):
            attrs["display"] = "none"
        if l["blend"] in ("erase", "mask", "add"):
            raise ValueError("This blend requires a rendered PNG")
        attrs["style"] = "isolation:isolate;mix-blend-mode:" + l["blend"].replace(
            "softlight", "soft-light"
        )
        g = E.SubElement(parent, "g", **attrs)
        E.SubElement(g, "title").text = l["name"]
        baked = (
            l.get("mask")
            or l.get("masks")
            or l.get("effects")
            or l.get("colorMatrix")
            or any(
                o["kind"] == "erase"
                or o.get("blend")
                or o.get("colorMatrix")
                or o.get("effects")
                or o.get("masks")
                for o in items[key]
            )
        )
        if baked:
            im = doc.render(only=key)
            # The raster is already in document space.
            inv = []
            a = l
            while a.get("parent"):
                a = doc.find(a["parent"])
                inv.append(a)
            if inv:
                import skia as sk
                from .render import xform

                plane = sk.Canvas(1, 1)
                for ancestor in reversed(inv):
                    xform(plane, ancestor)
                reverse = sk.Matrix()
                if not plane.getTotalMatrix().invert(reverse):
                    raise ValueError("Singular parent transform")
                v = reverse.get9()
                g.set(
                    "transform",
                    "matrix(" + " ".join(str(v[i]) for i in [0, 3, 1, 4, 2, 5]) + ")",
                )
            g.set("data-rasterized", "mask-or-filter")
            g.set("data-ic-kind", "paint")
            x, y, r, b = im.getbbox() or (0, 0, 1, 1)
            embed(g, im.crop((x, y, r, b)), {"x": str(x), "y": str(y)}, r - x, b - y)
            return
        g.set("transform", transform(l))
        b = {}
        blur(b, l.get("blur", 0), id)
        g.attrib.update(b)
        for o in items[key]:
            emit(g, o)
        for sub in children[key]:
            group(sub, g)

    for l in children[None]:
        group(l, root)
    E.ElementTree(root).write(file, encoding="utf-8", xml_declaration=True)

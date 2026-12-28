"""Read SVG geometry from a local archive without running any embedded shaders."""

from zipfile import ZipFile
from lxml import etree as et
import json, math, re
import numpy as np
from illustration_craft import Canvas
from pathlib import Path


def mat(s):
    a = np.eye(3)
    for op, z in re.findall(r"(\w+)\(([^)]*)\)", s or ""):
        x, *v = map(float, re.split(r"[ ,]+", z.strip()))
        b = np.eye(3)
        if op == "translate":
            b[:2, 2] = x, v[0] if v else 0
        elif op == "scale":
            b[0, 0] = x
            b[1, 1] = v[0] if v else x
        elif op == "rotate":
            u = math.radians(x)
            b[:2, :2] = [[math.cos(u), -math.sin(u)], [math.sin(u), math.cos(u)]]
            if v:
                b[:2, 2] = v - b[:2, :2] @ v
        elif op == "matrix":
            b[:2, :] = np.array([x] + v).reshape(3, 2).T
        else:
            raise ValueError(op)
        a = a @ b
    return a


def unpack(src):
    with ZipFile(src) as z:
        if z.getinfo("scene.svg").file_size > 100_000_000:
            raise ValueError("Too large")
        t = et.fromstring(
            z.read("scene.svg"), et.XMLParser(resolve_entities=False, no_network=True)
        )
        shaders = [p for p in z.namelist() if p.endswith(".wgsl")]
    c = Canvas(*map(int, t.get("viewBox").split()[-2:]))
    c.data["source"] = "reconstructed"
    grads = {}
    N = "{urn:nibelle:paint:2}"
    report = {
        "paths": 0,
        "pressure": 0,
        "clips": 0,
        "missingClips": [],
        "shadersNotExecuted": shaders,
        "effects": 0,
        "gradientTransforms": 0,
    }
    for q in t.xpath(
        '//*[local-name()="linearGradient" or local-name()="radialGradient"]'
    ):
        r = "radial" in q.tag
        grads[q.get("id")] = dict(
            kind="radial" if r else "linear",
            coords=[float(q.get(k, "0")) for k in ("cx", "cy", "r") if r]
            if r
            else [float(q.get(k, "0")) for k in ("x1", "y1", "x2", "y2")],
            stops=[
                [
                    float(s.get("offset")),
                    s.get("stop-color"),
                    float(s.get("stop-opacity", "1")),
                ]
                for s in q
            ],
        )
        if m := q.get("gradientTransform"):
            report["gradientTransforms"] += 1
            grads[q.get("id")]["matrix"] = mat(m)[:2, :].T.flatten().tolist()
    for material in t.xpath('//*[local-name()="material"]'):
        vals = {i.get("name"): i.get("value") for i in material}
        if "axis" in vals and "tone0" in vals:
            stops = [
                [float(x), vals["tone" + str(i)], 1]
                for i, x in enumerate(vals["start"].split())
                if "tone" + str(i) in vals
            ]
            if len(stops) > 1:
                grads[material.get("id")] = dict(
                    kind="linear",
                    coords=list(map(float, vals["axis"].split())),
                    stops=stops,
                )

    def visit(p, L, A, op, clip, labels, hidden=False):
        group_has_children = any(
            v.tag.endswith("}g") for v in p if isinstance(v.tag, str)
        )
        batch = None
        for q in p:
            if not isinstance(q.tag, str):
                continue
            kind = q.tag.split("}")[-1]
            if kind not in ("g", "path"):
                continue
            mid = q.get("id")
            B = A @ mat(q.get("transform"))
            a = op * float(q.get("opacity", "1"))
            ref = q.get(N + "clipTo", clip).lstrip("#")
            if q.get(N + "clipTo"):
                report["clips"] += 1
            if q.get(N + "effects"):
                report["effects"] += 1
            hide = (
                hidden
                or q.get("display") == "none"
                or q.get(N + "effects") == "#registration"
            )
            if kind == "g":
                has_groups = any(
                    v.tag.endswith("}g") for v in q if isinstance(v.tag, str)
                )
                child = c.layer(
                    q.get("aria-label") or mid,
                    L,
                    id=mid,
                    visible=not hide,
                    opacity=a,
                    group=has_groups,
                    blur=float(q.get(N + "edgeBlur", "0")),
                )
                visit(q, child, B, 1, ref, labels + [mid], False)
                batch = None
                continue
            if L is None:
                raise ValueError("Expected a layer")
            target = L
            if group_has_children:
                if batch is None:
                    batch = c.layer("局部笔迹", L, id="batch-" + mid)
                target = batch
            report["paths"] += 1
            args = dict(
                matrix=B[:2, :].T.flatten().tolist(),
                opacity=a,
                edge=float(q.get(N + "edgeBlur", "0")),
                visible=not hide,
                sourceGroups=labels,
                id=mid,
            )
            if ref:
                args["clip"] = ref
            d = q.get("d")
            col = q.get("fill", "#000000")
            material = q.get(N + "material", "").lstrip("#")
            if material in grads:
                col = "url(#" + material + ")"
            if col != "none":
                target.fill(
                    d, grads[col[5:-1]] if col.startswith("url(") else col, **args
                )
                args["id"] = mid + "-contour"
            if q.get("stroke", "none") != "none":
                if pressure := q.get(N + "pressure"):
                    args["pressure"] = [
                        [float(x) for x in pair.split(":")] for pair in pressure.split()
                    ]
                    report["pressure"] += 1
                col = q.get("stroke")
                if col.startswith("url("):
                    args["gradient"] = grads[col[5:-1]]
                    col = "#000000"
                target.stroke(d, col, float(q.get("stroke-width", "1")), **args)

    visit(t, None, np.eye(3), 1, "", [])
    ids = {q["id"] for q in c.objects}
    for o in c.objects:
        if o.get("clip") and o["clip"] not in ids:
            report["missingClips"].append(o.pop("clip"))
    report.update(
        gradients=len(grads),
        objects=len(c.objects),
        unsupported="WGSL, material bindings, group blur and exact nib rasterization. Nested groups and group opacity retained. Inherited transforms are baked into object matrices.",
    )
    c.data["warnings"] = [
        "路径研究版 · 保留原始曲线、分组和压力。专属材质及光照未执行，颜色请参照外观稿。"
    ]
    return c.validate(), report


if __name__ == "__main__":
    import sys

    d, r = unpack(sys.argv[1])
    dest = Path(sys.argv[2])
    d.save(dest)
    (dest / "migration.json").write_text(json.dumps(r, indent=2), "utf8")

"""Read-only character checks. Optional HTML contains raw layer images, including hidden layers."""

import argparse
import base64
import io
import json
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image


def edge_stats(alpha, box):
    x, y, r, b = box
    h, w = alpha.shape
    if not (0 <= x < r <= w and 0 <= y < b <= h):
        raise ValueError("Edge rectangle outside the image")
    pairs = []

    def crossing(line, level):
        j = int(np.argmax(line >= level))
        return j - 1 + (level - line[j - 1]) / (line[j] - line[j - 1])

    for col in alpha[y:b, x:r].T:
        peak = float(col.max())
        if not peak or col[0] or col[-1]:
            continue
        line = col.astype(float) / peak
        if np.count_nonzero(np.diff((line > 0).astype(int)) == 1) != 1:
            continue
        k = int(line.argmax())
        if np.any(np.diff(line[: k + 1]) < 0) or np.any(np.diff(line[k:]) > 0):
            continue
        pairs.append([crossing(v, 0.8) - crossing(v, 0.2) for v in (line, line[::-1])])
    if not pairs:
        raise ValueError("Need an isolated horizontal stroke with transparent padding")
    return {
        "samples": len(pairs),
        "upper_lower_20_80_px": np.median(pairs, axis=0).tolist(),
    }


def image_stats(im, axis=None, edge=None):
    w, h = im.size
    axis = w / 2 if axis is None else axis
    if not 0 < axis < w or not float(axis * 2).is_integer():
        raise ValueError("Axis must lie inside image on an integer or half pixel")
    offset = int(2 * axis) - w
    count = 0
    mass = np.zeros((2, w), dtype=float)
    # Work in strips so full-size transparent canvases do not require float RGBA copies.
    for y in range(0, h, 128):
        p = np.array(im.crop((0, y, w, min(y + 128, h))).convert("RGBA"))
        a = p[:, :, 3]
        p[a == 0] = 0
        mass[0] += a.sum(axis=0)
        mass[1] += (
            (255 - p[:, :, :3] @ np.array([0.299, 0.587, 0.114], np.float32)) * a
        ).sum(axis=0, dtype=float)
        q = np.zeros((len(p), w + abs(offset), 4), dtype=np.uint8)
        start = max(0, -offset)
        q[:, start : start + w] = p
        count += int(np.count_nonzero((q != q[:, ::-1]).any(axis=2)))
    if not mass[0].any():
        raise ValueError("Empty alpha cannot establish symmetry")
    centers = [
        float(np.average(np.arange(w) + 0.5, weights=m)) if m.sum() > 0 else None
        for m in mass
    ]
    info = {
        "axis": axis,
        "mirror_difference_px": count,
        "alpha_center_x": centers[0],
        "dark_center_x": centers[1],
    }
    if edge:
        info["edge"] = edge_stats(np.asarray(im.convert("RGBA").getchannel(3)), edge)
    return info


def inspect_psd(doc):
    rows = []
    shadows = []

    def walk(group, parents):
        for layer in reversed(list(group)):
            name = layer.name
            flags = []
            for tag, value in [
                ("mask", layer.has_mask()),
                ("vector_mask", layer.has_vector_mask()),
                ("clip", layer.clipping),
                ("effect", layer.has_effects()),
                ("hidden", not layer.is_visible()),
                ("fill", layer.fill_opacity != 255),
                ("opacity", layer.opacity != 255),
                ("empty_name", not name.strip()),
                ("non_pixel", not layer.is_group() and layer.kind != "pixel"),
                (
                    "blend",
                    layer.blend_mode.name
                    not in (
                        ("PASS_THROUGH", "NORMAL") if layer.is_group() else ("NORMAL",)
                    ),
                ),
            ]:
                if value:
                    flags.append(tag)
            row = {
                "index": len(rows) + 1,
                "path": [*parents, name],
                "kind": layer.kind,
                "group": layer.is_group(),
                "bbox": list(layer.bbox),
                "blend": layer.blend_mode.name,
                "opacity": layer.opacity,
                "review": flags,
            }
            rows.append(row)
            if name.startswith("投影_") and "→" in name:
                source, receiver = name[3:].split("→", 1)
                shadows.append(
                    {"index": row["index"], "source": source, "receiver": receiver}
                )
            if layer.is_group():
                walk(layer, row["path"])

    walk(doc, [])
    names = Counter(r["path"][-1] for r in rows if not r["group"])
    from PIL import ImageCms
    from psd_tools.constants import Resource

    checks = []
    profile = None
    raw = doc.image_resources.get_data(Resource.ICC_PROFILE)
    if raw:
        try:
            profile = ImageCms.getProfileDescription(
                ImageCms.ImageCmsProfile(io.BytesIO(raw))
            ).strip()
        except (OSError, ValueError, ImageCms.PyCMSError):
            checks.append("invalid_icc")
    if not profile or "srgb" not in profile.lower():
        checks.append("check_srgb")
    if any(
        key == Resource.WORKING_PATH or 2000 <= key <= 2998
        for key in doc.image_resources
    ):
        checks.append("paths")
    if doc.version != 1:
        checks.append("psb")
    if doc.color_mode.name != "RGB":
        checks.append("color_mode")
    if doc.depth != 8:
        checks.append("depth")
    if not names:
        checks.append("no_layers")
    for row in rows:
        if not row["group"] and names[row["path"][-1]] > 1:
            row["review"].append("duplicate")
    return {
        "size": doc.size,
        "profile": profile,
        "mode": doc.color_mode.name,
        "depth": doc.depth,
        "document_review": checks,
        "layers": sum(names.values()),
        "groups": len(rows) - sum(names.values()),
        "counts": dict(Counter(k for row in rows for k in row["review"])),
        "shadow_hints": shadows,
        "rows": rows,
    }


def saved_difference(doc, other):
    if (
        doc.size != other.size
        or doc.color_mode != other.color_mode
        or doc.depth != 8
        or other.depth != 8
    ):
        raise ValueError("Use aligned 8-bit PSDs of the same color mode")
    a, b = [d.topil(apply_icc=False) for d in (doc, other)]
    if a is None or b is None or a.mode != b.mode or a.mode not in ("RGB", "RGBA"):
        raise ValueError("Matching RGB or RGBA saved previews required")
    count = peak = 0
    for y in range(0, a.height, 128):
        box = (0, y, a.width, min(a.height, y + 128))
        delta = np.abs(
            np.asarray(a.crop(box), dtype=np.int16) - np.asarray(b.crop(box))
        )
        count += int(np.any(delta, axis=2).sum())
        peak = max(peak, int(delta.max()))
    return {"mode": a.mode, "changed": count, "max_delta": peak}


def write_view(doc, info, dest):
    if dest.suffix.lower() != ".html":
        raise ValueError("Viewer output must end in .html")

    def walk(g):
        for item in reversed(list(g)):
            yield item
            if item.is_group():
                yield from walk(item)

    parts = []
    for row, layer in zip(info["rows"], walk(doc), strict=True):
        if row["group"] or layer.kind != "pixel":
            continue
        img = layer.topil(apply_icc=False)
        if img is None:
            continue
        buf = io.BytesIO()
        img.convert("RGBA").save(buf, format="PNG", compress_level=2)
        parts.append(dict(**row, png=base64.b64encode(buf.getvalue()).decode("ascii")))
    if not parts:
        raise ValueError("Viewer requires pixel layers")
    payload = json.dumps({"size": doc.size, "parts": parts}, ensure_ascii=True).replace(
        "<", r"\u003c"
    )
    with dest.open("x", encoding="utf8") as fp:
        fp.write(VIEW.replace("%%DATA%%", payload))


VIEW = """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>部件独显与试移</title><style>
body{margin:2em auto;padding:0 1em;max-width:1100px;background:#f6f3ec;color:#25493f;font:16px/1.6 system-ui}
main{display:grid;grid-template-columns: minmax(240px,32%) auto;gap:22px}
select,input,button{font:inherit;max-width:100%;accent-color:#306552}select,input{width:100%;margin-bottom:12px}button{padding:4px 12px}canvas{width:100%;background:repeating-conic-gradient(#e2e0dc 0 25%,white 0 50%) 0 0/24px 24px}small{display:block;overflow-wrap:anywhere} @media(max-width:720px){main{display:block}}
</style><h2>部件独显与试移</h2><p>显示原始像素，包含隐藏层。忽略蒙版、剪贴、图层透明度与混合效果。位移按原画像素计算。</p>
<main><div><label>筛选移动层<input id="find" type="search"></label><label>移动层<select id="piece"></select></label>
<label>固定底层<select id="under"></select></label><label>水平偏移<input id="dx" type="range" min="-128" max="128" value="0"></label>
<label>垂直偏移<input id="dy" type="range" min="-128" max="128" value="0"></label><button id="zero">归位</button> <button id="bg">切换衬底</button><small id="detail"></small></div><canvas id="view" width="1200" height="960"></canvas></main>
<script>const data=%%DATA%%, $=id=>document.getElementById(id), parts=data.parts, c=$('view'), ctx=c.getContext('2d');
const opts=(id,q='')=>{let s=$(id);s.replaceChildren();if(id==='under')s.add(new Option('无',''));parts.forEach((p,i)=>{const n=p.index+'  '+p.path.join(' / ');if(n.toLowerCase().includes(q.toLowerCase()))s.add(new Option(n,i))})};
opts('piece');opts('under');let rev=0,back=0;
async function show(){const v=++rev,p=parts[$('piece').value],b=parts[$('under').value],x=+$('dx').value,y=+$('dy').value;
ctx.clearRect(0,0,c.width,c.height);if(!p){$('detail').textContent='没有匹配的部件';return}
$('detail').textContent=p.path.join(' / ')+' · '+x+', '+y+' px · '+p.review.join(', ');
const [l,t,r,d]=p.bbox, scale=Math.min(1200/(r-l+280),960/(d-t+280));
for(const [item,move] of [[b,false],[p,true]]){if(!item)continue;const img=new Image();img.src='data:image/png;base64,'+item.png;await img.decode();if(v!==rev)return;
const [left,top]=item.bbox;ctx.save();ctx.translate(600,480);ctx.scale(scale,scale);ctx.drawImage(img,left-(l+r)/2+(move?x:0),top-(t+d)/2+(move?y:0));ctx.restore()}}
$('find').oninput=()=>{opts('piece',$('find').value);show()};for(const id of ['dx','dy','piece','under'])$(id).oninput=show;
$('zero').onclick=()=>{$('dx').value=$('dy').value=0;show()};$('bg').onclick=()=>{c.style.background=['','#34383c','#fff'][++back%3]};show()</script></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for name in ("image", "psd"):
        p = sub.add_parser(name)
        p.add_argument("input", type=Path)
        p.add_argument("--strict", action="store_true")
        if name == "image":
            p.add_argument("--axis", type=float)
            p.add_argument("--edge", nargs=4, type=int)
        else:
            p.add_argument("--compare", type=Path)
            p.add_argument(
                "--viewer",
                type=Path,
                help="new local HTML including hidden pixel layers",
            )
            p.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    if args.mode == "image":
        with Image.open(args.input) as im:
            result = image_stats(im, args.axis, args.edge)
        fail = result["mirror_difference_px"]
    else:
        from psd_tools import PSDImage

        doc = PSDImage.open(args.input)
        result = inspect_psd(doc)
        fail = result["counts"] or result["document_review"]
        if args.compare:
            result["saved_preview"] = saved_difference(doc, PSDImage.open(args.compare))
            fail = fail or result["saved_preview"]["changed"]
        if args.viewer:
            write_view(doc, result, args.viewer)
        if args.summary:
            del result["rows"]
            result["shadow_hints"] = len(result["shadow_hints"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.strict and fail:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

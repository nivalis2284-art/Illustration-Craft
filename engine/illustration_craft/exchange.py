"""Layered raster exchange. Paint is kept separate from group opacity."""

from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from lxml import etree
from PIL import Image, ImageOps
from .document import Canvas, uid
from .render import MODES, dependencies_visible


def baked(l):
    return any(l.get(k) for k in ("mask", "blur", "colorMatrix", "effects", "masks"))


def leaves(doc):
    items = {q["layer"] for q in doc.objects}
    parents = {l.get("parent") for l in doc.layers}
    for l in doc.layers:
        if (l.get("group") or l["id"] in parents) and l["id"] in items:
            raise ValueError("Separate group paint into a child layer first")
        if l["blend"] not in (
            "normal",
            "multiply",
            "screen",
            "overlay",
            "darken",
            "lighten",
            "softlight",
        ):
            raise ValueError("Unsupported layered blend: " + l["blend"])
    return parents


def plate(doc, l):
    im = doc.render(only=l["id"])
    x, y, r, b = im.getbbox() or (0, 0, 1, 1)
    return im.crop((x, y, r, b)), x, y


def psd(doc, file):
    from psd_tools import PSDImage
    from psd_tools.constants import BlendMode
    from psd_tools.api.layers import Group, PixelLayer

    parents = leaves(doc)
    layer_map = {row["id"]: row for row in doc.layers}
    if max(doc.width, doc.height) > 30000:
        raise ValueError("PSD side exceeds 30000")
    out = PSDImage.new("RGBA", (doc.width, doc.height), color=(0, 0, 0, 0), depth=8)
    out._merged_alpha = True
    out._background_color = None
    count = 0

    def walk(k, parent):
        nonlocal count
        for l in doc.layers:
            if l.get("parent") != k:
                continue
            count += 1
            if (l.get("group") or l["id"] in parents) and not baked(l):
                layer = Group.new(parent, name=l["name"])
                walk(l["id"], layer)
            else:
                im, x, y = plate(doc, l)
                layer = PixelLayer.frompil(im, parent, name=l["name"], left=x, top=y)
            layer.name = l["name"]
            layer.visible = l.get("visible", True) and dependencies_visible(
                l, layer_map
            )
            layer.opacity = round(l.get("opacity", 1) * 255)
            layer.blend_mode = getattr(
                BlendMode,
                {"softlight": "SOFT_LIGHT"}.get(l["blend"], l["blend"].upper()),
            )

    walk(None, out)
    # Build the PSD composite section from the same engine, not a covering paint layer.
    # Limit conversions to one scan band at a time for large transparent pages.
    import numpy as np

    out._update_record()
    im = doc.render()
    planes = [bytearray() for _ in range(4)]
    for y in range(0, doc.height, 256):
        src = np.asarray(
            im.crop((0, y, doc.width, min(y + 256, doc.height))), np.uint16
        )
        white = 255 - ((255 - src[:, :, :3]) * src[:, :, 3:4] + 127) // 255
        for i in range(3):
            planes[i].extend(white[:, :, i].astype("uint8").tobytes())
        planes[3].extend(src[:, :, 3].astype("uint8").tobytes())
    out._record.image_data.set_data(list(map(bytes, planes)), out._record.header)
    with open(file, "wb") as stream:
        out._record.write(stream, encoding="macroman")
    again = PSDImage.open(file, encoding="macroman")
    if len(list(again.descendants())) != count:
        raise ValueError("PSD layer count mismatch")


def ora(doc, file):
    parents = leaves(doc)
    layer_map = {row["id"]: row for row in doc.layers}
    with ZipFile(file, "w") as z:
        z.writestr("mimetype", "image/openraster")
        root = ET.Element(
            "image",
            w=str(doc.width),
            h=str(doc.height),
            version="0.0.3",
            name="Illustration",
        )

        def write(name, img):
            buf = BytesIO()
            img.save(buf, format="PNG", compress_level=3)
            z.writestr(name, buf.getvalue())

        def walk(key, node):
            for i, l in reversed(list(enumerate(doc.layers))):
                if l["parent"] != key:
                    continue
                mode = {"normal": "src-over", "softlight": "soft-light"}.get(
                    l["blend"], l["blend"]
                )
                attrs = {
                    "composite-op": "svg:" + mode,
                    "name": l["name"],
                    "opacity": str(l["opacity"]),
                    "visibility": "visible"
                    if l["visible"] and dependencies_visible(l, layer_map)
                    else "hidden",
                }
                if (l.get("group") or l["id"] in parents) and not baked(l):
                    walk(
                        l["id"],
                        ET.SubElement(node, "stack", isolation="isolate", **attrs),
                    )
                else:
                    im, x, y = plate(doc, l)
                    name = f"data/{i:04}.png"
                    write(name, im)
                    ET.SubElement(node, "layer", src=name, x=str(x), y=str(y), **attrs)

        walk(None, ET.SubElement(root, "stack"))
        z.writestr(
            "stack.xml", ET.tostring(root, encoding="utf-8", xml_declaration=True)
        )
        merged = doc.render()
        write("mergedimage.png", merged)
        merged.thumbnail((256, 256), Image.Resampling.LANCZOS)
        write("Thumbnails/thumbnail.png", merged)


def read_bitmap(src, assets_root):
    root = Path(assets_root)
    (root / "assets").mkdir(exist_ok=True, parents=True)

    def new(w, h):
        d = Canvas(w, h).validate()
        d.root = root
        d.data.update(source="import", warnings=[])
        return d

    def add(l, im, x=0, y=0):
        rel = f"assets/{uid()}.png"
        im.convert("RGBA").save(root / rel, compress_level=3)
        l.image(rel, x=x, y=y, w=im.width, h=im.height)

    def blend(mode):
        name = {
            "src-over": "normal",
            "soft-light": "softlight",
            "soft_light": "softlight",
        }.get(mode, mode)
        if name not in MODES:
            warn = "不支持的混合模式改为正常 · " + mode
            if warn not in d.data["warnings"]:
                d.data["warnings"].append(warn)
            return "normal"
        return name

    ext = Path(src).suffix.lower()
    if ext == ".psd":
        from psd_tools import PSDImage

        obj = PSDImage.open(src, encoding="macroman")
        d = new(obj.width, obj.height)
        if obj.depth != 8 or obj.color_mode.name != "RGB":
            raise ValueError("请先转为 8 位 RGB PSD")

        def walk(g, parent):
            for v in g:
                opts = dict(
                    visible=v.visible,
                    opacity=v.opacity / 255,
                    blend=blend(v.blend_mode.name.lower()),
                )
                if v.is_group():
                    if v.has_mask():
                        raise ValueError("PSD 组蒙版请先在副本应用")
                    walk(v, d.group(v.name, parent, **opts))
                else:
                    if v.kind != "pixel" or v.clipping:
                        raise ValueError("请先在副本栅格化文字、调整、智能对象及剪贴")
                    im = v.topil()
                    if im is None:
                        continue
                    if v.has_mask():
                        from PIL import ImageChops

                        mask = v.mask
                        full = Image.new("L", im.size, mask.background_color)
                        full.paste(mask.topil(), (mask.left - v.left, mask.top - v.top))
                        im = im.convert("RGBA")
                        im.putalpha(ImageChops.multiply(im.getchannel("A"), full))
                    add(d.layer(v.name, parent, **opts), im, v.left, v.top)

        walk(obj, None)
        d.data["warnings"].append(
            "PSD 导入像素与分组，单层蒙版已应用。图层样式与颜色配置请对照原稿。"
        )
    elif ext == ".ora":
        with ZipFile(src) as z:
            if (
                z.getinfo("stack.xml").file_size > 4000000
                or sum(v.file_size for v in z.infolist()) > 800000000
            ):
                raise ValueError("ORA size")
            tree = etree.fromstring(
                z.read("stack.xml"),
                etree.XMLParser(resolve_entities=False, no_network=True),
            )
            d = new(int(tree.get("w")), int(tree.get("h")))

            def walk(g, parent):
                for v in reversed(list(g)):
                    if v.tag not in ["stack", "layer"]:
                        continue
                    opts = dict(
                        visible=v.get("visibility") != "hidden",
                        opacity=float(v.get("opacity", "1")),
                        blend=blend(v.get("composite-op", "src-over").split(":")[-1]),
                    )
                    if v.tag == "stack":
                        walk(v, d.group(v.get("name", "组"), parent, **opts))
                    else:
                        with Image.open(BytesIO(z.read(v.get("src")))) as im:
                            add(
                                d.layer(v.get("name", "层"), parent, **opts),
                                im,
                                int(v.get("x", 0)),
                                int(v.get("y", 0)),
                            )

            walk(tree.find("stack"), None)
    else:
        with Image.open(src) as im:
            if im.format not in ("PNG", "WEBP", "JPEG", "TIFF", "BMP"):
                raise ValueError("Unsupported bitmap")
            im = ImageOps.exif_transpose(im)
            d = new(*im.size)
            add(d.layer(Path(src).stem), im)
    if not d.objects:
        raise ValueError("No supported pixels")
    return d.validate()

"""Open documents with relative resources and independent scene order / action order."""

import copy, json, os, shutil, uuid, zipfile, math
from pathlib import Path
from collections import OrderedDict
from xml.etree import ElementTree as ET
from .brush import Brush, path, sk, PENS
import re, hashlib
from contextlib import contextmanager
from datetime import datetime, timezone
from io import BytesIO


def uid():
    return uuid.uuid4().hex[:16]


def gradient(xy, *colors):
    return dict(
        kind="linear" if len(xy) == 4 else "radial",
        coords=xy,
        stops=[[i / (len(colors) - 1), c, 1] for i, c in enumerate(colors)],
    )


def inside(root, name):
    if (
        not isinstance(name, str)
        or not name
        or name.startswith(("\\", "/"))
        or ":" in name
        or ".." in Path(name).parts
    ):
        raise ValueError("Expected relative resource")
    p = (root / name).resolve()
    if not p.is_relative_to(root.resolve()) or Path(name).is_absolute() or ":" in name:
        raise ValueError("External resource rejected")
    return p


class Layer:
    def __init__(self, doc, id):
        self.doc, self.id = doc, id

    def add(self, kind, **kw):
        d = self.doc
        obj = dict(
            id=uid(),
            layer=self.id,
            kind=kind,
            opacity=1,
            **{k: v for k, v in kw.items() if k not in ("opacity", "id")},
        )
        obj.update({k: v for k, v in kw.items() if k in ("opacity", "id")})
        d.objects.append(obj)
        duration = kw.get("duration")
        if duration is None:
            duration = 0.06
            if kind in ("stroke", "erase"):
                length = sk.PathMeasure(path(kw["d"]), False).getLength()
                duration = max(0.08, min(3, length / 500))
        d.actions.append(dict(id=obj["id"], op=kind, duration=duration, delay=0))
        return obj

    def fill(self, path, color, **kw):
        return self.add(
            "fill",
            d=path,
            **({"gradient": color} if isinstance(color, dict) else {"color": color}),
            **kw,
        )

    def stroke(self, path, color="#222222", width=2, brush="fine_ink", **kw):
        if "preset" in kw:
            preset = dict(self.doc.data["brushes"][kw.pop("preset")])
            brush = preset.pop("brush", brush)
            kw = {**copy.deepcopy(preset), **kw}
        return self.add(
            "stroke", d=path, color=color, width=width, brush=Brush(brush), **kw
        )

    def erase(self, d, width, **kw):
        return self.add(
            "erase",
            d=d,
            color="#000000",
            width=width,
            brush=kw.pop("brush", "fine_ink"),
            **kw,
        )

    def image(self, src, **kw):
        return self.add("image", src=str(src), **kw)

    def pixels(self, image, **kw):
        """Insert a PIL tile in layer coordinates. The caller retains its buffer."""
        return self.image(self.doc._store_pixels(image), **kw)

    def stitch(self, d, color, width, pitch, duty=0.52, phase=0, **kw):
        m = sk.PathMeasure(path(d), False)
        if (
            not math.isfinite(pitch)
            or pitch <= 0
            or not 0 < duty <= 1
            or m.getLength() / pitch > 100000
        ):
            raise ValueError("pitch or duty")
        pos = -(phase % pitch)
        out = []
        while pos < m.getLength():
            part = sk.Path()
            if m.getSegment(
                max(0, pos), min(m.getLength(), pos + pitch * duty), part, True
            ):
                commands = []
                for verb, pts in part:
                    n = {
                        sk.Path.kMove_Verb: 1,
                        sk.Path.kLine_Verb: 1,
                        sk.Path.kQuad_Verb: 2,
                        sk.Path.kCubic_Verb: 3,
                    }.get(verb)
                    if n:
                        commands.append(
                            {0: "M", 1: "L", 2: "Q", 4: "C"}[int(verb)]
                            + " ".join(f"{v.x():.5f} {v.y():.5f}" for v in pts[-n:])
                        )
                out.append(self.stroke("".join(commands), color, width, **kw))
            pos += pitch
        return out

    def shadow(self, obj, offset=(3, 5), color="#352338", blur=5, opacity=0.3, **kw):
        # The offset is expressed in the layer's frame, after the object's affine transform.
        props = {
            k: obj[k] for k in ("matrix", "angle", "scale", "fillRule") if k in obj
        }
        props.update(kw)
        return self.fill(
            obj["d"],
            color,
            x=obj.get("x", 0) + offset[0],
            y=obj.get("y", 0) + offset[1],
            edge=blur,
            opacity=opacity,
            **props,
        )

    def light(self, center, radius, color="#ffdda1", opacity=0.4, **kw):
        """A soft radial light in local coordinates. Use a screen layer or pass a clip ID."""
        x, y = map(float, center)
        r = float(radius)
        if not (math.isfinite(r) and r > 0):
            raise ValueError("Light radius")
        stops = [
            [0, color, 1],
            [0.23, color, 0.79],
            [0.58, color, 0.29],
            [0.84, color, 0.049],
            [1, color, 0],
        ]
        return self.add(
            "fill",
            d=f"M{x - r} {y - r}H{x + r}V{y + r}H{x - r}Z",
            gradient=dict(kind="radial", coords=[x, y, r], stops=stops),
            opacity=opacity,
            **kw,
        )

    def stripe(self, rail1, rail2, at, width, color, **kw):
        import numpy as np

        ms = [sk.PathMeasure(path(d), False) for d in (rail1, rail2)]
        a, b = [
            np.array(
                [
                    list(m.getPosTan(t * m.getLength())[0])
                    for t in np.linspace(0, 1, 128)
                ]
            )
            for m in ms
        ]
        rows = np.vstack((a + (b - a) * at, (a + (b - a) * (at + width))[::-1]))
        return self.fill(
            "M" + " L".join(f"{x:.4f} {y:.4f}" for x, y in rows) + " Z", color, **kw
        )


class Canvas:
    def __init__(self, width, height):
        self.data = dict(
            version=1,
            width=int(width),
            height=int(height),
            layers=[],
            objects=[],
            actions=[],
            animation=[],
            history=[],
        )
        self.root = Path.cwd()
        self.cache = OrderedDict()
        self._pending = {}

    def _store_pixels(self, image):
        if not 0 < image.width * image.height <= 130_000_000:
            raise ValueError("Tile size")
        stream = BytesIO()
        image.convert("RGBA").save(stream, "PNG", compress_level=3)
        data = stream.getvalue()
        name = "assets/" + hashlib.sha256(data).hexdigest() + ".png"
        self._pending[name] = data
        return name

    def asset(self, name):
        """Image.open-compatible source, including tiles not yet saved."""
        if name in self._pending:
            return BytesIO(self._pending[name])
        return inside(self.root, name)

    def patch(self, key, image, x=0, y=0, *, replace=False):
        """Paint or replace a rectangle in native bitmap pixels, before transforms."""
        from PIL import Image

        obj = self.find(key)
        if obj.get("kind") != "image":
            raise ValueError("Patch requires an image object")
        with Image.open(self.asset(obj["src"])) as original:
            if (
                min(x, y) < 0
                or x + image.width > original.width
                or y + image.height > original.height
            ):
                raise ValueError("Patch outside source")
            tile = original.convert("RGBA")
        if replace:
            tile.paste(image.convert("RGBA"), (x, y))
        else:
            tile.alpha_composite(image.convert("RGBA"), (x, y))
        self.edit(key, src=self._store_pixels(tile))

    def __getattr__(self, name):
        if name in ("width", "height", "objects", "actions", "layers", "animation"):
            return self.data[name]
        raise AttributeError(name)

    def layer(self, name, parent=None, **props):
        q = dict(
            id=uid(),
            name=name,
            parent=getattr(parent, "id", parent),
            visible=True,
            opacity=1,
            blend="normal",
        )
        q.update(props)
        self.layers.append(q)
        return Layer(self, q["id"])

    def group(self, name, parent=None, **props):
        return self.layer(name, parent, group=True, **props)

    def find(self, key):
        return next(i for i in self.layers + self.objects if i["id"] == key)

    def follow(self, key, source, gain=(1, 1), *, visibility=True):
        """Bind at the current canvas position. Gain is in canvas axes."""
        from .links import resolve

        _, positions = resolve(self)
        if key not in positions or source not in positions:
            raise ValueError("Use layer IDs")
        link = dict(
            source=source, origin=positions[source][:2, 2].tolist(), gain=list(gain)
        )
        refs = list(self.find(key).get("requires", []))
        if visibility and source not in refs:
            refs.append(source)
        self.edit(key, follow=link, requires=refs)

    def preset(self, name, **settings):
        from .effects import validate_effects

        validate_effects([settings], {l["id"] for l in self.layers}, {})
        self.data.setdefault("effectPresets", {})[name] = copy.deepcopy(settings)

    def brush(self, name, **settings):
        """Save a reusable preset. Each new stroke gets independent values."""
        Brush(settings.get("brush", "fine_ink"))
        self.data.setdefault("brushes", {})[name] = copy.deepcopy(settings)

    def _compute_pass(self, function, inputs, params):
        import inspect
        from PIL import Image

        code = inspect.getsource(function)
        inputs = list(inputs)
        if not inputs:
            raise ValueError("An input layer is required")
        snapshots = {k: self.render(only=k) for k in inputs}
        output = function(snapshots, **copy.deepcopy(params))
        if not isinstance(output, Image.Image) or output.size != (
            self.width,
            self.height,
        ):
            raise ValueError("Custom output must match the canvas")
        meta = dict(
            source=code,
            inputs=list(inputs),
            parameters=copy.deepcopy(params),
            entry=function.__name__,
        )
        return output, meta

    def custom_pass(self, name, function, inputs, params, parent=None, **kw):
        """Explicit trusted Python call. Loaded documents only contain data."""
        if parent is not None:
            raise ValueError("Custom passes use canvas coordinates")
        output, meta = self._compute_pass(function, inputs, params)
        layer = self.layer(name, recipe=meta, **kw)
        layer.pixels(output)
        return layer

    def refresh_pass(self, key, function, **changes):
        """Re-render from the named inputs using an explicitly supplied callable."""
        row = self.find(key)
        recipe = row["recipe"]
        objects = [o for o in self.objects if o["layer"] == key]
        if len(objects) != 1 or objects[0]["kind"] != "image":
            raise ValueError("Expected one custom output tile")
        self._check_edit(row, {"recipe"})
        output, meta = self._compute_pass(
            function, recipe["inputs"], {**recipe["parameters"], **changes}
        )
        self.edit(objects[0]["id"], src=self._store_pixels(output))
        self.edit(key, recipe=meta)

    def replace_pixels(self, key, image):
        """Copy on write. Other objects sharing this bitmap keep the old resource."""
        if self.find(key).get("kind") != "image":
            raise ValueError("Expected a bitmap")
        self.edit(key, src=self._store_pixels(image))

    def _check_edit(self, q, fields):
        cursor = q
        while cursor:
            if cursor.get("locked") and not (cursor is q and set(fields) == {"locked"}):
                raise ValueError("Locked")
            key = cursor.get("layer") or cursor.get("parent")
            cursor = self.find(key) if key else None
        if "id" in fields:
            raise ValueError("Immutable id")

    def edit(self, key, **changes):
        q = self.find(key)
        self._check_edit(q, changes)
        old = copy.deepcopy(q)
        q.update(changes)
        try:
            self.validate()
        except Exception:
            q.clear()
            q.update(old)
            raise
        self.data["history"].append(old)

    def restore(self, key):
        h = self.data["history"]
        i = max(i for i, q in enumerate(h) if q["id"] == key)
        q = self.find(key)
        old = h[i]
        # A later reparent can make an otherwise valid historical edit cyclic.
        self._check_edit(
            q, {k for k in q.keys() | old.keys() if q.get(k) != old.get(k)}
        )
        current = dict(q)
        q.clear()
        q.update(old)
        try:
            self.validate()
        except Exception:
            q.clear()
            q.update(current)
            raise
        h.pop(i)

    def validate(self):
        if (
            not 0 < self.width <= 32000
            or not 0 < self.height <= 32000
            or self.width * self.height > 130_000_000
        ):
            raise ValueError("Canvas size")
        ids = {l["id"]: l for l in self.layers}
        obs = {q["id"]: q for q in self.objects}
        if len(ids.keys() | obs.keys()) != len(self.layers) + len(self.objects):
            raise ValueError("Duplicate ID")
        from .render import MODES

        for k in ids.keys() | obs.keys():
            if not isinstance(k, str) or not k or len(k) > 256:
                raise ValueError("Invalid ID")
        for q in self.layers + self.objects:
            if "colorMatrix" in q and (
                len(q["colorMatrix"]) != 20
                or not all(math.isfinite(v) for v in q["colorMatrix"])
            ):
                raise ValueError("Color matrix")
            if (
                q.get("blend", "normal") not in MODES
                or not 0 <= q.get("opacity", 1) <= 1
            ):
                raise ValueError("Blend/opacity")
            if not 0 <= q.get("blur", 0) <= 512 or not 0 <= q.get("edge", 0) <= 512:
                raise ValueError("Blur")
            if "matrix" in q and (
                len(q["matrix"]) != 6 or not all(math.isfinite(z) for z in q["matrix"])
            ):
                raise ValueError("Matrix")
            for k in ("x", "y", "angle", "scale", "w", "h", "width"):
                if k in q and not math.isfinite(q[k]):
                    raise ValueError(k)
        for q in self.objects:
            if q["kind"] not in ("fill", "stroke", "erase", "image"):
                raise ValueError("Unknown item")
            if q["kind"] == "image":
                if not q.get("src"):
                    raise ValueError("Image source missing")
            elif not isinstance(q.get("d"), str):
                raise ValueError("Missing geometry")
            if q["kind"] in ("stroke", "erase"):
                if (
                    q.get("brush", "fine_ink") not in PENS
                    or not 0 < q["width"] <= 32000
                ):
                    raise ValueError("Brush")
                if "pressure" in q and isinstance(q["pressure"], (list, tuple)):
                    v = q["pressure"]
                    if not v:
                        raise ValueError("Pressure")
                    if isinstance(v[0], (list, tuple)) and (
                        any(len(r) != 2 or not 0 <= r[0] <= 1 for r in v)
                        or any(a[0] >= b[0] for a, b in zip(v, v[1:]))
                    ):
                        raise ValueError("Pressure positions")
            if q.get("src") and Path(q["src"]).suffix.lower() not in (
                ".png",
                ".jpeg",
                ".jpg",
                ".webp",
                ".tif",
                ".tiff",
                ".bmp",
            ):
                raise ValueError("Image type")
        graph = {k: [] for k in ids}
        for k, l in ids.items():
            if l.get("parent") and l["parent"] not in ids:
                raise ValueError("Parent missing")
            if any(ref not in ids or ref == k for ref in l.get("requires", [])):
                raise ValueError("Invalid visibility dependency")
            if l.get("mask") and l["mask"] not in ids:
                raise ValueError("Mask missing")
            if l.get("parent"):
                graph[l["parent"]].append(k)
            if l.get("mask"):
                graph[k].append(l["mask"])
        from .links import validate as validate_links

        validate_links(self, ids, graph)
        done = set()

        def visit(k, seen):
            if k in seen:
                raise ValueError("Dependency cycle")
            if k in done:
                return
            for j in graph[k]:
                visit(j, seen | {k})
            done.add(k)

        for k in ids:
            visit(k, set())
        for q in self.objects:
            if q["layer"] not in ids:
                raise ValueError("Missing layer")
            if q.get("clip") and "d" not in obs.get(q["clip"], {}):
                raise ValueError("Missing clip")
            if q.get("src"):
                inside(self.root, q["src"])
        for a in self.actions:
            if (
                a["id"] not in obs
                or not math.isfinite(a["duration"])
                or a["duration"] < 0
            ):
                raise ValueError("Invalid timeline")
        return self

    def style(self, name, effects=None):
        """Define a whole-canvas look, or select an already defined one."""
        bank = self.data.setdefault("styles", {})
        if effects is not None:
            from .effects import validate_effects

            validate_effects(
                effects,
                {l["id"] for l in self.layers},
                self.data.get("effectPresets", {}),
            )
            bank[name] = copy.deepcopy(effects)
        else:
            old = self.data.get("effects", [])
            self.data["effects"] = copy.deepcopy(bank[name])
            try:
                self.validate()
            except Exception:
                self.data["effects"] = old
                raise

    @classmethod
    @contextmanager
    def session(cls, folder, *, revision=None, note=None, actor="AI", branch=None):
        """One actual batch, one autosave when changed. Never commit on error."""
        d = cls.open(folder, revision)
        before = copy.deepcopy(d.data)
        yield d
        if d.data != before:
            d.save(folder, note=note, actor=actor, branch=branch)

    @classmethod
    def recover(cls, folder, revision, *, actor="user", branch=None):
        d = cls.open(folder, revision)
        return d.save(
            folder,
            actor=actor,
            branch=branch or "restore-" + uid()[:8],
            note="恢复版本 " + revision,
        )

    def save(self, folder, *, note=None, actor="unknown", branch=None):
        root = Path(folder).resolve()
        root.mkdir(exist_ok=True, parents=True)
        # Lock for the duration of publication. The OS releases it on process exit.
        with inside(root, ".write-lock").open("a+b") as lock:
            lock.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            current = inside(root, "project.json")
            pointer = json.loads(current.read_text("utf8")) if current.exists() else {}
            head = pointer.get("revision")
            if root == self.root.resolve():
                expected = getattr(self, "_head", self.data.get("revision"))
                if head != expected:
                    raise ValueError(
                        "Newer version on disk. Reopen or save to a different folder"
                    )
            elif head:
                raise FileExistsError("Use a new project directory")
            if (
                not isinstance(actor, str)
                or not actor
                or (
                    branch is not None
                    and (not isinstance(branch, str) or not branch.strip())
                )
            ):
                raise ValueError("Expected author and branch names")
            if actor != "user" and any(a.get("protect") for a in pointer.get("annotations", [])):
                from .collaboration import protect

                protect(Canvas.open(root, head), self)
            if branch is None and head and self.data.get("revision") != head:
                branch = "fork-" + uid()[:8]
            return self._save(root, note, actor, branch, head)

    def _save(self, folder, note, actor, branch, head):
        root = Path(folder).resolve()
        self.validate()
        if self.root.resolve() != root and (root / "project.json").exists():
            raise FileExistsError("Use a new project directory")
        # Imported and new resources are contained in assets. Never copy over an earlier revision.
        history = [dict(q) for q in self.data["history"]]
        prior = [
            q
            for q in history
            if q.get("kind") == "image"
            and q.get("src")
            and (q["src"] in self._pending or inside(self.root, q["src"]).is_file())
        ]
        # Stage changed paths until the new head is published. A missing file
        # later in the list must not corrupt the in-memory source references.
        objects = [dict(q) for q in self.objects]
        for o in objects + prior:
            if o.get("src"):
                if o["src"] in self._pending:
                    target = inside(root, o["src"])
                    target.parent.mkdir(exist_ok=True, parents=True)
                    content = self._pending[o["src"]]
                    if target.exists():
                        if target.read_bytes() != content:
                            raise FileExistsError(target)
                    else:
                        with target.open("xb") as f:
                            f.write(content)
                    continue
                src = inside(self.root, o["src"])
                if not src.is_file():
                    raise FileNotFoundError(o["src"])
                if not o["src"].replace(chr(92), "/").startswith("assets/"):
                    with src.open("rb") as f:
                        digest = hashlib.file_digest(f, "sha256").hexdigest()
                    dest = "assets/" + digest + src.suffix.lower()
                    target = inside(root, dest)
                    target.parent.mkdir(exist_ok=True, parents=True)
                    if target != src:
                        if target.exists() and target.read_bytes() != src.read_bytes():
                            raise FileExistsError(target)
                        if not target.exists():
                            shutil.copyfile(src, target)
                    o["src"] = dest
                elif root != self.root.resolve():
                    target = inside(root, o["src"])
                    target.parent.mkdir(exist_ok=True, parents=True)
                    if target.exists() and target.read_bytes() != src.read_bytes():
                        raise FileExistsError(target)
                    if not target.exists():
                        shutil.copyfile(src, target)
        rev = uid()
        base = inside(root, "scene/" + rev)
        base.mkdir(parents=True)
        svg = ET.Element(
            "svg",
            xmlns="http://www.w3.org/2000/svg",
            viewBox=f"0 0 {self.width} {self.height}",
        )
        for o in self.objects:
            if "d" in o:
                ET.SubElement(svg, "path", id=o["id"], d=o["d"])
        ET.ElementTree(svg).write(base / "paths.svg", encoding="utf-8")

        def put(p, v):
            p.write_text(
                json.dumps(
                    v, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                ),
                "utf8",
            )

        for k in ("layers", "objects", "actions", "animation", "history"):
            a = self.data[k]
            if k == "objects":
                a = [{n: v for n, v in o.items() if n != "d"} for o in objects]
            if k == "history":
                a = history
            put(base / (k + ".json"), a)
        # Store view state per revision; project.json is only an atomic pointer.
        meta = dict(
            version=1,
            width=self.width,
            height=self.height,
            revision=rev,
            source=self.data.get("source", "drawing"),
            savedAt=datetime.now(timezone.utc).isoformat(),
            parentRevision=self.data.get("revision")
            if root == self.root.resolve()
            else None,
            changeNote=note,
            author=actor,
            branch=branch or self.data.get("branch", "main"),
            previousHead=head,
        )
        for key in (
            "effects",
            "masks",
            "effectPresets",
            "brushes",
            "styles",
            "presets",
            "title",
            "annotations",
            "warnings",
            "views",
            "notes",
            "bookmarks",
            "provenance",
        ):
            if key in self.data:
                meta[key] = self.data[key]
        put(base / "manifest.json", meta)
        temp = root / (rev + ".tmp")
        put(temp, meta)
        os.replace(temp, root / "project.json")
        for obj, staged in zip(self.objects, objects):
            if "src" in staged:
                obj["src"] = staged["src"]
        self.data["history"] = history
        self.root = root
        self._head = rev
        self.data.update(meta)
        self._pending.clear()
        return self

    @classmethod
    def open(cls, folder, revision=None):
        root = Path(folder).resolve()

        def load(p):
            return json.loads(inside(root, p).read_text("utf8"))

        meta = load("project.json")
        head = meta["revision"]
        if revision:
            if not re.fullmatch("[0-9a-f]{16}", revision):
                raise ValueError("revision")
            meta = load(f"scene/{revision}/manifest.json")
            if meta["revision"] != revision:
                raise ValueError("Revision mismatch")
        if not re.fullmatch("[0-9a-f]{16}", meta["revision"]):
            raise ValueError("revision")
        if meta["version"] != 1:
            raise ValueError("Unsupported version")
        c = cls(meta["width"], meta["height"])
        c.root = root
        c._head = head
        c.data.update(meta)
        pre = "scene/" + meta["revision"] + "/"
        for k in ("layers", "objects", "actions", "animation", "history"):
            c.data[k] = load(pre + k + ".json")
        from lxml import etree

        t = etree.parse(
            str(inside(root, pre + "paths.svg")),
            etree.XMLParser(resolve_entities=False, no_network=True),
        )
        geom = {p.get("id"): p.get("d") for p in t.getroot()}
        for o in c.objects:
            if o["id"] in geom:
                o["d"] = geom[o["id"]]
        return c.validate()

    def pack(self, file):
        if not self.data.get("revision"):
            raise ValueError("Save the project before packing")
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as z:
            for p in self.root.rglob("*"):
                if (
                    p.is_file()
                    and p.resolve() != Path(file).resolve()
                    and not p.is_symlink()
                ):
                    rel = p.relative_to(self.root).as_posix()
                    if rel.startswith(("scene/", "assets/")) or rel == "project.json":
                        z.write(inside(self.root, rel), rel)

    def render(self, **kw):
        from .render import render

        return render(self, **kw)

    def export(self, file, **kw):
        from .export import export

        return export(self, Path(file), **kw)

"""Loopback-only collaborative art studio with versioned local storage."""

import argparse, copy, hashlib, io, json, re, secrets, shutil, sys, tempfile, time, traceback, webbrowser, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import RLock
from urllib.parse import unquote, urlsplit
from collections import OrderedDict
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "engine"))
from illustration_craft import Canvas
from illustration_craft.document import inside, uid
from illustration_craft.exchange import read_bitmap
from illustration_craft.svg_input import read_svg
from illustration_craft.render import MODES, dependencies_visible


def clean(name):
    s = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", str(name)).strip(". ")[:70].rstrip(". ")
    return (
        "_" + s
        if not s
        or s.split(".")[0].upper()
        in {
            "CON",
            "PRN",
            "AUX",
            "NUL",
            *(f"{k}{i}" for k in ["COM", "LPT"] for i in range(10)),
        }
        else s
    )


def key(p):
    return hashlib.sha256(str(p).encode()).hexdigest()[:20]


def fresh(where, title):
    p = where / clean(title)
    while p.exists():
        p = where / (clean(title) + " " + uid()[:5])
    return p


def pack_import(src, path):
    with zipfile.ZipFile(src) as z:
        if len(z.filelist) > 10000 or sum(f.file_size for f in z.filelist) > 1024**3:
            raise ValueError("压缩包过大")
        for f in z.filelist:
            if f.is_dir():
                continue
            normalized = f.filename.replace("\\", "/")
            if not re.fullmatch(
                r"(project\.json|assets/.+\.(png|jpg|jpeg|webp|bmp|tiff?)|scene/[a-f0-9]{16}/(paths\.svg|[a-zA-Z]+\.json))",
                normalized,
                re.I,
            ):
                raise ValueError("仅接受画室导出的工程包")
            dest = inside(path, normalized)
            dest.parent.mkdir(exist_ok=True, parents=True)
            with z.open(f) as a, dest.open("xb") as b:
                shutil.copyfileobj(a, b)
    d = Canvas.open(path)
    check_resources(d)
    return d


def check_resources(doc):
    for o in doc.objects:
        if o.get("src") and not o["src"].replace("\\", "/").startswith("assets/"):
            raise ValueError("图片必须位于 assets")
    return doc


def versions(p):
    return [
        f.parent.name
        for f in sorted(
            (p / "scene").glob("*/manifest.json"),
            key=lambda f: f.stat().st_mtime_ns,
            reverse=True,
        )
    ]


def public(d):
    return {
        k: v
        for k, v in d.data.items()
        if k
        in [
            "width",
            "height",
            "title",
            "views",
            "presets",
            "annotations",
            "bookmarks",
            "warnings",
            "revision",
            "layers",
            "source",
        ]
    }


def changed(doc, state):
    if not state:
        return doc
    # Only user-editable presentation properties cross the browser boundary.
    d = copy.copy(doc)
    d.data = dict(doc.data)
    # Canvas uses __getattr__; make sure each operation has a private layer tree.
    layers = {l["id"]: l for l in doc.layers}
    rows = []
    for l in state["layers"]:
        old = layers.get(l["id"])
        if old is None:
            if not re.fullmatch("new_[a-f0-9]{8,40}", l["id"]):
                raise ValueError("未知图层")
            old = {"id": l["id"], "group": True}
        row = dict(old)
        if l.get("studioTone") != old.get("studioTone"):
            tone = l.get("studioTone")
            if not isinstance(tone, dict) or set(tone) != {"exposure","temperature","saturation"}:
                raise ValueError("调色参数无效")
            if any(type(n) not in (int,float) or not -1 <= n <= 1 for n in tone.values()):
                raise ValueError("调色参数超限")
            effects = list(row.get("effects", []))
            if old.get("studioTone") and any(old["studioTone"].values()):
                if not effects or effects[-1] != dict(type="grade",**old["studioTone"]):
                    raise ValueError("该层效果顺序已变，请先核对调色")
                effects.pop()
            if any(tone.values()):
                effects.append(dict(type="grade",**tone))
            row.update(effects=effects, studioTone=tone)
        if not isinstance(l.get("name"), str) or not 1 <= len(l["name"]) <= 180:
            raise ValueError("图层名应为 1 至 180 字")
        for a in ("name", "visible", "opacity", "locked", "blend", "parent"):
            if a in l and (a not in row or row[a] != l[a]):
                row[a] = l[a]
        if row["blend"] not in MODES:
            raise ValueError("不支持的混合模式")
        rows.append(row)
    if not layers.keys() <= {q["id"] for q in rows}:
        raise ValueError("请先重新打开工程")
    d.data["layers"] = rows
    for field in ["annotations", "presets", "bookmarks"]:
        if field in state:
            d.data[field] = state[field]
    d.validate()
    ids = {v["id"]: v for v in d.layers}
    if any(
        v.get("parent")
        and not ids[v["parent"]].get("group")
        and not any(i.get("parent") == v["parent"] for i in doc.layers)
        for v in d.layers
    ):
        raise ValueError("目标必须为分组")
    return d


class Library:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.exports = inside(self.root, "导出")
        self.exports.mkdir(exist_ok=True)
        self.cache = OrderedDict()
        self.paths = {}
        self.downloads = {}
        self.token = secrets.token_urlsafe(28)
        self.lock = RLock()
        self.list()

    def list(self):
        paths = []
        for folder in sorted(self.root.iterdir()):
            if (
                folder.is_dir()
                and folder != self.exports
                and not folder.name.startswith(".")
                and not folder.is_symlink()
            ):
                if (folder / "project.json").is_file():
                    paths.append(folder)
                elif folder.name == "路径版":
                    paths += sorted(p.parent for p in folder.glob("*/project.json"))
        self.paths = {key(p): p for p in paths if p.resolve().is_relative_to(self.root)}
        rows = []
        for id, p in self.paths.items():
            try:
                raw = json.loads(inside(p, "project.json").read_text("utf8"))
                rows.append(
                    dict(
                        id=id,
                        title=p.name,
                        width=raw["width"],
                        height=raw["height"],
                        path=p.parent != self.root,
                        revision=raw["revision"],
                    )
                )
            except Exception:
                continue
        return rows

    def doc(self, k, rev=None):
        path = self.paths[k]
        stamp = (
            rev
            or json.loads(inside(path, "project.json").read_text("utf8"))["revision"]
        )
        if (k, stamp) not in self.cache:
            # Pin the version we indexed, even if an external writer advances the pointer.
            self.cache[k, stamp] = check_resources(Canvas.open(path, stamp))
            while len(self.cache) > 4:
                self.cache.popitem(last=False)
        self.cache.move_to_end((k, stamp))
        return self.cache[k, stamp]

    def import_file(self, file, name):
        ext = Path(name).suffix.lower()
        p = fresh(self.root, Path(name).stem)
        if ext not in (
            ".psd",
            ".ora",
            ".svg",
            ".png",
            ".webp",
            ".jpeg",
            ".jpg",
            ".tif",
            ".tiff",
            ".bmp",
            ".zip",
        ):
            raise ValueError("未知文件类型")
        with tempfile.TemporaryDirectory(dir=self.root, prefix=".staging-") as tmp:
            folder = Path(tmp) / "project"
            folder.mkdir()
            if ext == ".zip":
                d = pack_import(file, folder)
            else:
                d = (read_svg if ext == ".svg" else read_bitmap)(file, folder)
                d.data["title"] = p.name
                d.save(folder)
            check_resources(d).render(
                scale=min(1, 480 / max(d.width, d.height)), cache=False
            )
            folder.rename(p)
        return key(p)

    def state(self, k, rev=None):
        p = self.paths[k]
        d = self.doc(k, rev)
        meta = copy.deepcopy(public(d))
        meta.update(
            title=p.name, id=k, versions=versions(p),
            head=self.doc(k).data["revision"] if rev else d.data["revision"]
        )
        info={}
        for version in meta["versions"]:
            if not re.fullmatch("[0-9a-f]{16}",version):continue
            manifest=inside(p,f"scene/{version}/manifest.json")
            try:
                saved=json.loads(manifest.read_text("utf8"))
                info[version]={key:saved.get(key) for key in ("branch","changeNote","author","savedAt","parentRevision")}
            except (OSError,ValueError):
                continue
        meta["versionInfo"]=info
        meta["versions"].sort(key=lambda v:info.get(v,{}).get("savedAt") or "",reverse=True)
        return meta

    def preview(self, d, opt):
        limit = 32000 if not opt.get("thumb") else 300
        side = max(32, min(limit, int(opt.get("size", 2000))))
        scale = min(1, side / max(d.width, d.height))
        scale = max(scale, 1 / min(d.width, d.height))
        # Cache exact full-size proofs for complex, vector-only scenes. The key
        # includes geometry, masks, display properties and the renderer itself.
        proof = None
        if (
            scale == 1
            and not opt.get("only")
            and not opt.get("thumb")
            and len(d.objects) > 2000
            and all("src" not in q for q in d.objects)
        ):
            h = hashlib.sha256()
            for n in ["brush", "document", "render", "effects", "links"]:
                h.update(
                    (
                        HERE.parent / "engine" / "illustration_craft" / (n + ".py")
                    ).read_bytes()
                )
            h.update(
                json.dumps(
                    [d.width, d.height, d.layers, d.objects,
                     d.data.get("effects"), d.data.get("masks"),
                     d.data.get("effectPresets")],
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
            )
            cache = inside(self.root, ".proofs")
            cache.mkdir(exist_ok=True)
            proof = inside(cache, h.hexdigest() + ".png")
            if proof.is_file() and proof.stat().st_size < 160 * 1024**2:
                return "image/png", proof.read_bytes()
        if (
            opt.get("draft")
            and len(d.objects) > 2000
            and max(d.width, d.height) > 1500
            and not opt.get("thumb")
        ):
            # Never cache a draft as an original-size proof.
            proof = None
            scale = min(scale, 1500 / max(d.width, d.height))
        im = d.render(scale=scale, only=opt.get("only"))
        if opt.get("thumb"):
            box = im.getbbox()
            if box:
                im = im.crop(box)
        buf = io.BytesIO()
        if opt.get("thumb"):
            im.save(buf, "WEBP", quality=84, method=2)
        else:
            im.save(buf, "PNG", compress_level=1)
        if proof is not None:
            try:
                part = proof.with_suffix("." + uid() + ".tmp")
                part.write_bytes(buf.getvalue())
                part.replace(proof)
                # Only discard our own old generated PNGs; never touch project assets.
                generated = sorted(
                    (
                        p
                        for p in cache.glob("*.png")
                        if re.fullmatch("[a-f0-9]{64}", p.stem) and not p.is_symlink()
                    ),
                    key=lambda f: f.stat().st_mtime,
                )
                for p in generated[:-12]:
                    p.unlink()
            except OSError:
                pass
        return ("image/webp" if opt.get("thumb") else "image/png"), buf.getvalue()

    def downloadable(self, p):
        tok = secrets.token_urlsafe(20)
        self.downloads[tok] = p
        return dict(name=p.name, link="file/" + tok, size=p.stat().st_size, path=str(p))

    def write(self, d, opt, folder, name):
        fmt = opt["format"]
        kwargs = {}
        if fmt not in ("png", "jpg", "webp", "psd", "ora", "svg", "zip", "json"):
            raise ValueError("不支持的格式")
        dest = folder / (clean(name) + "." + fmt)
        if dest.exists():
            dest = dest.with_stem(dest.stem + " " + uid()[:4])
        if fmt == "json":
            obj = {
                "project": name,
                "revision": d.data["revision"],
                "coordinates": "canvas pixels / upper left",
                "width": d.width,
                "height": d.height,
                "annotations": d.data.get("annotations", []),
                "layers": [
                    {
                        k: l.get(k)
                        for k in ("id", "name", "visible", "opacity", "parent")
                    }
                    for l in d.layers
                ],
            }
            dest.write_text(json.dumps(obj, ensure_ascii=False, indent=2), "utf8")
        elif fmt == "zip":
            with tempfile.TemporaryDirectory() as tmp:
                cp = copy.copy(d)
                cp.data = dict(d.data, objects=copy.deepcopy(d.objects))
                cp.save(tmp)
                cp.pack(dest)
        else:
            if fmt in ("png", "jpg", "webp"):
                area = opt.get("region") or [0, 0, d.width, d.height]
                if len(area) != 4 or area[2] <= 0 or area[3] <= 0:
                    raise ValueError("裁切范围无效")
                scale = float(opt.get("width") or area[2]) / area[2]
                ss = int(opt.get("ss", 1))
                if (
                    not 0 < scale <= 128
                    or ss not in (1, 2, 3)
                    or area[2] * area[3] * (scale * ss) ** 2 > 90000000
                ):
                    raise ValueError("请降低尺寸或采样倍数")
                kwargs.update(
                    scale=scale,
                    supersample=ss,
                    region=area,
                    background=opt.get("bg"),
                    only=opt.get("only"),
                    quality=int(opt.get("quality", 95)),
                )
            elif fmt == "svg":
                kwargs["outline"] = opt.get("outline", True)
            d.export(dest, **kwargs)
            if fmt in ("png", "jpg", "webp"):
                with Image.open(dest) as im:
                    im.verify()
        return dest

    def command(self, op, opt):
        if op == "list":
            return self.list()
        k = opt["id"]
        rev = opt.get("rev")
        if op == "open":
            return self.state(k, rev)
        if op == "head":
            pointer = json.loads(inside(self.paths[k], "project.json").read_text("utf8"))
            return {"revision": pointer["revision"]}
        source = self.doc(k, rev)
        doc = changed(source, opt.get("state"))
        if op == "render":
            return self.preview(doc, opt)
        if op == "marks":
            from illustration_craft.review import hits

            x,y,w,h = opt["region"]
            if not all(type(n) is int for n in (x,y,w,h)) or not (
                x>=0 and y>=0 and w>0 and h>0 and x+w<=doc.width and y+h<=doc.height
            ):
                raise ValueError("请在画面内选择区域")
            found = hits(doc,x+w//2,y+h//2,min(128,(max(w,h)-1)//2),opt.get("only"))
            return {"candidates":found, "revision":rev}
        if op == "pick":
            x, y = int(opt["x"]), int(opt["y"])
            found = []
            if len(doc.layers) > 500:
                raise ValueError("大型路径稿请使用图层搜索")
            if not (0 <= x < doc.width and 0 <= y < doc.height):
                return []
            from collections import defaultdict

            children = defaultdict(list)
            for row in doc.layers:
                children[row.get("parent")].append(row)

            layer_map = {l["id"]: l for l in doc.layers}

            def traverse(row, solo=False):
                if not solo and not dependencies_visible(row, layer_map):
                    return
                if len(found) >= 12 or (
                    not solo and (not row["visible"] or not row.get("opacity", 1))
                ):
                    return
                if row.get("group"):
                    if (
                        row.get("mask")
                        and not doc.render(
                            only=row["id"], region=(x, y, 1, 1)
                        ).getpixel((0, 0))[3]
                    ):
                        return
                    for child in reversed(children[row["id"]]):
                        traverse(child)
                elif (
                    doc.render(only=row["id"], region=(x, y, 1, 1)).getpixel((0, 0))[3]
                    > 5
                ):
                    found.append(row["id"])

            if opt.get("only"):
                traverse(doc.find(opt["only"]), True)
            else:
                for row in reversed(children[None]):
                    traverse(row)
            return found
        if op == "save":
            parent = self.paths[k]
            head = opt.get("head")
            if not opt.get("copy") and self.doc(k).data["revision"] != head:
                if not opt.get("merge") or rev != head:
                    raise ValueError("已有新版本，请选择合并不冲突的修改，或另存副本")
                from illustration_craft.collaboration import merge

                doc = merge(source,doc,self.doc(k))
                head = doc.data["revision"]
            path = fresh(self.root, opt["copy"]) if opt.get("copy") else parent
            freshdoc = copy.copy(doc)
            freshdoc.data = dict(
                doc.data, title=path.name, objects=copy.deepcopy(doc.objects)
            )
            freshdoc._head = head
            freshdoc._pending = dict(doc._pending)
            note = str(opt.get("note") or "").strip()[:200] or ("画室另存" if opt.get("copy") else "画室编辑")
            if head != opt.get("head"):
                note = "合并画室修改 · " + note
            freshdoc.save(path,actor="user",note=note)
            self.list()
            return self.state(key(path))
        if op == "export":
            jobs = opt["jobs"]
            if not 1 <= len(jobs) <= 100:
                raise ValueError("一次请选 1 至 100 个输出项")
            with tempfile.TemporaryDirectory(dir=self.exports, prefix=".temp-") as tmp:
                files = []
                for job in jobs:
                    d = doc
                    if "preset" in job:
                        pr = d.data["presets"][int(job["preset"])]
                        d = copy.copy(doc)
                        d.data = dict(doc.data, layers=copy.deepcopy(doc.layers))
                        for layer in d.layers:
                            if layer["id"] in pr["states"]:
                                layer["visible"], layer["opacity"] = pr["states"][
                                    layer["id"]
                                ]
                    files.append(
                        self.write(
                            d, job, Path(tmp), job.get("name") or self.paths[k].name
                        )
                    )
                final = fresh(
                    self.exports,
                    time.strftime("%Y%m%d-%H%M%S") + " " + self.paths[k].name,
                )
                Path(tmp).rename(final)
                return [self.downloadable(final / p.name) for p in files]
        raise ValueError("未知操作")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def reply(self, content, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self';img-src 'self' blob: data:; style-src 'self' 'unsafe-inline';frame-ancestors 'none';object-src 'none';base-uri 'none'",
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def valid(self):
        host = "127.0.0.1:" + str(self.server.server_port)
        return (
            self.headers.get("Host") == host
            and self.headers.get("Origin", "http://" + host) == "http://" + host
        )

    def do_GET(self):
        if not self.valid():
            return self.send_error(403)
        route = urlsplit(self.path).path
        lib = self.server.lib
        try:
            if route in ("/", "/index.html"):
                return self.reply(
                    "text/html; charset=utf-8",
                    (HERE / "index.html")
                    .read_text("utf8")
                    .replace("TOKEN_PLACEHOLDER", lib.token)
                    .encode(),
                )
            if route in ("/main.js", "/style.css", "/icons.js", "/collab.js", "/performance.js"):
                return self.reply(
                    "text/css" if route.endswith("css") else "text/javascript",
                    (HERE / route[1:]).read_bytes(),
                )
            if route.startswith("/file/"):
                from urllib.parse import quote

                p = lib.downloads.get(route[6:])
                if p and p.is_file() and p.resolve().is_relative_to(lib.exports):
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header(
                        "Content-Disposition",
                        "attachment; filename*=UTF-8''" + quote(p.name),
                    )
                    self.send_header("Content-Length", str(p.stat().st_size))
                    self.end_headers()
                    with p.open("rb") as f:
                        shutil.copyfileobj(f, self.wfile)
                    return
            self.send_error(404)
        except (ConnectionError, OSError):
            return

    def do_POST(self):
        lib = self.server.lib
        if not self.valid() or self.headers.get("X-Craft") != lib.token:
            return self.send_error(403)
        try:
            op = self.path.removeprefix("/api/")
            n = int(self.headers.get("Content-Length", 0))
            if n <= 0 or n > (512 * 1024**2 if op == "import" else 16 * 1024**2):
                raise ValueError("文件过大或为空")
            if op == "import":
                name = Path(unquote(self.headers.get("X-Name", "art"))).name
                with tempfile.TemporaryDirectory() as td:
                    ext = Path(name).suffix.lower()
                    if not re.fullmatch(r"\.[a-z0-9]{2,5}", ext):
                        raise ValueError("文件类型无效")
                    p = Path(td) / ("upload" + ext)
                    with p.open("wb") as f:
                        while n:
                            chunk = self.rfile.read(min(n, 1024**2))
                            if not chunk:
                                raise ValueError("文件未传完")
                            f.write(chunk)
                            n -= len(chunk)
                    with lib.lock:
                        result = lib.import_file(p, name)
            else:
                opt = json.loads(self.rfile.read(n))
                if op == "head":
                    result = lib.command(op, opt)
                else:
                    with lib.lock:
                        result = lib.command(op, opt)
            if isinstance(result, tuple):
                return self.reply(*result)
            self.reply(
                "application/json",
                json.dumps(result, ensure_ascii=False, allow_nan=False).encode(),
            )
        except (ConnectionError, BrokenPipeError):
            return
        except Exception as err:
            if not isinstance(err, ValueError):
                traceback.print_exc()
            self.reply(
                "application/json",
                json.dumps(
                    {"error": str(err)[:400] or type(err).__name__}, ensure_ascii=False
                ).encode(),
                400,
            )


def run(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=HERE.parent.parent / "画室作品")
    parser.add_argument("--port", default=0, type=int)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.lib = Library(args.root)
        address = "http://127.0.0.1:" + str(server.server_port) + "/"
        print("Illustration Craft Studio ·", address, "\n", server.lib.root, flush=True)
        if not args.no_browser:
            webbrowser.open(address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    run()

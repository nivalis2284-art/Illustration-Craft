"""CLI entry points for local drawing, explicitly executed scripts and Studio."""

import argparse
import importlib.metadata
import importlib.util
import json
import platform
import runpy
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .document import Canvas, Layer

ROOT = Path(__file__).resolve().parents[2]
STUDIO = ROOT / "studio" / "server.py"


def commands(subs):
    p = subs.add_parser("new", help="create a new empty canvas")
    p.add_argument("project", type=Path)
    p.add_argument("width", type=int)
    p.add_argument("height", type=int)
    for name, desc in [
        ("draw", "apply a JSON list of drawing operations in one revision"),
        ("save", "checkpoint the current saved state with a note"),
        ("restore", "recover a revision as a new version"),
    ]:
        p = subs.add_parser(name, help=desc)
        p.add_argument("project", type=Path)
        if name == "draw":
            p.add_argument("file", type=Path)
        if name == "restore":
            p.add_argument("revision")
        else:
            p.add_argument("--note", required=name == "save")
        p.add_argument("--expect", help="require this revision before writing")
        p.add_argument("--actor", default="cli")
        p.add_argument("--branch")
    p = subs.add_parser(
        "run", help="execute a trusted local Python script with full user permissions"
    )
    p.add_argument("script", type=Path)
    p.add_argument("args", nargs=argparse.REMAINDER)
    p = subs.add_parser("studio", help="launch the local browser studio")
    p.add_argument("--root", type=Path, default=Path.cwd() / "画室作品")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--no-browser", action="store_true")
    subs.add_parser("doctor", help="test dependencies, editable storage and rendering")


def doctor():
    mods = {}
    for name in (
        "numpy",
        "Pillow",
        "skia-python",
        "fonttools",
        "lxml",
        "psd-tools",
        "scipy",
        "shapely",
    ):
        try:
            mods[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            mods[name] = None
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "画布 test"
        doc = Canvas(16, 12)
        doc.layer("demo").fill("M1 1H15V11H1Z", "#12ab34")
        doc.save(root, note="selftest")
        if Canvas.open(root).render().getpixel((8, 5)) != (18, 171, 52, 255):
            raise ValueError("Pixel test failed")
    portable = (ROOT / "bin" / "windows-x64" / "craft.exe").is_file()
    ready = all(
        (STUDIO.parent / n).is_file()
        for n in (
            "index.html",
            "main.js",
            "server.py",
            "style.css",
            "collab.js",
            "icons.js",
            "performance.js",
        )
    )
    if portable and not (ready and all(mods.values())):
        raise ValueError("Incomplete portable package. Extract the entire release ZIP.")
    return dict(
        ok=True,
        version="0.1.0",
        python=platform.python_version(),
        portable=portable,
        studio=ready,
        packages=mods,
    )


def execute(args):
    if args.command == "studio":
        if not STUDIO.is_file():
            raise FileNotFoundError(
                "Studio requires the full checkout or the portable Skill"
            )
        spec = importlib.util.spec_from_file_location("craft_local_studio", STUDIO)
        server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(server)
        server.run(
            ["--root", str(args.root), "--port", str(args.port)]
            + (["--no-browser"] if args.no_browser else [])
        )
    else:
        script = args.script.resolve(strict=True)
        if script.suffix.lower() != ".py" or not script.is_file():
            raise ValueError("run expects a trusted Python .py file")
        old_args, old_paths = sys.argv, sys.path[:]
        try:
            sys.argv = [str(script), *args.args]
            sys.path.insert(0, str(script.parent))
            runpy.run_path(str(script), run_name="__main__")
        finally:
            sys.argv, sys.path[:] = old_args, old_paths


def draw(doc, file):
    from .brush import path

    items = json.loads(file.read_text(encoding="utf-8-sig"))
    if not isinstance(items, list) or not items:
        raise ValueError("Expected a nonempty JSON array")
    layers = {x["id"]: x for x in doc.layers}
    for n, row in enumerate(items, 1):
        try:
            if not isinstance(row, dict):
                raise ValueError("Expected an object")
            args = dict(row)
            op = args.pop("op")
            if op in ("group", "layer"):
                if set(args) - {
                    "name",
                    "parent",
                    "id",
                    "visible",
                    "opacity",
                    "blend",
                    "matrix",
                    "x",
                    "y",
                }:
                    raise ValueError("Unexpected layer field")
                key = args["id"]
                parent = args.get("parent")
                if parent is not None and not layers[parent].get("group"):
                    raise ValueError("Invalid group")
                (doc.group if op == "group" else doc.layer)(**args)
                layers[key] = doc.layers[-1]
            elif op in ("fill", "stroke", "erase", "light"):
                key = args.pop("layer")
                if layers[key].get("group") or layers[key].get("locked"):
                    raise ValueError("Choose an unlocked drawing layer")
                if set(args) - {
                    "id",
                    "d",
                    "color",
                    "width",
                    "brush",
                    "opacity",
                    "pressure",
                    "seed",
                    "edge",
                    "clip",
                    "matrix",
                    "x",
                    "y",
                    "center",
                    "radius",
                    "duration",
                }:
                    raise ValueError("Unexpected drawing field")
                if op != "light":
                    path(args["d"])
                if op in ("fill", "stroke"):
                    args["path"] = args.pop("d")
                getattr(Layer(doc, key), op)(**args)
            else:
                raise ValueError("Unknown operation")
        except (ValueError, KeyError, TypeError, IndexError, RuntimeError) as exc:
            raise ValueError(f"Operation {n}: {exc}") from exc
    doc.validate()
    doc.render(scale=min(1, 512 / max(doc.width, doc.height)))


def change(args):
    if args.command == "doctor":
        return doctor()
    root = args.project.resolve()
    if args.command == "new":
        if root.exists():
            raise FileExistsError("Choose a new project directory")
        doc = Canvas(args.width, args.height)
        doc.validate()
        doc.save(root, note="新建画布", actor="cli")
    else:
        current = Canvas.open(root)
        if args.expect and args.expect != current.data["revision"]:
            raise ValueError("Revision changed, reopen the current project")
        if args.command == "restore":
            old = Canvas.open(root, args.revision)
            old._head = current.data["revision"]
            doc = old.save(
                root,
                actor=args.actor,
                branch=args.branch or "restore-" + args.revision[:8],
                note="恢复版本 " + args.revision,
            )
        else:
            doc = current
            if args.command == "draw":
                draw(doc, args.file)
            doc.save(
                root,
                note=args.note
                or ("绘制 " + args.file.name if args.command == "draw" else "保存版本"),
                actor=args.actor,
                branch=args.branch,
            )
    return dict(project=str(root), revision=doc.data["revision"])

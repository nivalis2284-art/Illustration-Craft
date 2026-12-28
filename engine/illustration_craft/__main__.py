"""Command line for static artwork. Import and export never execute project scripts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .document import Canvas


def report(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False))
    return 0


def review_commands(subs):
    for cmd, help_text in [
        ("sample", "sample one or more X Y pairs from a project or image"),
        ("proof", "PNG reference crop, thumbnail or coordinate grid"),
        ("diff", "compare aligned images or projects on black, white and alpha"),
        ("inspect", "layer tree, object details or nearby individual marks"),
        ("edit", "save a local attribute change as a new revision"),
        ("log", "list actual saved versions, newest first"),
    ]:
        p = subs.add_parser(cmd, help=help_text)
        p.add_argument("source", type=Path)
        if cmd not in ("edit", "log"):
            p.add_argument("--revision")
        if cmd in ("sample", "proof", "inspect"):
            p.add_argument("--only", help="isolate a layer or group")
        if cmd in ("proof", "diff"):
            p.add_argument("--region", type=int, nargs=4, metavar=("X", "Y", "W", "H"))
        if cmd == "sample":
            p.add_argument("xy", type=int, nargs="+")
        elif cmd == "proof":
            p.add_argument("output", type=Path)
            p.add_argument("--background", help="checker or a colour")
            mode = p.add_mutually_exclusive_group()
            mode.add_argument("--grid", type=int)
            mode.add_argument("--size", type=int, help="fit within N x N")
        elif cmd == "diff":
            p.add_argument("other", type=Path)
            p.add_argument("--other-revision")
            p.add_argument("--map", type=Path)
            p.add_argument("--tolerance", type=int, default=0)
        elif cmd == "inspect":
            mode = p.add_mutually_exclusive_group()
            mode.add_argument("--id")
            mode.add_argument("--at", nargs=2, type=int, metavar=("X", "Y"))
            p.add_argument("--radius", type=int, default=0)
        elif cmd == "edit":
            p.add_argument("id")
            p.add_argument("changes", help="JSON object or @file.json")
            p.add_argument("--note")
            p.add_argument("--expect", help="require this current revision")


def review(args):
    from . import review as api
    from .document import inside

    cmd = args.command
    src = args.source
    if cmd == "log":
        head = Canvas.open(src).data["revision"]
        rows = []
        for file in (src / "scene").glob("*/manifest.json"):
            meta = json.loads(
                inside(src, file.relative_to(src).as_posix()).read_text("utf8")
            )
            rows.append(
                dict(
                    revision=meta["revision"],
                    current=meta["revision"] == head,
                    savedAt=meta.get("savedAt"),
                    parent=meta.get("parentRevision"),
                    note=meta.get("changeNote"),
                    branch=meta.get("branch"),
                    author=meta.get("author"),
                    previousHead=meta.get("previousHead"),
                )
            )
        return report(sorted(rows, key=lambda r: r["savedAt"] or "", reverse=True))
    if cmd == "edit":
        doc = Canvas.open(src)
        if args.expect and args.expect != doc.data["revision"]:
            raise ValueError("Revision changed, reopen the current project")
        changes = args.changes
        if changes.startswith("@"):
            changes = Path(changes[1:]).read_text("utf-8-sig")
        props = json.loads(changes)
        obj = doc.find(args.id)
        allowed = {
            "masks",
            "effects",
            "visible",
            "opacity",
            "x",
            "y",
            "angle",
            "scale",
            "matrix",
            "blur",
            "blend",
        }
        if "kind" not in obj:
            allowed.update(("name", "locked", "mask"))
        else:
            allowed.update(("clip", "edge"))
            if "d" in obj:
                allowed.add("d")
                if not obj.get("gradient"):
                    allowed.add("color")
            if obj["kind"] in ("stroke", "erase"):
                allowed.update(
                    ("width", "pressure", "brush", "taper", "flow", "grain", "seed")
                )
        if not isinstance(props, dict) or not props or props.keys() - allowed:
            raise ValueError(
                "Expected editable attributes: " + ", ".join(sorted(allowed))
            )
        if any(
            k in props and type(props[k]) is not bool for k in ("locked", "visible")
        ):
            raise ValueError("Expected boolean")
        if "name" in props and not isinstance(props["name"], str):
            raise ValueError("Expected a layer name")
        doc.edit(args.id, **props)
        doc.render(
            scale=max(
                1 / min(doc.width, doc.height), min(1, 512 / max(doc.width, doc.height))
            )
        )
        doc.save(
            src,
            actor=args.actor,
            branch=args.branch,
            note=args.note or f"edit {args.id}: {', '.join(props)}",
        )
        return report(
            dict(revision=doc.data["revision"], parent=doc.data["parentRevision"])
        )
    if cmd == "inspect":
        doc = Canvas.open(src, args.revision)
        if args.at:
            return report(
                dict(candidates=api.hits(doc, *args.at, args.radius, args.only))
            )
        if args.only:
            raise ValueError("--only requires --at")
        return report(doc.find(args.id) if args.id else api.overview(doc))
    if cmd == "sample":
        if len(args.xy) % 2:
            raise ValueError("Use X Y pairs")
        im = api.read(src, only=args.only, revision=args.revision)
        rows = []
        for x, y in zip(args.xy[::2], args.xy[1::2]):
            api.window(im.size, (x, y, 1, 1))
            rgba = im.getpixel((x, y))
            rows.append(dict(x=x, y=y, rgba=rgba, rgb="#%02x%02x%02x" % rgba[:3]))
        return report(rows)
    region = args.region
    origin = region[:2] if region else [0, 0]
    out = args.map if cmd == "diff" else args.output
    if out and (out.suffix.lower() != ".png" or out.exists()):
        raise ValueError("Choose a new PNG path")
    im = api.read(src, region, revision=args.revision, only=getattr(args, "only", None))
    if cmd == "diff":
        other = api.read(args.other, region, revision=args.other_revision)
        im, stats = api.difference(im, other, origin, args.tolerance)
    else:
        stats = dict(origin=origin, sourceSize=im.size)
        im = api.proof(im, origin, args.grid, args.size, args.background)
        stats["outputSize"] = im.size
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("xb") as f:
            im.save(f, "PNG")
    return report(stats)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="craft", description="Work with static Illustration Craft projects"
    )
    subs = parser.add_subparsers(dest="command", required=True)
    from . import portable

    parser.add_argument("--version", action="version", version="Illustration Craft 0.1.0")
    portable.commands(subs)
    review_commands(subs)
    inbox = subs.add_parser("feedback", help="read saved studio annotations in canvas pixels")
    inbox.add_argument("project", type=Path)
    inbox.add_argument("--revision")
    deliver = subs.add_parser(
        "archive", help="write portable layers, curves, masks, proof and full project"
    )
    deliver.add_argument("project", type=Path)
    deliver.add_argument("output", type=Path)
    deliver.add_argument("--psd", action="store_true")
    for name in ("recover", "style"):
        step = subs.add_parser(
            name, help="create a new revision from a saved version or style"
        )
        step.add_argument("project", type=Path)
        step.add_argument("name")
    for cmd in ("recover", "style", "edit"):
        step = subs.choices[cmd]
        step.add_argument("--actor", default="cli")
        step.add_argument("--branch")
    bring = subs.add_parser(
        "import", help="SVG, layered PSD / ORA or a bitmap to a new project"
    )
    bring.add_argument("source", type=Path)
    check = subs.add_parser(
        "check", help="validate the project and its image references"
    )
    for p in (bring, check):
        p.add_argument("project", type=Path)
    for op in ("render", "export"):
        p = subs.add_parser(op, help="output PNG, JPEG, WebP, SVG, PSD, ORA or ZIP")
        p.add_argument("project", type=Path)
        p.add_argument("output", type=Path)
        p.add_argument("--revision", help="render a previously saved version")
        p.add_argument("--scale", type=float, default=1.0)
        p.add_argument("--region", type=float, nargs=4, metavar=("X", "Y", "W", "H"))
        p.add_argument("--only", help="isolate one layer ID, preserving its transform")
        p.add_argument("--mask-for", help="preview masks as grayscale")
        p.add_argument(
            "--bypass", action="store_true", help="ignore new effects and masks"
        )
        p.add_argument(
            "--ss",
            type=int,
            choices=range(1, 5),
            default=1,
            help="supersampling factor",
        )
        p.add_argument(
            "--quality", type=int, choices=range(1, 101), metavar="1..100", default=95
        )
        p.add_argument("--background", help="flatten on e.g. '#f2ead8'")
        flags = p.add_mutually_exclusive_group()
        flags.add_argument(
            "--outline", action="store_true", help="expand pen pressure (default)"
        )
        flags.add_argument(
            "--centerline",
            action="store_true",
            help="use editable SVG centerlines with fallback uniform width",
        )
    args = parser.parse_args(argv)
    if args.command in ("run", "studio"):
        portable.execute(args)
        return 0
    if args.command in ("doctor", "new", "draw", "save", "restore"):
        try:
            return report(portable.change(args))
        except (OSError, ValueError, KeyError, RuntimeError, IndexError, TypeError, StopIteration) as exc:
            parser.error(str(exc) or "Invalid project data")
    if args.command == "feedback":
        from .collaboration import feedback

        return report(feedback(Canvas.open(args.project, args.revision)))
    if args.command == "archive":
        from .archive import archive

        print(archive(args.project, args.output, args.psd))
        return 0
    if args.command in ("recover", "style"):
        if args.command == "recover":
            doc = Canvas.recover(
                args.project, args.name, actor=args.actor, branch=args.branch
            )
        else:
            doc = Canvas.open(args.project)
            doc.style(args.name)
            doc.save(
                args.project,
                actor=args.actor,
                branch=args.branch,
                note="风格 " + args.name,
            )
        return report({"revision": doc.data["revision"], "branch": doc.data["branch"]})
    if args.command in {"sample", "proof", "diff", "inspect", "edit", "log"}:
        try:
            return review(args)
        except (
            ValueError,
            OSError,
            StopIteration,
            KeyError,
            TypeError,
            IndexError,
        ) as exc:
            parser.error(str(exc) or "Unknown ID or invalid data")
    if args.command == "import":
        from .exchange import read_bitmap
        from .svg_input import read_svg

        if args.project.exists():
            parser.error("Choose a new project directory")
        args.project.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.project.parent) as tmp:
            where = Path(tmp) / "project"
            where.mkdir()
            doc = (read_svg if args.source.suffix.lower() == ".svg" else read_bitmap)(
                args.source, where
            )
            doc.data["title"] = args.project.name
            doc.save(where)
            for warning in doc.data.get("warnings", []):
                print("Warning:", warning)
            where.rename(args.project)
        print(args.project.resolve())
        return 0
    doc = Canvas.open(args.project, getattr(args, "revision", None))
    if args.command == "check":
        from .document import inside

        for obj in doc.objects:
            if obj.get("src"):
                from PIL import Image

                with Image.open(inside(doc.root, obj["src"])) as im:
                    im.verify()
            if "d" in obj:
                from .brush import path

                path(obj["d"])
        print(
            f"OK {doc.width}x{doc.height} · {len(doc.layers)} layers · {len(doc.objects)} objects"
        )
        return 0
    ext = args.output.suffix.lower()
    if ext == ".zip" and args.revision:
        parser.error("ZIP always includes the on-disk project and all saved versions")
    if args.scale <= 0:
        parser.error("--scale must be greater than zero")
    options = {}
    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        options = dict(
            scale=args.scale,
            region=args.region,
            only=args.only,
            supersample=args.ss,
            quality=args.quality,
            background=args.background,
            bypass=args.bypass,
            mask_for=args.mask_for,
        )
    elif (
        args.only
        or args.region
        or args.scale != 1
        or args.ss != 1
        or args.background
        or args.mask_for
        or args.bypass
    ):
        parser.error(
            "Only raster exports accept crops, isolation, scale or a background"
        )
    elif ext == ".svg":
        options["outline"] = not args.centerline
    elif ext not in (".ora", ".zip", ".psd"):
        parser.error("Unsupported static output")
    doc.export(args.output, **options)
    print(args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

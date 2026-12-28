import subprocess
from .render import schedule, dependencies_visible
from .exchange import psd, ora
from .svg_output import svg
from PIL import Image


def movie(
    doc,
    file,
    scale=1,
    fps=30,
    seconds=None,
    mode="recorded",
    audio=None,
    frames=False,
    anim=False,
):
    from pathlib import Path

    if fps <= 0:
        raise ValueError("fps")
    n = max(2, round((seconds or schedule(doc, mode)[0]) * fps))
    pipe = None
    W, H = round(doc.width * scale), round(doc.height * scale)
    if frames:
        file.mkdir(exist_ok=True, parents=True)
    else:
        cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            f"{W}x{H}",
            "-r",
            str(fps),
            "-i",
            "-",
        ]
        if audio:
            cmd += [
                "-i",
                str(Path(audio).resolve()),
                "-af",
                "apad",
                "-shortest",
                "-c:a",
                "aac",
            ]
        pipe = subprocess.Popen(
            cmd
            + [
                "-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p",
                "-c:v",
                "libx264",
                "-crf",
                "16",
                "-movflags",
                "+faststart",
                str(file),
            ],
            stdin=subprocess.PIPE,
        )
    try:
        for i in range(n):
            if anim:
                from .motion import poses

                im = doc.render(scale=scale, pose=poses(doc, i / n))
            else:
                im = doc.render(scale=scale, progress=i / (n - 1), mode=mode)
            if frames:
                im.save(file / f"{i:06}.png")
            else:
                pipe.stdin.write(im.tobytes())
    finally:
        if pipe:
            pipe.stdin.close()
            if pipe.wait():
                raise RuntimeError("FFmpeg failed")


def exchange_groups(doc):
    """Preserve a subject master switch in formats without visibility links.

    Enclose adjacent dependent passes in the same switch as their subject.
    Do not move a pass across intervening content or a blend boundary.
    The original group stays editable as the clean subassembly.
    """
    import copy
    from .document import uid

    if not any(layer.get("requires") for layer in doc.layers):
        return doc
    view = copy.copy(doc)
    view.data = dict(doc.data, layers=copy.deepcopy(doc.layers))
    lookup = {layer["id"]: layer for layer in view.layers}
    roots = [layer for layer in view.layers if not layer.get("parent")]

    def root_of(key):
        while lookup[key].get("parent"):
            key = lookup[key]["parent"]
        return key

    for i, subject in enumerate(roots):
        if (
            not subject.get("group")
            or subject["blend"] != "normal"
            or subject.get("parent")
        ):
            continue
        linked = []
        for row in roots[i + 1 :]:
            if (
                row["blend"] != "normal"
                or row.get("group")
                or not any(
                    root_of(key) == subject["id"] for key in row.get("requires", [])
                )
            ):
                break
            linked.append(row)
        if not linked:
            continue
        wrapper = dict(
            id=uid(),
            group=True,
            name=subject["name"],
            parent=None,
            visible=subject["visible"],
            opacity=1,
            blend="normal",
        )
        lookup[wrapper["id"]] = wrapper
        view.layers.insert(view.layers.index(subject), wrapper)
        subject["name"] += " · 净稿"
        subject["visible"] = True
        # The outer switch now carries the original hidden state. Resolve the
        # linked children's switches with that ancestor open, so re-enabling
        # the group after export restores the occlusion as well.
        for row in linked:
            row["visible"] = row["visible"] and dependencies_visible(row, lookup)
            row.pop("requires", None)
        for row in [subject, *linked]:
            row["parent"] = wrapper["id"]
    return view.validate()


def export(doc, file, **kw):
    doc.validate()
    ext = file.suffix.lower()
    file.parent.mkdir(parents=True, exist_ok=True)
    if ext in (".psd", ".svg", ".ora"):
        from .links import resolved
        if doc.data.get("effects") or doc.data.get("masks"):
            raise ValueError("Canvas effects require a PNG proof and a separate editable base. Use craft archive.")
        doc = resolved(doc)
        doc = exchange_groups(doc)
    if ext in (".jpeg", ".jpg", ".webp", ".png"):
        kw.pop("outline", None)
        bg = kw.pop("background", None)
        quality = int(kw.pop("quality", 95))
        ss = int(kw.pop("supersample", 1))
        if ss not in (1, 2, 3, 4):
            raise ValueError("Supersampling")
        scale = kw.pop("scale", 1)
        im = doc.render(scale=scale * ss, **kw)
        if ss > 1:
            rw, rh = (kw.get("region") or (0, 0, doc.width, doc.height))[2:]
            im = im.resize(
                (round(rw * scale), round(rh * scale)), Image.Resampling.LANCZOS
            )
        if ext in (".jpeg", ".jpg") or bg:
            flat = Image.new("RGB", im.size, bg or "white")
            flat.paste(im, mask=im.getchannel("A"))
            im = flat
        im.save(file, quality=quality, subsampling=0, lossless=(quality == 100))
    elif ext == ".ora":
        ora(doc, file)
    elif ext == ".svg":
        svg(doc, file, **kw)
    elif ext == ".psd":
        psd(doc, file)
    elif ext == ".zip":
        doc.pack(file)
    elif ext == ".mp4" or kw.get("frames"):
        movie(doc, file, **kw)
    else:
        raise ValueError(ext)

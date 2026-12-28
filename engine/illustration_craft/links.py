"""Resolve a translation dependency without changing authored transforms."""

import copy
import numpy as np
from .effects import expand, validate_effects, validate_masks, number


def validate(doc, layers, graph):
    presets = doc.data.get("effectPresets", {})
    validate_effects(list(presets.values()), layers, {})
    for obj in [doc.data, *doc.layers, *doc.objects]:
        masks = obj.get("masks", [])
        effects = obj.get("effects", [])
        if masks or effects:
            validate_masks(masks, layers)
            validate_effects(effects, layers, presets)
            owner = obj.get("layer", obj.get("id"))
            if owner:
                rows = list(masks)
                for f in effects:
                    rows.extend(expand(f, presets).get("masks", []))
                graph[owner].extend(m["source"] for m in rows)
    for layer in layers.values():
        if link := layer.get("follow"):
            if link["source"] not in layers:
                raise ValueError("Missing movement source")
            for field in ("gain", "origin"):
                if len(link[field]) != 2:
                    raise ValueError("Movement link")
                for v in link[field]:
                    number(v, -1e8, 1e8)
    if any(l.get("follow") for l in layers.values()):
        resolve(doc)


def resolve(doc, pose=None):
    from .render import xform, sk

    rows = {q["id"]: dict(q) for q in doc.layers}
    world = {None: np.eye(3)}
    active = set()

    def visit(k):
        if k in world:
            return world[k]
        if k in active:
            raise ValueError("Movement cycle")
        active.add(k)
        row = rows[k]
        parent = visit(row.get("parent"))
        c = sk.Canvas(1, 1)
        if pose and k in pose:
            xform(c, pose[k])
        if link := row.get("follow"):
            displacement = visit(link["source"])[:2, 2] - link["origin"]
            axes = parent @ np.array(c.getTotalMatrix().get9()).reshape(3, 3)
            try:
                dx, dy = np.linalg.solve(axes[:2, :2], displacement * link["gain"])
            except np.linalg.LinAlgError as e:
                raise ValueError("Singular movement transform") from e
            row["x"] = row.get("x", 0) + float(dx)
            row["y"] = row.get("y", 0) + float(dy)
            row.pop("follow")
        xform(c, row)
        world[k] = parent @ np.array(c.getTotalMatrix().get9()).reshape(3, 3)
        active.remove(k)
        return world[k]

    for k in rows:
        visit(k)
    out = copy.copy(doc)
    out.data = dict(doc.data, layers=list(rows.values()))
    return out, world


def resolved(doc, pose=None):
    return resolve(doc, pose)[0] if any(q.get("follow") for q in doc.layers) else doc

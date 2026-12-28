"""Local collaboration. Edits are relative to an immutable source revision."""

from copy import deepcopy


def feedback(doc):
    ids = {o["id"] for o in doc.objects}
    notes = []
    for a in doc.data.get("annotations", []):
        notes.append(
            dict(a, missingObjects=[k for k in a.get("objects", []) if k not in ids])
        )
    return dict(
        revision=doc.data["revision"],
        size=[doc.width, doc.height],
        coordinates="canvas pixels: left, top, width, height",
        annotations=notes,
    )


def protect(before, after):
    """Compare final composited pixels, including all effects and occluders."""
    guards = [a for a in before.data.get("annotations", []) if a.get("protect")]
    if not guards:
        return
    current = {a.get("id"): a for a in after.data.get("annotations", []) if a.get("id")}
    for a in guards:
        if (
            a.get("id")
            and current.get(a["id"]) != a
            or not a.get("id")
            and a not in after.data.get("annotations", [])
        ):
            raise ValueError("不能移除或更改已保存的保护批注，请由画室用户解除")
    if (before.width, before.height) != (after.width, after.height):
        raise ValueError("保护区所在画布尺寸已改变")
    first, second = before.render(), after.render()
    for a in guards:
        x, y, w, h = a["region"]
        if (
            w <= 0
            or h <= 0
            or x < 0
            or y < 0
            or x + w > before.width
            or y + h > before.height
        ):
            raise ValueError("保护区超出画布，请重新标记")
        box = x, y, x + w, y + h
        if first.crop(box).tobytes() != second.crop(box).tobytes():
            raise ValueError(
                f"保护区发生变化，已取消提交 {box} {a.get('text', '')[:80]}"
            )


def merge(base, mine, latest):
    """Apply only explicit, non-overlapping UI changes to a copy of the latest version."""
    import copy

    out = copy.copy(latest)
    out.data = deepcopy(latest.data)
    out._pending = dict(latest._pending)
    out._head = latest.data["revision"]
    if (base.width, base.height) != (latest.width, latest.height):
        raise ValueError("画布尺寸已改变，请另存副本")
    old = {l["id"]: l for l in base.layers}
    new = {l["id"]: l for l in out.layers}
    if list(old) != [l["id"] for l in mine.layers] or any(
        l.get("parent") != old[l["id"]].get("parent") for l in mine.layers
    ):
        raise ValueError("本地层序或分组已变，请另存副本")
    for row in mine.layers:
        k = row["id"]
        for field in (
            "name",
            "visible",
            "opacity",
            "locked",
            "blend",
            "effects",
            "studioTone",
        ):
            prev = old[k].get(field)
            value = row.get(field)
            if prev == value:
                continue
            if k not in new:
                raise ValueError("对应图层已被移除，请另存副本")
            target = new[k]
            if target.get(field) == value:
                continue
            if target.get(field) != prev or target.get("parent") != old[k].get(
                "parent"
            ):
                raise ValueError(
                    f"双方都修改了「{row['name']}」的同一属性或分组，请另存副本"
                )
            node = target
            while node:
                if node.get("locked") and not old.get(node["id"], {}).get("locked"):
                    raise ValueError("图层刚被锁定，请另存副本")
                node = new.get(node.get("parent"))
            target[field] = deepcopy(value)
    for name in ("annotations", "presets", "bookmarks"):
        prev, value, remote = [d.data.get(name, []) for d in (base, mine, latest)]
        if prev == value or remote == value:
            continue
        if remote == prev:
            out.data[name] = deepcopy(value)
        elif (
            name == "annotations"
            and value[: len(prev)] == prev
            and remote[: len(prev)] == prev
        ):
            out.data[name] = remote + [a for a in value[len(prev) :] if a not in remote]
        else:
            raise ValueError("双方修改了同一组批注、预设或观察区，请另存副本")
    out.validate()
    return out

from pathlib import Path
import sys
import pytest
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.server import Library, key, Canvas
from illustration_craft.__main__ import main


@pytest.fixture
def workspace(tmp_path):
    p = tmp_path / "picture"
    d = Canvas(96, 60)
    d.layer("Paper", id="paper").fill("M0 0H96V60H0Z", "#aaa", id="base")
    d.layer("Subject", id="subject").fill("M10 10H40V40H10Z", "#a60", id="shape")
    d.save(p)
    lib = Library(tmp_path)
    data = lib.state(key(p))
    return (
        lib,
        p,
        dict(
            id=key(p),
            rev=data["head"],
            head=data["head"],
            state=json.loads(json.dumps(data)),
            merge=True,
        ),
    )


def test_feedback_and_protection(workspace, capsys):
    lib, p, r = workspace
    region = [16, 16, 12, 12]
    matches = lib.command("marks", dict(r, region=region))
    assert "shape" in [x["id"] for x in matches["candidates"]]
    r["state"]["annotations"] = [
        dict(
            text="keep",
            revision=r["rev"],
            id="one",
            layer="subject",
            objects=["shape"],
            region=region,
            protect=True,
        )
    ]
    lib.command("save", r)
    assert main(["feedback", str(p)]) == 0
    note = json.loads(capsys.readouterr().out)["annotations"][0]
    assert note["revision"] == r["rev"] and not note["missingObjects"]
    with Canvas.session(p) as d:
        d.edit("paper", opacity=0.45)
    head = d.data["revision"]
    for changes in ("hidden", "grade", "remove"):
        with pytest.raises(ValueError, match="保护"):
            with Canvas.session(p) as test:
                if changes == "hidden":
                    test.edit("subject", visible=False)
                elif changes == "grade":
                    test.data["effects"] = [dict(type="grade", exposure=1)]
                else:
                    test.data["annotations"] = []
        assert Canvas.open(p).data["revision"] == head


def test_merge_separate_properties(workspace):
    lib, p, r = workspace
    r["state"]["layers"][1]["opacity"] = 0.35
    with Canvas.session(p) as d:
        d.edit("subject", name="new")
        d.layer("new", id="top")
    with pytest.raises(ValueError, match="新版本"):
        lib.command("save", dict(r, merge=False))
    result = lib.command("save", r)
    merged = Canvas.open(p)
    assert merged.find("subject")["name"] == "new"
    assert merged.find("subject")["opacity"] == 0.35
    assert merged.find("top")
    assert merged.data["parentRevision"] == d.data["revision"]
    assert lib.command("head", r)["revision"] == result["head"]


@pytest.mark.parametrize("remote", [dict(opacity=0.6), dict(locked=True)])
def test_no_overwrite(workspace, remote):
    lib, p, r = workspace
    r["state"]["layers"][1]["opacity"] = 0.35
    with Canvas.session(p) as d:
        d.edit("subject", **remote)
    with pytest.raises(ValueError, match="副本"):
        lib.command("save", r)
    assert Canvas.open(p).data["revision"] == d.data["revision"]
    lib.command("save", dict(r, copy="fork"))
    assert Canvas.open(p.parent / "fork").find("subject")["opacity"] == 0.35


def test_grade_round_trip_and_reset(workspace):
    lib, p, r = workspace
    before = Canvas.open(p).render()
    tone = dict(exposure=0.4, temperature=0, saturation=0)
    r["state"]["layers"][1]["studioTone"] = tone
    saved = lib.command("save", r)
    after = Canvas.open(p).render()
    assert before.getpixel((22, 22)) != after.getpixel((22, 22))
    assert before.getpixel((77, 22)) == after.getpixel((77, 22))
    saved["layers"][1]["studioTone"] = dict(tone, exposure=0)
    lib.command(
        "save", dict(id=r["id"], rev=saved["head"], head=saved["head"], state=saved)
    )
    assert before.tobytes() == Canvas.open(p).render().tobytes()

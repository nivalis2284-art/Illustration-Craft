import json
from pathlib import Path
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from illustration_craft import Canvas
from illustration_craft.__main__ import main


def test_cli_flow(tmp_path):
    f = tmp_path / "原稿 A"
    assert main(["new", str(f), "160", "112"]) == 0
    head = Canvas.open(f).data["revision"]
    assert (
        main(
            [
                "draw",
                str(f),
                str(ROOT / "examples/fundamentals/leaf.json"),
                "--expect",
                head,
            ]
        )
        == 0
    )
    second = Canvas.open(f)
    assert len(second.objects) == 2
    with pytest.raises(SystemExit):
        main(
            [
                "draw",
                str(f),
                str(ROOT / "examples/fundamentals/leaf.json"),
                "--expect",
                head,
            ]
        )
    assert main(["save", str(f), "--note", "test"]) == 0
    assert main(["restore", str(f), head]) == 0
    restored = Canvas.open(f)
    assert not restored.objects
    assert restored.data["revision"] != head
    assert len(Canvas.open(f, second.data["revision"]).objects) == 2


def test_atomic_draw(tmp_path):
    f = tmp_path / "art"
    doc = Canvas(64, 64)
    doc.layer("ink", id="ink")
    doc.save(f)
    p = tmp_path / "test.json"
    p.write_text(
        json.dumps(
            [
                dict(op="light", layer="ink", center=[14, 22], radius=10),
                dict(op="erase", layer="ink", d="M1 1L9 9", width=2),
            ]
        )
    )
    assert main(["draw", str(f), str(p)]) == 0
    head = Canvas.open(f).data["revision"]
    p.write_text('[{"op":"layer","name":"sketch","id":"temp"},{"op":"run"}]')
    with pytest.raises(SystemExit):
        main(["draw", str(f), str(p)])
    assert Canvas.open(f).data["revision"] == head


def test_script(tmp_path):
    f = tmp_path / "paint.py"
    f.write_text('import sys\nassert sys.argv[1:]==["hello world","--art"]\n')
    before = sys.path[:]
    assert main(["run", str(f), "hello world", "--art"]) == 0
    assert before == sys.path

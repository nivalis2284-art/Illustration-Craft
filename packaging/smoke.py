"""Verify an extracted release without the developer's Python, PATH or skill directory."""

import argparse
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import urllib.request
import zipfile


def test(package, browser):
    with tempfile.TemporaryDirectory(prefix="IC 画室 ") as folder:
        root = Path(folder)
        with zipfile.ZipFile(package) as z:
            assert {n.split("/")[0] for n in z.namelist()} == {"illustration-craft"}
            z.extractall(root)
        source = root / "illustration-craft"
        assert (source / "SKILL.md").is_file()
        assert (source / "install.cmd").is_file()
        assert (source / "studio.cmd").is_file()
        assert not any(source.rglob("project.json"))
        home = root / "独立 Codex"
        skill = home / "skills" / source.name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("old")
        env = {
            **os.environ,
            "PATH": os.environ["SystemRoot"] + r"\System32",
            "CODEX_HOME": str(home),
            "PYTHONHOME": "invalid",
            "PYTHONPATH": "invalid",
            "PYTHONNOUSERSITE": "1",
        }
        work = root / "独立作品 A"
        work.mkdir()

        def call(*args):
            r = sp.run(args, cwd=work, env=env, capture_output=True, timeout=120)
            if r.returncode:
                raise RuntimeError(
                    str(args) + "\n" + (r.stdout + r.stderr).decode("utf8", "replace")
                )
            return r.stdout.decode("utf8")

        exe = skill / "bin/windows-x64/craft.exe"

        def c(*args):
            return call(exe, *args)

        call(
            source / "bin/windows-x64/runtime/python.exe",
            "-I",
            "-B",
            "-X",
            "utf8",
            source / "scripts/install.py",
        )
        assert next((home / "backups").glob("*/SKILL.md")).read_text() == "old"
        source.rename(root / "unused")
        print(c("doctor"), flush=True)
        call(exe, "run", skill / "scripts/selftest.py")
        (work / "helper.py").write_text("n=33")
        (work / "自绘 1.py").write_text(
            "from helper import n\nimport sys, illustration_craft as ic\n"
            "assert sys.argv[1:]==['中文 空格','--ok']\n"
            "assert sys.flags.isolated and not any('invalid' in v for v in sys.path)\n"
            "d=ic.Canvas(n,20)\nd.layer('paint').fill('M2 2H18V18H2Z','#a4b337')\nd.save('笔触')\n",
            encoding="utf8",
        )
        c("run", "自绘 1.py", "中文 空格", "--ok")
        c("check", "笔触")
        c("run", skill / "examples/fundamentals/sail.py", "湖面")
        c("check", "湖面")
        assert (work / "湖面/preview.png").is_file()
        art = "作品/一叶"
        a = json.loads(c("new", art, "160", "112"))
        b = json.loads(
            c(
                "draw",
                art,
                skill / "examples/fundamentals/leaf.json",
                "--expect",
                a["revision"],
            )
        )
        c("save", art, "--note", "检查保存")
        c("restore", art, b["revision"])
        assert len(json.loads(c("log", art))) == 4
        c("check", art)
        c("feedback", art)
        for fmt in ("png", "svg", "ora", "psd", "zip"):
            c("export", art, "leaf." + fmt)
            if fmt in ("svg", "ora", "psd"):
                c("import", "leaf." + fmt, "roundtrip-" + fmt)
                c("check", "roundtrip-" + fmt)
        print(
            "OK installer / scripts / revisions / PNG, SVG, ORA, PSD, ZIP", flush=True
        )
        proc = sp.Popen(
            [exe, "studio", "--root", "作品", "--no-browser"],
            cwd=work,
            env=env,
            stdout=sp.PIPE,
        )
        try:
            addr = proc.stdout.readline().decode("utf8").strip().split()[-1]
            assert addr.startswith("http://127.0.0.1:")
            with urllib.request.urlopen(addr, timeout=8) as response:
                assert b"main.js" in response.read()
            if browser:
                from playwright.sync_api import sync_playwright

                with sync_playwright() as p:
                    b = p.chromium.launch()
                    t = b.new_page()
                    errors = []
                    t.on("pageerror", lambda msg: errors.append(str(msg)))
                    t.goto(addr)
                    t.wait_for_selector("#stage:visible", timeout=10000)
                    t.wait_for_selector('[data-id="line"]', timeout=10000)
                    t.click('button[data-mode="split"]')
                    t.wait_for_selector("#divider:visible", timeout=8000)
                    assert not errors, errors
                    b.close()
        finally:
            proc.terminate()
            proc.wait(timeout=8)
        print("OK Studio", "with Chromium" if browser else "HTTP")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("package", type=Path)
    p.add_argument("--browser", action="store_true")
    args = p.parse_args()
    test(args.package, args.browser)

"""Build a relocatable Windows Skill from verified CPython and wheels."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from setuptools._distutils.compilers.C.msvc import _get_vc_env

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PY_URL = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
PY_SHA = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
NAME = "illustration-craft"
RELEASE = NAME + "-0.2.0-windows-x64.zip"


def verify(path, digest):
    with path.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch for {path.name}")


def fetch(cache):
    cache.mkdir(parents=True, exist_ok=True)
    py = cache / "python.zip"
    if not py.exists():
        with urllib.request.urlopen(PY_URL, timeout=90) as src, py.open("xb") as out:
            shutil.copyfileobj(src, out)
    verify(py, PY_SHA)
    wheels = cache / "wheels"
    lock = HERE / "windows-x64.lock"
    hashes = [
        line.split("sha256:")[1].strip()
        for line in lock.read_text().splitlines()
        if line.strip()
    ]
    by_hash = {
        hashlib.sha256(p.read_bytes()).hexdigest(): p for p in wheels.glob("*.whl")
    }
    if any(k not in by_hash for k in hashes):
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "download",
                "--only-binary=:all:",
                "--require-hashes",
                "--no-deps",
                "-r",
                str(lock),
                "-d",
                str(wheels),
            ],
            check=True,
        )
        by_hash = {
            hashlib.sha256(p.read_bytes()).hexdigest(): p for p in wheels.glob("*.whl")
        }
    return py, [by_hash[k] for k in hashes]


def unpack(wheel, site):
    with zipfile.ZipFile(wheel) as z:
        for part in z.infolist():
            rel = Path(part.filename)
            if part.is_dir() or any(
                x in rel.parts for x in ("tests", "test", "__pycache__")
            ):
                continue
            if rel.parts[0].endswith(".data"):
                if rel.parts[1:4] == ("data", "Lib", "site-packages"):
                    rel = Path(*rel.parts[4:])
                elif rel.parts[1] in {"purelib", "platlib"}:
                    rel = Path(*rel.parts[2:])
                else:
                    continue
            dst = site / rel
            if not dst.resolve().is_relative_to(site.resolve()):
                raise ValueError("Invalid path in wheel")
            dst.parent.mkdir(exist_ok=True, parents=True)
            with z.open(part) as src, dst.open("wb") as out:
                shutil.copyfileobj(src, out)


def copy_sources(skill):
    for sub in (
        "skills/illustration-craft",
        "engine/illustration_craft",
        "studio",
        "examples/fundamentals",
        "extensions",
    ):
        base = ROOT / sub
        dst = skill if sub.startswith("skills/") else skill / sub
        for p in base.rglob("*"):
            if not p.is_file() or p.suffix not in {
                ".py",
                ".md",
                ".txt",
                ".yaml",
                ".js",
                ".css",
                ".html",
                ".json",
            }:
                continue
            if "__pycache__" in p.parts or ".pytest_cache" in p.parts:
                continue
            dest = dst / p.relative_to(base)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, dest)
    for name in ("studio.cmd", "install.cmd"):
        shutil.copyfile(HERE / name, skill / name)
    shutil.copyfile(HERE / "install.py", skill / "scripts" / "install.py")
    shutil.copyfile(ROOT / "NOTICE.md", skill / "licenses" / "NOTICE.md")
    shutil.copyfile(HERE / "windows-x64.lock", skill / "licenses" / "windows-x64.lock")


def build(folder, cache):
    py, wheels = fetch(cache)
    skill = folder / NAME
    dest = skill / "bin/windows-x64"
    runtime = dest / "runtime"
    runtime.mkdir(parents=True)
    with zipfile.ZipFile(py) as z:
        z.extractall(runtime)
    site = runtime / "site-packages"
    for wheel in wheels:
        unpack(wheel, site)
    (runtime / "python312._pth").write_text(
        "python312.zip\n.\nsite-packages\n../../../engine\n", encoding="ascii"
    )
    copy_sources(skill)
    vc = _get_vc_env("x86_amd64")
    redist = next((Path(vc["vctoolsredistdir"]) / "x64").glob("Microsoft.VC*.CRT"))
    for filename in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copyfile(redist / filename, runtime / filename)
    # Load extension dependencies next to the modules, even on machines without a global VC runtime.
    shutil.copyfile(redist / "msvcp140.dll", site / "msvcp140.dll")
    env = {**os.environ, **{k.upper(): v for k, v in vc.items()}}
    subprocess.run(
        [
            shutil.which("cl.exe", path=vc["path"]) or "cl.exe",
            "/nologo",
            "/O2",
            "/MT",
            "/utf-8",
            "/W3",
            str(HERE / "launcher.c"),
            "/Fe:" + str(dest / "craft.exe"),
            "/link",
            "/DYNAMICBASE",
            "/NXCOMPAT",
            "/Brepro",
        ],
        env=env,
        cwd=folder,
        check=True,
    )
    subprocess.run([dest / "craft.exe", "doctor"], cwd=folder, check=True)
    return skill


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, default=ROOT / "build" / "cache")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    a = parser.parse_args()
    if (
        sys.platform != "win32"
        or sys.version_info[:2] != (3, 12)
        or sys.maxsize < 2**32
    ):
        parser.error("Use 64-bit CPython 3.12 on Windows x64")
    out = a.out.resolve()
    out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        root = Path(tmp)
        skill = build(root, a.cache.resolve())
        final = root / RELEASE
        with zipfile.ZipFile(final, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for p in sorted(skill.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    z.write(p, p.relative_to(root).as_posix())
        final.replace(out / RELEASE)
    with (out / RELEASE).open("rb") as src:
        sha = hashlib.file_digest(src, "sha256").hexdigest()
    (out / "SHA256SUMS.txt").write_text(f"{sha}  {RELEASE}\n", encoding="ascii")
    print(out / RELEASE, sha)


if __name__ == "__main__":
    main()

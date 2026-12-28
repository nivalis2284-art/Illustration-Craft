"""Optional local installer. Execute only when an installation is requested."""

import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


def main():
    source = Path(__file__).resolve().parents[1]
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
    target = home / "skills" / "illustration-craft"
    if source == target.resolve():
        print("Already installed:", source)
        return
    if target.resolve().is_relative_to(source) or source.is_relative_to(
        target.resolve()
    ):
        raise ValueError("Extract the package outside of the installed skill first")
    exe = Path("bin/windows-x64/craft.exe")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and (target.is_symlink() or not (target / "SKILL.md").is_file()):
        raise ValueError("Unrecognized existing directory: " + str(target))
    with TemporaryDirectory(dir=home) as tmp:
        stage = Path(tmp) / "package"
        shutil.copytree(
            source, stage, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )
        subprocess.run([stage / exe, "doctor"], check=True)
        backup = None
        if target.exists():
            backup = home / "backups" / ("illustration-craft-" + uuid4().hex[:10])
            backup.parent.mkdir(parents=True, exist_ok=True)
            target.rename(backup)
            print("Previous version:", backup)
        try:
            stage.rename(target)
        except OSError:
            if backup:
                backup.rename(target)
            raise
    print("Installed:", target)
    print("Open a new Codex conversation to use $illustration-craft.")


if __name__ == "__main__":
    main()

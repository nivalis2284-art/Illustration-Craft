"""Run the checkout without a global installation."""
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent / "engine"))
    from illustration_craft.__main__ import main

    raise SystemExit(main())

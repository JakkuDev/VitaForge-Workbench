"""Run the portable, offline desktop regression suite on a clean checkout."""
import importlib.util
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE / "deps"))

if importlib.util.find_spec("pefile") is None:
    print("Missing pefile. Follow vitaforge/README.md for the dependency setup.", file=sys.stderr)
    raise SystemExit(2)

suite = unittest.defaultTestLoader.discover(str(HERE / "tests"), top_level_dir=str(ROOT))
raise SystemExit(0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1)

"""Make bridle_host importable when pytest runs from the repo root (scripts/test.sh)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

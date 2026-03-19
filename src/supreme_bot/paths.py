"""Project layout: code in src/supreme_bot, data in project root data/."""
from __future__ import annotations

import os

# supreme-bot/src/supreme_bot/paths.py -> package -> src -> project root
_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.dirname(_PACKAGE_DIR)
PROJECT_ROOT = os.path.dirname(_SRC_DIR)
DATA_DIR = os.path.join(PROJECT_ROOT, "data")

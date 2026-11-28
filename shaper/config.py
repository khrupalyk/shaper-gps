"""Pinned files and application root shared by the serving processes."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(os.environ.get('SHAPER_ROOT', Path(__file__).resolve().parents[1])).resolve()
SERVICE_LOCK = json.loads((Path(__file__).parent/'data/service.lock.json').read_text())
QWEN = SERVICE_LOCK['interpreter']
IMAGE_PROFILE = SimpleNamespace(**SERVICE_LOCK['image_profile'])

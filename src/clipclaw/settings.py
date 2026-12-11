"""Load and save user settings as JSON."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields

from . import paths

QUALITY_BEST = "best"
QUALITY_MP4 = "mp4"
VERTICAL_ROTATE = "rotate"
VERTICAL_PILLARBOX = "pillarbox"


@dataclass
class Settings:
    output_dir: str = ""
    convert_1080p50: bool = True
    quality: str = QUALITY_BEST
    vertical: str = VERTICAL_ROTATE
    feedback_name: str = ""

    def __post_init__(self) -> None:
        if not self.output_dir:
            self.output_dir = str(paths.default_download_dir())
        if self.quality not in (QUALITY_BEST, QUALITY_MP4):
            self.quality = QUALITY_BEST
        if self.vertical not in (VERTICAL_ROTATE, VERTICAL_PILLARBOX):
            self.vertical = VERTICAL_ROTATE


def _file():
    return paths.config_dir() / "settings.json"


def load() -> Settings:
    try:
        raw = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    known = {f.name for f in fields(Settings)}
    return Settings(**{k: v for k, v in raw.items() if k in known})


def save(settings: Settings) -> None:
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")

"""The choices on the menu, remembered between runs in settings.json."""

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .engine import LEVELS, ROOT



def _settings_path():
    """Next to the game, or in your Windows profile for the installed app, so updates keep it."""
    if not getattr(sys, "frozen", False):
        return ROOT / "settings.json"
    folder = Path(os.environ.get("APPDATA") or Path.home()) / "Chess"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass  # settings just won't be remembered
    return folder / "settings.json"


PATH = _settings_path()
CORES = os.cpu_count() or 1
MAX_NAME = 16

# Every allowed value, in the order the menu steps through them.
CHOICES = {
    "opponent": ["stockfish", "teaching", "same computer", "host lan", "join lan"],
    "color": ["white", "black", "random"],
    "level": [level.name for level in LEVELS],
    "think_time": [0.1, 0.5, 1.0, 2.0, 5.0, 10.0],
    "threads": [n for n in (1, 2, 4, 8, 16, 32) if n <= CORES],
    "hash_mb": [16, 64, 128, 256, 512, 1024],
    "show_eval": [False, True],
    "chess960": [False, True],
    "theme": ["light", "dark"],
}


def clean_name(text):
    """A safe, short player name from anything typed or received."""
    text = text if isinstance(text, str) else ""
    text = "".join(c for c in text[:200] if c.isprintable())
    return text.strip()[:MAX_NAME].strip() or "Player"


@dataclass
class Settings:
    opponent: str = "stockfish"
    color: str = "white"
    level: str = "Casual"
    think_time: float = 1.0
    threads: int = min(2, CORES)
    hash_mb: int = 128
    show_eval: bool = False
    chess960: bool = False
    theme: str = "light"
    player_name: str = "Player"  # shown to LAN opponents

    def step(self, name, amount):
        choices = CHOICES[name]
        index = choices.index(getattr(self, name)) + amount
        setattr(self, name, choices[index % len(choices)])

    def set_name(self, text):
        self.player_name = clean_name(text)

    def level_info(self):
        return next(level for level in LEVELS if level.name == self.level)

    def save(self, path=PATH):
        try:
            path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        except OSError:
            pass  # playing matters more than remembering the menu

    @classmethod
    def load(cls, path=PATH):
        settings = cls()
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return settings
        if isinstance(saved, dict):
            settings.set_name(saved.get("player_name"))
            for field in fields(cls):
                if field.name in CHOICES and saved.get(field.name) in CHOICES[field.name]:
                    setattr(settings, field.name, saved[field.name])
        return settings


import sys
from pathlib import Path


def _tts_root() -> Path:
    home = Path.home()

    if sys.platform == "darwin":
        return home / "Library" / "Tabletop Simulator"

    if sys.platform.startswith("linux"):
        return home / ".local" / "share" / "Tabletop Simulator"

    # Windows (and anything else)
    return home / "Documents" / "My Games" / "Tabletop Simulator"


def find_installation():
    tts = _tts_root()

    if not tts.exists():
        raise FileNotFoundError(
            f"Could not locate Tabletop Simulator data folder.\n"
            f"Expected: {tts}"
        )

    return {
        "root": tts,

        "workshop": tts / "Mods" / "Workshop",

        "images": tts / "Mods" / "Images",

        "models": tts / "Mods" / "Models",

        "pdf": tts / "Mods" / "PDF",

        "saves": tts / "Saves",

        "saved_objects": tts / "Saves" / "Saved Objects",
    }


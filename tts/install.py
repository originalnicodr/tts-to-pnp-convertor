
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

    paths = {
        "root": tts,
        "workshop": tts / "Mods" / "Workshop",
        "images": tts / "Mods" / "Images",
        "models": tts / "Mods" / "Models",
        "pdf": tts / "Mods" / "PDF",
        "saves": tts / "Saves",
        "saved_objects": tts / "Saves" / "Saved Objects",
    }

    created = []
    for key, p in paths.items():
        if not p.exists():
            p.mkdir(parents=True, exist_ok=True)
            created.append(str(p))

    if created:
        print("Created TTS data folders:")
        for p in created:
            print(f"  {p}")
        print()

    return paths


from pathlib import Path

def find_installation():
    docs = Path.home() / "Documents"

    tts = docs / "My Games" / "Tabletop Simulator"

    if not tts.exists():
        raise FileNotFoundError(
            "Could not locate Tabletop Simulator."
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

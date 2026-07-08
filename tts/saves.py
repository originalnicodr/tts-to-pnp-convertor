from pathlib import Path

IGNORED = {
    "SaveFileInfos.json",
    "WorkshopFileInfos.json",
    "steam_autocloud.vdf",
}


def list_workshop(workshop_dir: Path):
    return sorted(
        f
        for f in workshop_dir.glob("*.json")
        if f.name not in IGNORED
    )


def list_saves(save_dir: Path):
    return sorted(
        f
        for f in save_dir.glob("*.json")
        if f.name not in IGNORED
    )


def list_saved_objects(path: Path):
    if not path.exists():
        return []

    return sorted(path.glob("*.json"))

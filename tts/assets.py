from pathlib import Path
from urllib.parse import urlparse

from .models import Game


def sanitize_url(url: str) -> str:

    return "".join(ch for ch in url if ch.isalnum())


def asset_lookup_keys(url: str):

    parsed = urlparse(url)
    segments = [segment for segment in parsed.path.split("/") if segment]
    keys = [sanitize_url(url).lower()]

    if segments:
        keys.append("".join(ch for ch in parsed.path if ch.isalnum()).lower())
        keys.append("".join(ch for ch in segments[-1] if ch.isalnum()).lower())

    if len(segments) >= 2:
        keys.append("".join(ch for ch in "".join(segments[-2:]) if ch.isalnum()).lower())

    if len(segments) >= 3:
        keys.append("".join(ch for ch in "".join(segments[-3:]) if ch.isalnum()).lower())

    unique_keys = []

    for key in keys:

        if key and key not in unique_keys:
            unique_keys.append(key)

    return unique_keys


class AssetResolver:

    def __init__(self, install):

        self.install = install
        self._files = {}

    def resolve_game(self, game: Game):

        resolved = 0
        missing = []

        for deck in game.decks:

            for sheet in deck.sheets:
                resolved += self._resolve_asset(sheet.face, [self.install["images"]], missing)
                resolved += self._resolve_asset(sheet.back, [self.install["images"]], missing)

            resolved += self._resolve_asset(deck.face, [self.install["images"]], missing)
            resolved += self._resolve_asset(deck.back, [self.install["images"]], missing)

        for board in game.boards:
            resolved += self._resolve_asset(board.image, [self.install["images"]], missing)

        for tile in game.tiles:
            resolved += self._resolve_asset(tile.image, [self.install["images"]], missing)
            resolved += self._resolve_asset(tile.back, [self.install["images"]], missing)

        for token in game.tokens:
            resolved += self._resolve_asset(token.image, [self.install["images"]], missing)

        for model in game.models:
            resolved += self._resolve_asset(model.mesh, [self.install["models"]], missing)
            resolved += self._resolve_asset(model.texture, [self.install["images"]], missing)

        for manual in game.manuals:
            resolved += self._resolve_asset(manual.pdf, [self.install["pdf"]], missing)

        return {
            "resolved": resolved,
            "missing": missing,
        }

    def _resolve_asset(self, asset, directories, missing):

        if asset is None or asset.url is None:
            return 0

        if asset.local_path is not None and asset.local_path.exists():
            return 0

        local_path = self.find_cached_asset(asset.url, directories)

        if local_path is None:
            missing.append(asset.url)
            return 0

        asset.local_path = local_path
        return 1

    def find_cached_asset(self, url: str, directories: list[Path]):

        lookup_keys = asset_lookup_keys(url)

        for directory in directories:

            if not directory.exists():
                continue

            files = self._directory_files(directory)

            for key in lookup_keys:

                exact = next(
                    (path for path in files if path.name.lower() == key),
                    None,
                )

                if exact is not None:
                    return exact

                prefixed = [path for path in files if path.name.lower().startswith(key)]

                if prefixed:
                    prefixed.sort(key=lambda path: (len(path.name), path.name.lower()))
                    return prefixed[0]

                containing = [path for path in files if key in path.name.lower()]

                if containing:
                    containing.sort(key=lambda path: (len(path.name), path.name.lower()))
                    return containing[0]

        return None

    def _directory_files(self, directory: Path):

        if directory not in self._files:
            self._files[directory] = [path for path in directory.iterdir() if path.is_file()]

        return self._files[directory]

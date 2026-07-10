"""Resolve TTS asset URLs to files already present in the local cache."""

from pathlib import Path
from urllib.parse import urlparse

from .models import Asset, Game


def sanitize_url(url: str) -> str:
    """Strip every non-alphanumeric character from *url*.

    The result is the TTS-compatible cache key used as a filename prefix.
    """

    return "".join(ch for ch in url if ch.isalnum())


def asset_lookup_keys(url: str) -> list[str]:
    """Return candidate cache-key strings for *url*, ordered most-to-least specific.

    TTS names cached files by sanitizing the full URL, but the exact variant
    used has changed across client versions and CDN migrations.  This function
    generates several progressively shorter keys (full URL, path-only, last
    1/2/3 path segments) so the resolver can find files regardless of which
    naming convention was in use when they were cached.
    """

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
    """Resolve TTS asset URLs to files already present in the local TTS cache.

    Pass the dict returned by :func:`~tts.install.find_installation` to the
    constructor, then call :meth:`resolve_game` to populate
    :attr:`~tts.models.Asset.local_path` on every asset in a
    :class:`~tts.models.Game`.
    """

    def __init__(self, install: dict[str, Path]) -> None:
        self.install = install
        self._files: dict[Path, list[Path]] = {}

    def resolve_game(self, game: Game) -> dict[str, int | list[str]]:
        """Attempt to resolve every asset URL in *game* to a local file path.

        Returns a dict with:
        - ``"resolved"``: number of assets successfully located.
        - ``"missing"``: list of URLs that could not be found in the cache.
        """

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

    def _resolve_asset(
        self,
        asset: Asset | None,
        directories: list[Path],
        missing: list[str],
    ) -> int:
        """Try to locate *asset* in the local cache directories.

        Sets ``asset.local_path`` and returns 1 on success.  Appends the URL
        to *missing* and returns 0 if the file cannot be found.
        """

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

    def find_cached_asset(self, url: str, directories: list[Path]) -> Path | None:
        """Search *directories* for a cached file that matches *url*.

        Tries several key variants (see :func:`asset_lookup_keys`) with
        exact-name, prefix, and substring matching.  Returns the best match
        or ``None``.
        """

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

    def _directory_files(self, directory: Path) -> list[Path]:
        """Return all files in *directory*, with results cached per directory path."""

        if directory not in self._files:
            self._files[directory] = [path for path in directory.iterdir() if path.is_file()]

        return self._files[directory]

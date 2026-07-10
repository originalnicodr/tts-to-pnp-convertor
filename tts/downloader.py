"""
Download missing TTS assets from the web and cache them locally.

TTS changed its primary Steam CDN hostname from cloud-3.steamusercontent.com
to steamusercontent-a.akamaihd.net. Save files that were made with the old
client still embed the old URLs, so we normalise them before downloading.
"""

import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from .assets import sanitize_url
from .models import Asset, Game

# ---------------------------------------------------------------------------
# URL normalisation
# ---------------------------------------------------------------------------

_OLD_STEAM_HOST = "cloud-3.steamusercontent.com"
_NEW_STEAM_HOST = "steamusercontent-a.akamaihd.net"


def normalize_url(url: str) -> str:
    """Map deprecated cloud-3 Steam CDN URLs to the current akamaihd CDN."""
    for scheme in ("http", "https"):
        url = url.replace(
            f"{scheme}://{_OLD_STEAM_HOST}/",
            f"https://{_NEW_STEAM_HOST}/",
        )
    return url


# ---------------------------------------------------------------------------
# Content-Type -> file extension
# ---------------------------------------------------------------------------

_CT_EXT: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
    "application/pdf": ".pdf",
    "model/obj": ".obj",
    "text/plain": ".txt",
}


def _ext_for_ct(content_type: str, dest_dir: Path) -> str:
    ct = content_type.split(";")[0].strip().lower()
    ext = _CT_EXT.get(ct, "")
    # Plain-text files going into the Models directory are almost certainly
    # OBJ meshes (e.g. hosted on Pastebin).
    if ext == ".txt" and "model" in dest_dir.name.lower():
        ext = ".obj"
    return ext


# ---------------------------------------------------------------------------
# Cache filename (TTS-compatible)
# ---------------------------------------------------------------------------

def cache_filename(url: str, ext: str) -> str:
    """Return the TTS-compatible cache filename for *url*."""
    return sanitize_url(normalize_url(url)) + ext


# ---------------------------------------------------------------------------
# Single-asset download
# ---------------------------------------------------------------------------

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
}


def download_asset(url: str, dest_dir: Path, timeout: int = 30) -> Path | None:
    """
    Download *url* to *dest_dir* using a TTS-compatible cache filename.

    Returns the saved Path on success, None on any error.
    """
    download_url = normalize_url(url)
    dest_dir.mkdir(parents=True, exist_ok=True)

    try:
        req = urllib.request.Request(download_url, headers=_HEADERS)

        with urllib.request.urlopen(req, timeout=timeout) as resp:

            if resp.status != 200:
                return None

            ct = resp.headers.get("Content-Type", "application/octet-stream")
            ext = _ext_for_ct(ct, dest_dir)
            fname = cache_filename(url, ext)
            dest = dest_dir / fname
            dest.write_bytes(resp.read())

        return dest

    except Exception:
        return None


# ---------------------------------------------------------------------------
# Batch download
# ---------------------------------------------------------------------------

def download_missing_assets(
    game: Game,
    install: dict,
    on_progress: Callable[[str, bool], None] | None = None,
) -> tuple[int, list[str]]:
    """
    Attempt to download every asset in *game* that has no local_path.

    Deduplicates by URL so each remote file is fetched at most once.
    When the same URL is used by multiple assets (e.g. a shared card back),
    the downloaded path is reused for all of them.

    *on_progress(url, success)* is called once per unique URL attempted.

    Returns ``(downloaded_count, still_missing_urls)``.
    """
    downloaded = 0
    still_missing: list[str] = []

    # url -> Path that was downloaded (or None if it failed)
    url_cache: dict[str, Path | None] = {}

    images_dir = install["images"]
    models_dir = install["models"]
    pdf_dir = install["pdf"]

    def try_asset(asset: Asset | None, dest_dir: Path) -> None:
        nonlocal downloaded

        if asset is None or asset.url is None:
            return

        if asset.local_path is not None and asset.local_path.exists():
            return

        url = asset.url

        if url in url_cache:
            # Already attempted; reuse the result.
            path = url_cache[url]
            if path is not None:
                asset.local_path = path
            elif url not in still_missing:
                still_missing.append(url)
            return

        path = download_asset(url, dest_dir)
        url_cache[url] = path

        if path is not None:
            asset.local_path = path
            downloaded += 1
        else:
            still_missing.append(url)

        if on_progress:
            on_progress(url, path is not None)

    for deck in game.decks:
        for sheet in deck.sheets:
            try_asset(sheet.face, images_dir)
            try_asset(sheet.back, images_dir)
        try_asset(deck.face, images_dir)
        try_asset(deck.back, images_dir)

    for board in game.boards:
        try_asset(board.image, images_dir)

    for tile in game.tiles:
        try_asset(tile.image, images_dir)
        try_asset(tile.back, images_dir)

    for token in game.tokens:
        try_asset(token.image, images_dir)

    for model in game.models:
        try_asset(model.mesh, models_dir)
        try_asset(model.texture, images_dir)

    for manual in game.manuals:
        try_asset(manual.pdf, pdf_dir)

    return downloaded, still_missing

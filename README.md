# TTS to PnP Converter

Converts **Tabletop Simulator** workshop mods into print-and-play (PnP) PDFs
and 3D printing files, using only the assets that TTS already cached on your
machine — plus automatic download for anything that is missing.

---

## Requirements

| Dependency | Version |
|---|---|
| Python | 3.10 or newer |
| [Pillow](https://pillow.readthedocs.io/) | 10.0 or newer |

Install dependencies:

```
pip install -r requirements.txt
```

---

## Usage

```
python cli.py
```

The script will:

1. List every game in your TTS Workshop folder.
2. Let you pick one.
3. Show a summary of what was found (decks, boards, tiles, tokens, models, manuals).
4. Resolve all asset URLs against the local TTS image/model cache.
5. Automatically download any assets not yet cached.
6. Ask which types of content you want to export.
7. Ask for PDF options (page size, DPI, card preset, etc.).
8. Write everything to `exports/<game-name>/`.

---

## What gets exported

| Content | Output |
|---|---|
| Card decks | `cards-fronts.pdf` + `cards-backs.pdf` (or `cards-interleaved.pdf`) |
| Game boards | `boards.pdf`|
| Tiles | `tiles.pdf` |
| Tokens | `tokens.pdf` |
| 3-D models | `models/<name>.stl` + `models/<name>.<ext>` texture |
| Model textures | `models/model-textures.pdf` |
| Rulebooks / manuals | Copied directly as PDF |
| Missing assets | `missing-assets.txt` (name + URL for anything that could not be fetched) |

### Card export options

* **Page size**: A3, A4, A5, Letter, Legal, Tabloid
* **Card preset**: Poker, Bridge, Tarot, Euro, Euro Mini, Square, Jumbo — or
  enter custom dimensions. The tool suggests the preset whose aspect ratio
  is closest to your card images.
* **Fit mode** (shown when the preset ratio doesn't match): keep width (default),
  keep height, or stretch.
* **Layout**: separate fronts/backs (centered grid for duplex or glue-and-cut)
  or interleaved front+back pairs.

### Board / tile export options

* Large boards can be **tiled** across multiple pages with configurable overlap.
* The tool automatically rotates the image to the orientation that requires
  the fewest tiles.
* Tiles are **packed** side-by-side. If you supply a TTS → mm scale factor
  (default 25.4 mm/unit) the physical print size is derived from each tile's
  `Transform.scaleX/Z` values in the save file.

### Model export options

* Scale factor (mm per TTS unit, default 1.0 — set to 25.4 for 1 unit = 1 inch).
* The count of identical models is appended as `-x<N>` so you know how many
  copies to print.

---

## TTS installation paths (Windows)

| Cache folder | Path |
|---|---|
| Workshop mods | `Documents\My Games\Tabletop Simulator\Mods\Workshop\` |
| Images | `Documents\My Games\Tabletop Simulator\Mods\Images\` |
| Models | `Documents\My Games\Tabletop Simulator\Mods\Models\` |
| PDFs | `Documents\My Games\Tabletop Simulator\Mods\PDF\` |

The tool reads `find_installation()` in `tts/install.py` to locate these
folders automatically.

---

## Known limitations

* **Built-in TTS pieces** (pawns, dice, checkers, …) use geometry that is
  bundled with the TTS application itself and is not stored in your Documents
  folder. These cannot be exported. The tool reports how many such pieces were
  found but skipped.
* **Expired URLs** — some older mods reference hosting that no longer exists
  (e.g. a deleted Pastebin paste). These will always appear in
  `missing-assets.txt` because there is nothing to download.
* PDF export requires images to be in a format Pillow can open (JPEG, PNG,
  WebP, …). Corrupt or mis-identified cached files are skipped and reported.

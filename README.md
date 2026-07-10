# TTS to PnP Converter

A laregely vibecoded tool that automatically converts **Tabletop Simulator** workshop mods into print-and-play (PnP) PDFs and 3D printing files.

**Tabletop Simulator is not required.** You can download a mod's save file
from a workshop mirror site and feed it directly to this tool — it will
download all referenced assets automatically.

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
python cli.py [SAVE_FILE] [--export-dir DIR] [--dump-images]
```

| Argument | Description |
|---|---|
| `SAVE_FILE` | Path to a TTS save file. When omitted, a browser of your local TTS Workshop folder is shown. |
| `--export-dir DIR` | Root output directory. Defaults to `./exports`. |
| `--dump-images` | Also export every image as an individual file alongside the PDFs (see [Image dump](#image-dump)). |

### Interactive workshop browser (TTS installed)

```
python cli.py
```

Lists every mod in your local TTS Workshop cache, lets you pick one, then
runs the full interactive export flow.

### Direct file (TTS not required)

```
python cli.py path/to/WorkshopUpload
python cli.py path/to/save.json
python cli.py path/to/save.json --export-dir ~/pnp
```

Pass any supported workshop file directly to skip the workshop browser.  All
assets referenced by the save file that are not already cached locally will
be downloaded automatically.

The interactive export flow is the same in both modes:

1. Show a summary (decks, boards, tiles, tokens, models, manuals).
2. Resolve all asset URLs against the local TTS image/model cache.
3. Download anything not yet cached.
4. Ask which types of content to export.
5. Ask for PDF options (page size, DPI, card preset, etc.).
6. Write everything to `<export-dir>/<game-name>/`.

---

## What gets exported

| Content | Output |
|---|---|
| Card decks | `cards-fronts.pdf` + `cards-backs.pdf` (or `cards-interleaved.pdf`) |
| Game boards | `boards.pdf` |
| Tiles | `tiles.pdf` |
| Tokens | `tokens.pdf` |
| 3-D models | `models/<name>.stl` + `models/<name>.<ext>` texture |
| Model textures | `models/model-textures.pdf` |
| Rulebooks / manuals | Copied directly as PDF |
| Individual images | `images/` subtree (with `--dump-images`, see below) |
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

### Image dump

Pass `--dump-images` to write every game image as an individual file in an
`images/` folder inside the export directory.  This is useful when the PDF
layout doesn't suit your printer or you want to print specific cards yourself.

```
exports/<game-name>/
    images/
        cards/<deck-name>/
            0001_x2_front.png   <- card ID 1, needs 2 copies
            0001_x2_back.png
            …
        boards/
            game-mat_x1.jpg
        tiles/
            forest-tile_x1.png
            forest-tile_back_x1.png
        tokens/
            gold-coin_x1.png
        models/
            tower_x3.jpg        <- 3 copies of this model in the scene
```

The `_x{N}` suffix in every filename tells you exactly how many copies to
print.  Duplicate cards (the same face appearing multiple times in a deck)
are written once with the combined count rather than as separate files.

---

## TTS installation paths

The tool detects the correct path automatically based on your operating system.
If the folders do not exist they are created on first run.

| OS | Path |
|---|---|
| Windows | `Documents\My Games\Tabletop Simulator\` |
| macOS | `~/Library/Tabletop Simulator/` |
| Linux | `~/.local/share/Tabletop Simulator/` |

| Cache folder | Subfolder |
|---|---|
| Workshop mods | `Mods\Workshop\` |
| Images | `Mods\Images\` |
| Models | `Mods\Models\` |
| PDFs | `Mods\PDF\` |

---

## Known limitations

* **Built-in TTS pieces** (pawns, dice, checkers, …) use geometry that is
  bundled with the TTS application itself and is not stored in the cache
  folder. These cannot be exported. The tool reports how many such pieces were
  found but skipped.
* **Expired URLs** — some older mods reference hosting that no longer exists
  (e.g. a deleted Pastebin paste). These will always appear in
  `missing-assets.txt` because there is nothing to download.
* PDF export requires images to be in a format Pillow can open (JPEG, PNG,
  WebP, …). Corrupt or mis-identified cached files are skipped and reported.

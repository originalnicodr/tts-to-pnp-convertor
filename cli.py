import argparse
from pathlib import Path

from tts.assets import AssetResolver
from tts.downloader import download_missing_assets
from tts.exporter import CARD_PRESETS
from tts.exporter import PAGE_SIZES_MM
from tts.exporter import PdfExportOptions
from tts.exporter import detect_card_aspect_ratio
from tts.exporter import export_cards
from tts.exporter import export_manuals
from tts.exporter import export_model_textures_pdf
from tts.exporter import export_models_to_stl
from tts.exporter import export_packed_images
from tts.exporter import export_standalone_images
from tts.exporter import dump_images
from tts.exporter import slugify
from tts.exporter import suggest_card_preset
from tts.install import find_installation
from tts.parser import load_save
from tts.saves import list_workshop
from tts.analyzer import analyze

PAPER_SIZE_OPTIONS = list(PAGE_SIZES_MM.keys())


def print_summary(game):

    print()

    print(f"Game: {game.name}")

    print()

    print(f"Decks   : {len(game.decks)}")
    print(f"Boards  : {len(game.boards)}")
    print(f"Tiles   : {len(game.tiles)}")
    print(f"Tokens  : {len(game.tokens)}")
    print(f"Models  : {len(game.models)}")
    print(f"Manuals : {len(game.manuals)}")

    if game.builtin_pieces:
        print(f"Built-in: {game.builtin_pieces} (TTS default pieces — cannot export without TTS game files)")

    print()

    total_cards = sum(deck.card_count for deck in game.decks)

    print(f"Cards   : {total_cards}")

    print()


def prompt_choice(title, options, default_index=1):

    print()
    print(title)
    print()

    for index, label in enumerate(options, start=1):
        suffix = " [default]" if index == default_index else ""
        print(f"{index}) {label}{suffix}")

    print()

    while True:

        raw_value = input("> ").strip()

        if not raw_value:
            return default_index - 1

        try:
            selected = int(raw_value)
        except ValueError:
            continue

        if 1 <= selected <= len(options):
            return selected - 1


def prompt_yes_no(label, default=True):

    suffix = "Y/n" if default else "y/N"

    while True:

        raw_value = input(f"{label} [{suffix}] > ").strip().lower()

        if not raw_value:
            return default

        if raw_value in {"y", "yes"}:
            return True

        if raw_value in {"n", "no"}:
            return False


def prompt_int(label, default):

    while True:

        raw_value = input(f"{label} [{default}] > ").strip()

        if not raw_value:
            return default

        try:
            return int(raw_value)
        except ValueError:
            pass


def prompt_float(label, default):

    while True:

        raw_value = input(f"{label} [{default}] > ").strip()

        if not raw_value:
            return default

        try:
            return float(raw_value)
        except ValueError:
            pass


def prompt_text(label, default):

    raw_value = input(f"{label} [{default}] > ").strip()
    return raw_value or default


def choose_game(paths, source_name):

    if not paths:
        print(f"No {source_name} found.")
        return None

    entries = []

    for path in paths:
        save = load_save(path)
        title = save.get("SaveName") or path.stem
        entries.append((path, title))

    print()
    print(f"Available {source_name}")
    print()

    for index, (_, title) in enumerate(entries, start=1):
        print(f"{index}) {title}")

    print()

    while True:

        raw_value = input("> ").strip()

        try:
            selected = int(raw_value)
        except ValueError:
            continue

        if 1 <= selected <= len(entries):
            return entries[selected - 1][0]


def prompt_card_preset(game):

    card_w_px, card_h_px = detect_card_aspect_ratio(game)
    suggestion = suggest_card_preset(card_w_px, card_h_px)

    print()
    print("Card size preset")
    print()

    preset_names = list(CARD_PRESETS.keys()) + ["Custom"]

    for index, name in enumerate(preset_names, start=1):

        if name == "Custom":
            dims_str = "enter custom dimensions"
        else:
            w, h = CARD_PRESETS[name]
            dims_str = f"{w} x {h} mm"

        hint = "  [suggested]" if name == suggestion else ""
        print(f"{index}) {name} — {dims_str}{hint}")

    print()

    chosen_w, chosen_h = None, None

    while chosen_w is None:

        raw_value = input("> ").strip()

        if not raw_value:
            chosen_w, chosen_h = CARD_PRESETS[suggestion]
            break

        try:
            selected = int(raw_value)
        except ValueError:
            continue

        if 1 <= selected <= len(preset_names):
            name = preset_names[selected - 1]

            if name == "Custom":
                chosen_w = prompt_float("Card width in mm", 63.5)
                chosen_h = prompt_float("Card height in mm", 88.9)
            else:
                chosen_w, chosen_h = CARD_PRESETS[name]

    # Offer a fit-mode choice when the card images have a noticeably
    # different aspect ratio than the selected preset.
    fit_mode = "width"

    if card_w_px and card_h_px and chosen_w and chosen_h:
        img_ar = card_w_px / card_h_px
        preset_ar = chosen_w / chosen_h

        if abs(img_ar - preset_ar) / preset_ar > 0.02:
            print()
            print(f"  Card images are {img_ar:.2f} ratio; preset is {preset_ar:.2f} ratio.")
            fit_idx = prompt_choice(
                "How to fit images into the card slot",
                [
                    "Keep width — center vertically, add white bars if shorter  [default]",
                    "Keep height — center horizontally, add white bars if narrower",
                    "Stretch — fill preset exactly (may distort images)",
                ],
                default_index=1,
            )
            fit_mode = ("width", "height", "stretch")[fit_idx]

    return chosen_w, chosen_h, fit_mode


def prompt_export_targets(game):

    total_cards = sum(deck.card_count for deck in game.decks)
    total_boards = len(game.boards) + len(game.tiles)
    total_tokens = len(game.tokens)
    total_manuals = len(game.manuals)

    selections = {
        "cards": prompt_yes_no(f"[ ] Cards ({total_cards})", default=total_cards > 0),
        "tokens": prompt_yes_no(f"[ ] Tokens ({total_tokens})", default=total_tokens > 0),
        "boards": prompt_yes_no(f"[ ] Boards/Tiles ({total_boards})", default=total_boards > 0),
        "manuals": prompt_yes_no(f"[ ] Manuals/Rulebooks ({total_manuals})", default=total_manuals > 0),
    }

    print()
    print("Export targets")
    print()

    for label, key in (
        ("Cards", "cards"),
        ("Tokens", "tokens"),
        ("Boards", "boards"),
        ("Manuals", "manuals"),
    ):
        marker = "x" if selections[key] else " "
        print(f"[{marker}] {label}")

    print()

    return selections


def prompt_pdf_options(include_cards, include_boards, game=None):

    page_size_index = prompt_choice(
        "PDF page size",
        PAPER_SIZE_OPTIONS,
        default_index=PAPER_SIZE_OPTIONS.index("A4") + 1,
    )
    page_size = PAPER_SIZE_OPTIONS[page_size_index]

    options = PdfExportOptions(
        page_size=page_size,
        dpi=prompt_int("PDF DPI", 300),
        margin_mm=prompt_float("Page margin in mm", 5.0),
        gutter_mm=prompt_float("Gap between items in mm", 0.0),
    )

    if include_cards:
        card_w, card_h, fit_mode = prompt_card_preset(game) if game else (63.5, 88.9, "width")
        options.card_width_mm = card_w
        options.card_height_mm = card_h
        options.card_fit_mode = fit_mode
        options.interleave_for_cutting = prompt_yes_no(
            "Interleave fronts/backs for cut-and-glue (alternates front+back pages per row)",
            default=False,
        )
        if not options.interleave_for_cutting:
            options.mirror_backs = prompt_yes_no("Mirror back pages for duplex printing", default=True)

    if include_boards:
        options.tile_large_images = prompt_yes_no(
            "Tile large images across multiple pages (for boards bigger than one sheet)",
            default=True,
        )
        if options.tile_large_images:
            options.tile_overlap_mm = prompt_float("Tile overlap in mm (for alignment)", 5.0)

    return options


def _collect_failed_assets(game):
    """Return (description, url) for every game asset still missing a local path."""

    items = []

    def _check(label, asset):
        if asset and asset.url and not asset.local_path:
            items.append((label, asset.url))

    for deck in game.decks:
        for sheet in deck.sheets:
            _check(f"Deck '{deck.name}' - face sheet", sheet.face)
            _check(f"Deck '{deck.name}' - back sheet", sheet.back)

    for board in game.boards:
        _check(f"Board '{board.name}'", board.image)

    for tile in game.tiles:
        _check(f"Tile '{tile.name}' - face", tile.image)
        _check(f"Tile '{tile.name}' - back", tile.back)

    for token in game.tokens:
        _check(f"Token '{token.name}'", token.image)

    for model in game.models:
        _check(f"Model '{model.name}' - mesh", model.mesh)
        _check(f"Model '{model.name}' - texture", model.texture)

    for manual in game.manuals:
        _check(f"Manual '{manual.name}'", manual.pdf)

    return items


def export_game(game, install, output_dir: Path, dump_images_flag: bool = False):

    resolver = AssetResolver(install)
    resolution = resolver.resolve_game(game)

    print()
    print(f"Resolved assets: {resolution['resolved']}")

    if resolution["missing"]:
        unique_missing = sorted(set(resolution["missing"]))
        print(f"Missing from local cache: {len(unique_missing)} — attempting download...")
        print()

        attempt_count = [0]
        total = len(unique_missing)

        def _on_progress(url: str, success: bool) -> None:
            attempt_count[0] += 1
            short = url if len(url) <= 70 else "..." + url[-67:]
            status = "OK  " if success else "FAIL"
            print(f"  [{attempt_count[0]:3d}/{total:3d}] {status}  {short}")

        downloaded, still_missing = download_missing_assets(game, install, on_progress=_on_progress)

        print()
        print(f"  Downloaded: {downloaded}  Still missing: {len(set(still_missing))}")
        print()

        resolution["missing"] = still_missing

    targets = prompt_export_targets(game)
    convert_models = prompt_yes_no(
        f"Convert models to STL ({len(game.models)})",
        default=len(game.models) > 0,
    )

    if not any(targets.values()) and not convert_models:
        print()
        print("Nothing selected.")
        return

    pdf_options = prompt_pdf_options(
        include_cards=targets["cards"] or targets["tokens"],
        include_boards=targets["boards"],
        game=game,
    )

    tts_unit_mm = 0.0

    if targets["boards"] and game.tiles:
        tts_unit_mm = prompt_float(
            "TTS units to mm (25.4 = 1 unit is 1 inch, 0 to skip physical sizing)",
            25.4,
        )

    model_scale = 1.0

    if convert_models:
        model_scale = prompt_float("OBJ to STL scale factor", 1.0)

    default_output = output_dir / slugify(game.name)
    export_root = Path(prompt_text("Export directory", str(default_output)))
    export_root.mkdir(parents=True, exist_ok=True)

    outputs = []

    if targets["cards"]:
        card_outputs, missing = export_cards(game, export_root, pdf_options)
        outputs.extend(card_outputs)

        if missing:
            print(f"Skipped card faces/backs: {len(missing)}")

    if targets["tokens"]:
        token_items = [(token.name, token.image) for token in game.tokens]
        token_outputs, missing = export_standalone_images(
            token_items,
            export_root / "tokens.pdf",
            pdf_options,
        )
        outputs.extend(token_outputs)

        if missing:
            print(f"Skipped tokens: {len(missing)}")

    if targets["boards"]:

        # Boards: one per page (scale-to-fit / tiling)
        board_items = [(board.name, board.image) for board in game.boards]

        if board_items:
            board_outputs, missing = export_standalone_images(
                board_items, export_root / "boards.pdf", pdf_options
            )
            outputs.extend(board_outputs)

            if missing:
                print(f"Skipped boards: {len(missing)}")

        # Tiles: packed with physical sizing when available
        tile_items = []

        for tile in game.tiles:
            w_mm = (tile.scale_x * tts_unit_mm) if (tile.scale_x and tts_unit_mm) else None
            h_mm = (tile.scale_z * tts_unit_mm) if (tile.scale_z and tts_unit_mm) else None
            tile_items.append((tile.name, tile.image, w_mm, h_mm))

            if tile.back is not None:
                tile_items.append((f"{tile.name} (back)", tile.back, w_mm, h_mm))

        if tile_items:
            default_max = prompt_float("Max tile size in mm (for packing)", 100.0)
            tile_outputs, missing = export_packed_images(
                tile_items, export_root / "tiles.pdf", pdf_options, default_max
            )
            outputs.extend(tile_outputs)

            if missing:
                print(f"Skipped tiles: {len(missing)}")

    if targets["manuals"]:
        manual_outputs, missing = export_manuals(game, export_root)
        outputs.extend(manual_outputs)

        for path in manual_outputs:
            print(f"Manual: {path}")

        if missing:
            print(f"Skipped manuals: {len(missing)}")

    if convert_models:
        model_outputs, missing = export_models_to_stl(game, export_root, model_scale)
        outputs.extend(model_outputs)

        if missing:
            print(f"Skipped model meshes: {len(missing)} (textures still exported if available)")

        if prompt_yes_no("Create a texture reference PDF for models", default=True):
            tex_outputs, _ = export_model_textures_pdf(
                game.models, export_root / "models", pdf_options, scale_factor=model_scale
            )
            outputs.extend(tex_outputs)

    print()
    print("Export complete")
    print()

    for path in outputs:
        print(path)

    if dump_images_flag:
        images_dir = export_root / "images"
        print()
        print(f"Dumping individual images to: {images_dir}")
        n = dump_images(game, images_dir)
        print(f"  {n} image(s) written.")

    failed = _collect_failed_assets(game)

    if failed:
        print()
        print("Assets that could not be resolved:")
        print()

        for name, _url in failed:
            print(f"  {name}")

        missing_txt = export_root / "missing-assets.txt"

        with open(missing_txt, "w", encoding="utf-8") as fh:
            fh.write(f"Missing assets for: {game.name}\n")
            fh.write("=" * 60 + "\n\n")

            for name, url in failed:
                fh.write(f"{name}\n  {url}\n\n")

        print()
        print(f"Details written to: {missing_txt}")


def main():

    parser = argparse.ArgumentParser(
        prog="tts-to-pnp",
        description="Convert a Tabletop Simulator workshop mod to print-and-play files.",
    )
    parser.add_argument(
        "file",
        nargs="?",
        metavar="WORKSHOP_JSON_FILE",
        help=(
            "Path to a TTS workshop JSON file. "
            "When omitted the local workshop items browser is shown."
        ),
    )
    parser.add_argument(
        "--export-dir",
        metavar="DIR",
        default=None,
        help="Root output directory (default: ./exports).",
    )
    parser.add_argument(
        "--dump-images",
        action="store_true",
        default=False,
        help=(
            "Also copy every individual image (cards cropped from sheets, "
            "boards, tiles, tokens, model textures) to an images/ subfolder "
            "inside the export directory."
        ),
    )
    args = parser.parse_args()

    install = find_installation()

    output_dir = Path(args.export_dir) if args.export_dir else Path.cwd() / "exports"

    if args.file:
        save_path = Path(args.file)

        if not save_path.exists():
            print(f"File not found: {save_path}")
            return

    else:
        saves = list_workshop(install["workshop"])
        save_path = choose_game(saves, "workshop")

        if save_path is None:
            return

    save = load_save(save_path)

    game = analyze(save)

    print_summary(game)

    if prompt_yes_no("Create print/model exports now", default=True):
        export_game(game, install, output_dir, dump_images_flag=args.dump_images)


if __name__ == "__main__":
    main()

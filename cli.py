import argparse
from pathlib import Path

from tts.assets import AssetResolver
from tts.downloader import download_missing_assets
from tts.exporter import CARD_PRESETS
from tts.exporter import PAGE_SIZES_MM
from tts.exporter import PdfExportOptions
from tts.exporter import DeckSizeGroup
from tts.exporter import deck_cell_size
from tts.exporter import export_cards
from tts.exporter import export_manuals
from tts.exporter import export_model_textures_pdf
from tts.exporter import export_models_to_stl
from tts.exporter import export_packed_images
from tts.exporter import export_packed_tile_pairs
from tts.exporter import export_standalone_images
from tts.exporter import dump_images
from tts.exporter import group_decks_by_aspect_ratio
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


def _find_preset_name(w, h):
    """Return the CARD_PRESETS key whose dimensions match (w, h), or None."""

    for name, dims in CARD_PRESETS.items():
        if dims == (w, h):
            return name

    return None


def _next_suggestion(prev_preset_name, ar_suggestion):
    """Return a card-size suggestion for the next group.

    Uses *ar_suggestion* (the AR-based best match) but biases toward the
    next-smaller standard size when *ar_suggestion* is as large or larger
    than the preset chosen for the previous group.
    """

    if prev_preset_name is None or prev_preset_name not in CARD_PRESETS:
        return ar_suggestion

    by_area = sorted(CARD_PRESETS, key=lambda k: CARD_PRESETS[k][0] * CARD_PRESETS[k][1], reverse=True)
    prev_area = CARD_PRESETS[prev_preset_name][0] * CARD_PRESETS[prev_preset_name][1]
    ar_area = CARD_PRESETS[ar_suggestion][0] * CARD_PRESETS[ar_suggestion][1]

    if ar_area < prev_area:
        return ar_suggestion

    # AR suggestion is the same size or larger — suggest the next smaller.
    prev_idx = by_area.index(prev_preset_name)
    next_idx = prev_idx + 1
    return by_area[next_idx] if next_idx < len(by_area) else ar_suggestion


def _find_anchor_deck(decks):
    """Return (deck, preset_name, cell_w_px, cell_h_px) for the deck with TTS
    scale data whose pixel AR best matches any standard card preset, or None."""

    best = None
    best_error = float("inf")

    for deck in decks:
        if not deck.scale_x:
            continue
        cell_w, cell_h = deck_cell_size(deck)
        if not cell_w or not cell_h:
            continue
        preset = suggest_card_preset(cell_w, cell_h)
        pw, ph = CARD_PRESETS[preset]
        ar_error = abs((cell_w / cell_h) - (pw / ph)) / (pw / ph)
        if ar_error < best_error:
            best_error = ar_error
            best = (deck, preset, cell_w, cell_h)

    return best


def _snap_to_preset(w_mm, h_mm, tolerance=0.05):
    """Return the CARD_PRESETS name if (w_mm, h_mm) is within *tolerance* of
    any known preset in both dimensions, otherwise None."""

    for name, (pw, ph) in CARD_PRESETS.items():
        if abs(w_mm - pw) / pw <= tolerance and abs(h_mm - ph) / ph <= tolerance:
            return name
    return None


def _prompt_one_card_preset(suggestion, cell_w_px, cell_h_px):
    """Prompt the user for a card-size preset and fit mode.

    *suggestion* is the pre-selected default preset name.
    *cell_w_px* / *cell_h_px* are the source image cell dimensions used to
    detect aspect-ratio mismatches and offer the fit-mode prompt.
    """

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

    fit_mode = "width"

    if cell_w_px and cell_h_px and chosen_w and chosen_h:
        img_ar = cell_w_px / cell_h_px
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


def prompt_card_groups(game):
    """Detect deck aspect-ratio groups and prompt the user for a card-size
    preset per group.

    Returns a list of :class:`~tts.exporter.DeckSizeGroup`.
    """

    groups = group_decks_by_aspect_ratio(game.decks)
    result = []
    prev_preset_name = None

    for group_index, (group_ar, group_decks) in enumerate(groups):

        total_cards = sum(d.card_count for d in group_decks)

        if len(groups) > 1:
            deck_names = ", ".join(d.name for d in group_decks)
            print()
            print(f"Card size — group {group_index + 1}/{len(groups)}")
            print(f"  Decks : {deck_names}  ({total_cards} cards)")
            if group_ar:
                print(f"  Pixel AR: {group_ar:.3f}")

        cell_w_px, cell_h_px = deck_cell_size(group_decks[0]) if group_decks else (None, None)
        ar_suggestion = suggest_card_preset(cell_w_px, cell_h_px)
        suggestion = _next_suggestion(prev_preset_name, ar_suggestion)

        w, h, fit_mode = _prompt_one_card_preset(suggestion, cell_w_px, cell_h_px)

        prev_preset_name = _find_preset_name(w, h)
        label = prev_preset_name or f"group-{group_index + 1}"

        result.append(DeckSizeGroup(
            label=label,
            deck_ids=frozenset(id(d) for d in group_decks),
            width_mm=w,
            height_mm=h,
            fit_mode=fit_mode,
        ))

    return result, None


def prompt_card_sizes(game):
    """Determine physical card sizes for all decks using TTS scale calibration.

    Finds the deck whose pixel AR best matches a standard preset, uses it as
    an anchor to derive a TTS-unit → mm conversion factor, then auto-calculates
    physical sizes for every other deck.  Presents a summary table with
    per-group override prompts.

    Falls back to :func:`prompt_card_groups` when no deck has both TTS scale
    data and a loaded image.
    """

    anchor_info = _find_anchor_deck(game.decks)

    if anchor_info is None:
        return prompt_card_groups(game)

    anchor_deck, suggested_preset, cell_w, cell_h = anchor_info

    print()
    print(f'Reference deck: "{anchor_deck.name}"  (TTS scale {anchor_deck.scale_x:.3f})')

    w_anchor, h_anchor, fit_mode_default = _prompt_one_card_preset(
        suggested_preset, cell_w, cell_h
    )

    sx_anchor = anchor_deck.scale_x
    sz_anchor = anchor_deck.scale_z or anchor_deck.scale_x
    mm_per_scale_w = w_anchor / sx_anchor
    mm_per_scale_h = h_anchor / sz_anchor

    def _compute_size(deck):
        sx = deck.scale_x or sx_anchor
        sz = deck.scale_z or sz_anchor
        w_raw = sx * mm_per_scale_w
        h_raw = sz * mm_per_scale_h

        # If the deck's image pixel AR differs significantly from the
        # TTS-scale-derived AR the card is a non-standard shape.  Preserve
        # the physical area but reshape the slot to match the image
        # proportions so there is no wasted white space when printing.
        cell_w_d, cell_h_d = deck_cell_size(deck)
        corrected = False
        if cell_w_d and cell_h_d:
            img_ar = cell_w_d / cell_h_d
            computed_ar = w_raw / h_raw
            if abs(img_ar - computed_ar) / computed_ar > 0.10:
                area = w_raw * h_raw
                w_raw = (area * img_ar) ** 0.5
                h_raw = (area / img_ar) ** 0.5
                corrected = True

        return (round(w_raw, 1), round(h_raw, 1), corrected)

    # Group decks sharing the same computed physical size.
    size_to_decks: dict = {}
    size_corrected: dict = {}
    for deck in game.decks:
        w, h, corrected = _compute_size(deck)
        size_to_decks.setdefault((w, h), []).append(deck)
        if corrected:
            size_corrected[(w, h)] = True

    # Mutable group list: [w_mm, h_mm, fit_mode, [deck, ...]]
    groups = sorted(
        [[w, h, fit_mode_default, decks] for (w, h), decks in size_to_decks.items()],
        key=lambda g: g[0] * g[1],
        reverse=True,
    )

    # Summary table with override loop.
    while True:
        print()
        print(f"Computed card sizes  ({mm_per_scale_w:.1f} mm / TTS unit):")
        print()
        for idx, (w, h, fm, group_decks) in enumerate(groups, start=1):
            names = ", ".join(f'"{d.name}"' for d in group_decks)
            total = sum(d.card_count for d in group_decks)
            preset_hint = _snap_to_preset(w, h)
            preset_str = f"  ({preset_hint})" if preset_hint else ""
            ar_note = "  [pixel AR applied]" if size_corrected.get((w, h)) else ""
            print(f"  [{idx}] {names}")
            print(f"       {w} × {h} mm{preset_str}{ar_note}  —  {total} cards")
        print()

        raw = input("Press Enter to accept, or enter a group number to override > ").strip()

        if not raw:
            break

        try:
            override_idx = int(raw)
        except ValueError:
            continue

        if not (1 <= override_idx <= len(groups)):
            continue

        g = groups[override_idx - 1]
        override_names = ", ".join(f'"{d.name}"' for d in g[3])
        print(f'\n  Overriding: {override_names}  (computed: {g[0]} × {g[1]} mm)')
        cell_w_g, cell_h_g = deck_cell_size(g[3][0]) if g[3] else (None, None)
        preset_hint = _snap_to_preset(g[0], g[1]) or suggest_card_preset(cell_w_g, cell_h_g)
        new_w, new_h, new_fm = _prompt_one_card_preset(preset_hint, cell_w_g, cell_h_g)
        g[0], g[1], g[2] = new_w, new_h, new_fm

    # Build final DeckSizeGroup list.
    result = []
    for w, h, fm, group_decks in groups:
        label = _snap_to_preset(w, h) or f"{w}x{h}"
        result.append(DeckSizeGroup(
            label=label,
            deck_ids=frozenset(id(d) for d in group_decks),
            width_mm=w,
            height_mm=h,
            fit_mode=fm,
        ))

    return result, mm_per_scale_w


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

    deck_groups = []
    mm_per_scale_w = None

    if include_cards:
        deck_groups, mm_per_scale_w = prompt_card_sizes(game) if game else ([], None)
        # Store the first group's dimensions as the options default (used as
        # fallback and by any code that reads options.card_width_mm directly).
        if deck_groups:
            first = deck_groups[0]
            options.card_width_mm = first.width_mm
            options.card_height_mm = first.height_mm
            options.card_fit_mode = first.fit_mode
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

    return options, deck_groups, mm_per_scale_w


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

    pdf_options, deck_groups, mm_per_scale_w = prompt_pdf_options(
        include_cards=targets["cards"] or targets["tokens"],
        include_boards=targets["boards"],
        game=game,
    )

    merge_card_groups = False
    if targets["cards"] and len(deck_groups) > 1:
        if not prompt_yes_no(
            f"Separate card PDFs by size group ({len(deck_groups)} groups detected)",
            default=False,
        ):
            merge_card_groups = True

    # Reuse the scale factor derived from card calibration; only prompt if that
    # is unavailable and there are items with TTS scale data to size.
    tts_mm_per_unit = mm_per_scale_w
    if tts_mm_per_unit is None and (
        (targets["boards"] and any(t.scale_x for t in game.tiles)) or
        (targets["tokens"] and any(t.scale_x for t in game.tokens))
    ):
        raw = prompt_float("TTS units to mm (25.4 = 1 unit per inch, 0 to skip)", 25.4)
        tts_mm_per_unit = raw if raw else None

    tile_token_fit_mode = "width"
    if tts_mm_per_unit and (
        (targets["tokens"] and any(t.scale_x for t in game.tokens)) or
        (targets["boards"] and any(t.scale_x for t in game.tiles))
    ):
        fit_idx = prompt_choice(
            "Fit scaled tiles/tokens to physical size",
            [
                "Lock width — height follows image AR  [default]",
                "Lock height — width follows image AR",
                "Stretch — fill exact JSON dimensions (may distort images)",
            ],
            default_index=2,
        )
        tile_token_fit_mode = ("width", "height", "stretch")[fit_idx]

    model_scale = 1.0

    if convert_models:
        default_scale = round(tts_mm_per_unit, 4) if tts_mm_per_unit else 1.0
        model_scale = prompt_float("OBJ to STL scale factor (mm per TTS unit)", default_scale)

    default_output = output_dir / slugify(game.name)
    export_root = Path(prompt_text("Export directory", str(default_output)))
    export_root.mkdir(parents=True, exist_ok=True)

    outputs = []

    if targets["cards"]:
        card_outputs, missing = export_cards(
            game, export_root, pdf_options,
            deck_groups=deck_groups or None,
            merge_groups=merge_card_groups,
        )
        outputs.extend(card_outputs)

        if missing:
            print(f"Skipped card faces/backs: {len(missing)}")

    if targets["tokens"]:
        token_items = [
            (token.name, token.image,
             (token.scale_x * tts_mm_per_unit) if (token.scale_x and tts_mm_per_unit) else None,
             (token.scale_z * tts_mm_per_unit) if (token.scale_z and tts_mm_per_unit) else None)
            for token in game.tokens
        ]
        default_token_max = prompt_float("Max token size in mm (fallback for unsized tokens)", 50.0)
        token_outputs, missing = export_packed_images(
            token_items, export_root / "tokens.pdf", pdf_options, default_token_max,
            fit_mode=tile_token_fit_mode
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
        tile_pair_items = []

        for tile in game.tiles:
            w_mm = (tile.scale_x * tts_mm_per_unit) if (tile.scale_x and tts_mm_per_unit) else None
            h_mm = (tile.scale_z * tts_mm_per_unit) if (tile.scale_z and tts_mm_per_unit) else None
            tile_pair_items.append((tile.name, tile.image, tile.back, w_mm, h_mm))

        if tile_pair_items:
            default_max = prompt_float("Max tile size in mm (for packing)", 100.0)
            tile_outputs, missing = export_packed_tile_pairs(
                tile_pair_items, export_root, pdf_options, default_max,
                fit_mode=tile_token_fit_mode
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

import math
import shutil
from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image, ImageOps
from rectpack import newPacker

PAGE_SIZES_MM = {
    "A3": (297.0, 420.0),
    "A4": (210.0, 297.0),
    "A5": (148.0, 210.0),
    "LETTER": (215.9, 279.4),
    "LEGAL": (215.9, 355.6),
    "TABLOID": (279.4, 431.8),
}


CARD_PRESETS = {
    "Poker":     (63.5,  88.9),
    "Bridge":    (57.15, 88.9),
    "Tarot":     (70.0,  120.0),
    "Euro":      (59.0,  92.0),
    "Euro Mini": (44.0,  68.0),
    "Square":    (70.0,  70.0),
    "Jumbo":     (89.0,  114.0),
}


def detect_card_aspect_ratio(game):

    for deck in game.decks:

        for sheet in deck.sheets:

            if not (sheet.face and sheet.face.local_path and sheet.num_width and sheet.num_height):
                continue

            try:
                with Image.open(sheet.face.local_path) as img:
                    return img.width / sheet.num_width, img.height / sheet.num_height
            except Exception:
                continue

    return None, None


def deck_cell_size(deck):
    """Return the pixel dimensions (w, h) of one card cell for *deck*, or (None, None)."""

    for sheet in deck.sheets:

        if not (sheet.face and sheet.face.local_path and sheet.num_width and sheet.num_height):
            continue

        try:
            with Image.open(sheet.face.local_path) as img:
                return img.width / sheet.num_width, img.height / sheet.num_height
        except Exception:
            continue

    return None, None


def _deck_cell_ar(deck):

    w, h = deck_cell_size(deck)
    return w / h if (w and h) else None


def group_decks_by_aspect_ratio(decks, tolerance: float = 0.05):
    """Group *decks* by card-cell pixel aspect ratio within *tolerance*.

    Returns a list of ``(group_ar, [Deck, ...])``.  Decks whose images are
    not yet available are all collected into a single ``None``-AR group.
    """

    groups = []       # list of [group_ar, [deck, ...]]
    unknown_group = None

    for deck in decks:

        ar = _deck_cell_ar(deck)

        if ar is None:
            if unknown_group is None:
                unknown_group = [None, []]
                groups.append(unknown_group)
            unknown_group[1].append(deck)
            continue

        matched = False

        for group in groups:
            g_ar = group[0]
            if g_ar is not None and abs(ar - g_ar) / g_ar <= tolerance:
                group[1].append(deck)
                matched = True
                break

        if not matched:
            groups.append([ar, [deck]])

    return [(g[0], g[1]) for g in groups]


@dataclass
class DeckSizeGroup:
    """Card-size configuration for a group of decks with a similar aspect ratio."""

    label: str
    deck_ids: frozenset          # frozenset of id(Deck) for decks in this group
    width_mm: float
    height_mm: float
    fit_mode: str = "width"


def suggest_card_preset(card_w, card_h):

    if not card_w or not card_h:
        return "Poker"

    actual_ratio = card_w / card_h

    return min(
        CARD_PRESETS,
        key=lambda k: abs(CARD_PRESETS[k][0] / CARD_PRESETS[k][1] - actual_ratio),
    )


@dataclass
class PdfExportOptions:
    page_size: str = "A4"
    dpi: int = 300
    margin_mm: float = 5.0
    gutter_mm: float = 0.0
    card_width_mm: float = 63.0
    card_height_mm: float = 88.0
    mirror_backs: bool = True
    interleave_for_cutting: bool = False
    tile_large_images: bool = False
    tile_overlap_mm: float = 5.0
    card_fit_mode: str = "width"


def _collect_card_images(decks, cache):
    """Crop front and back card images for every card in *decks*.

    Returns ``(fronts, backs, missing)``.
    """

    fronts = []
    backs = []
    missing = []

    for deck in decks:

        sheets = {sheet.deck_key: sheet for sheet in deck.sheets}

        for card in deck.cards:

            sheet = sheets.get(card.deck_key)

            if sheet is None or sheet.face is None or sheet.face.local_path is None:
                missing.append(f"front:{deck.name}:{card.card_id}")
                continue

            front_image = crop_sheet_card(
                cache=cache,
                path=sheet.face.local_path,
                num_width=sheet.num_width,
                num_height=sheet.num_height,
                column=card.column,
                row=card.row,
                sideways=deck.sideways,
            )

            if front_image is None:
                missing.append(f"front:{deck.name}:{card.card_id}")
                continue

            fronts.append(front_image)

            back_image = load_card_back(cache, deck, sheet, card)

            if back_image is None:
                missing.append(f"back:{deck.name}:{card.card_id}")
                continue

            backs.append(back_image)

    return fronts, backs, missing


def _render_card_group_pdfs(fronts, backs, output_dir: Path, options: PdfExportOptions, suffix: str = ""):
    """Write front/back (or interleaved) PDF(s) for one card-size group.

    *suffix* is appended to the base filename, e.g. ``"-poker"`` →
    ``cards-fronts-poker.pdf``.
    """

    outputs = []

    if not fronts:
        return outputs

    if options.interleave_for_cutting:
        path = output_dir / f"cards-interleaved{suffix}.pdf"
        render_interleaved_card_pdf(fronts, backs, path, options)
        outputs.append(path)
    else:
        fronts_path = output_dir / f"cards-fronts{suffix}.pdf"
        render_card_pdf(fronts, fronts_path, options, mirror_rows=False)
        outputs.append(fronts_path)

        if backs:
            backs_path = output_dir / f"cards-backs{suffix}.pdf"
            render_card_pdf(backs, backs_path, options, mirror_rows=options.mirror_backs)
            outputs.append(backs_path)

    return outputs


def _build_card_group_pages(fronts, backs, options: PdfExportOptions):
    """Build rendered page images for one card-size group without saving to disk.

    Returns ``(front_pages, back_pages)``.  In interleaved mode all pages are
    returned in ``front_pages`` (already alternated front+back) and
    ``back_pages`` is empty.
    """

    if not fronts:
        return [], []

    if options.interleave_for_cutting:
        page_width_px, page_height_px = page_size_px(options)
        margin_px = mm_to_px(options.margin_mm, options.dpi)
        gutter_px = mm_to_px(options.gutter_mm, options.dpi)
        card_width_px = mm_to_px(options.card_width_mm, options.dpi)
        card_height_px = mm_to_px(options.card_height_mm, options.dpi)
        available_width = page_width_px - margin_px * 2
        available_height = page_height_px - margin_px * 2
        columns = max(1, (available_width + gutter_px) // (card_width_px + gutter_px))
        rows = max(1, (available_height + gutter_px) // (card_height_px + gutter_px))
        per_page = columns * rows

        all_pages = []
        for start in range(0, len(fronts), per_page):
            front_chunk = fronts[start : start + per_page]
            back_chunk  = backs[start  : start + per_page]
            all_pages.append(
                render_card_page(front_chunk, page_width_px, page_height_px, margin_px, gutter_px,
                                 card_width_px, card_height_px, columns, rows,
                                 mirror=False, fit_mode=options.card_fit_mode)
            )
            all_pages.append(
                render_card_page(back_chunk, page_width_px, page_height_px, margin_px, gutter_px,
                                 card_width_px, card_height_px, columns, rows,
                                 mirror=options.mirror_backs, fit_mode=options.card_fit_mode)
            )
        return all_pages, []

    front_pages = build_card_pages(fronts, options, mirror_rows=False)
    back_pages  = build_card_pages(backs,  options, mirror_rows=options.mirror_backs)
    return front_pages, back_pages


def export_cards(game, output_dir: Path, options: PdfExportOptions, deck_groups=None, merge_groups: bool = False):
    """Export card PDFs.

    When *deck_groups* is ``None`` or empty, all decks are rendered using the
    global card dimensions stored in *options*.  When *deck_groups* is a list
    of :class:`DeckSizeGroup` objects each group is rendered using its own
    card dimensions.

    When *merge_groups* is ``True`` all groups are combined into a single set
    of output PDFs (each card still printed at its own group size).  When
    ``False`` (default) each group produces its own file with a size suffix.
    """

    cache = ImageCache()

    if not deck_groups:
        fronts, backs, missing = _collect_card_images(game.decks, cache)
        outputs = _render_card_group_pdfs(fronts, backs, output_dir, options)
        return outputs, missing

    outputs = []
    all_missing = []

    if merge_groups:
        all_front_pages = []
        all_back_pages  = []

        for group in deck_groups:

            group_decks = [d for d in game.decks if id(d) in group.deck_ids]
            fronts, backs, missing = _collect_card_images(group_decks, cache)
            all_missing.extend(missing)

            if not fronts:
                continue

            group_options = replace(
                options,
                card_width_mm=group.width_mm,
                card_height_mm=group.height_mm,
                card_fit_mode=group.fit_mode,
            )

            fp, bp = _build_card_group_pages(fronts, backs, group_options)
            all_front_pages.extend(fp)
            all_back_pages.extend(bp)

        if all_front_pages:
            if options.interleave_for_cutting:
                path = output_dir / "cards-interleaved.pdf"
                save_pdf(all_front_pages, path, options.dpi)
                outputs.append(path)
            else:
                fronts_path = output_dir / "cards-fronts.pdf"
                save_pdf(all_front_pages, fronts_path, options.dpi)
                outputs.append(fronts_path)
                if all_back_pages:
                    backs_path = output_dir / "cards-backs.pdf"
                    save_pdf(all_back_pages, backs_path, options.dpi)
                    outputs.append(backs_path)

        return outputs, all_missing

    use_suffix = len(deck_groups) > 1

    for group in deck_groups:

        group_decks = [d for d in game.decks if id(d) in group.deck_ids]
        fronts, backs, missing = _collect_card_images(group_decks, cache)
        all_missing.extend(missing)

        if not fronts:
            continue

        group_options = replace(
            options,
            card_width_mm=group.width_mm,
            card_height_mm=group.height_mm,
            card_fit_mode=group.fit_mode,
        )

        suffix = f"-{slugify(group.label)}" if use_suffix else ""
        outputs.extend(_render_card_group_pdfs(fronts, backs, output_dir, group_options, suffix=suffix))

    return outputs, all_missing


def export_standalone_images(items, output_path: Path, options: PdfExportOptions):

    cache = ImageCache()
    pages = []
    page_width_px, page_height_px = page_size_px(options)
    margin_px = mm_to_px(options.margin_mm, options.dpi)
    max_width = page_width_px - margin_px * 2
    max_height = page_height_px - margin_px * 2
    missing = []

    for name, asset in items:

        if asset is None or asset.local_path is None:
            missing.append(name)
            continue

        try:
            image = cache.load(asset.local_path)
        except Exception:
            missing.append(name)
            continue

        if options.tile_large_images and (
            image.width > max_width or image.height > max_height
        ):
            pages.extend(tile_image_to_pages(image, options))
        else:
            prepared = fit_image_to_page(image, max_width, max_height)
            page = Image.new("RGB", (page_width_px, page_height_px), "white")
            x = (page_width_px - prepared.width) // 2
            y = (page_height_px - prepared.height) // 2
            page.paste(prepared, (x, y), prepared if prepared.mode == "RGBA" else None)
            pages.append(page)

    if pages:
        save_pdf(pages, output_path, options.dpi)

    return ([output_path] if pages else []), missing


def export_manuals(game, output_dir: Path):

    outputs = []
    missing = []

    for index, manual in enumerate(game.manuals, start=1):

        if manual.pdf is None or manual.pdf.local_path is None:
            missing.append(manual.name or f"Manual {index}")
            continue

        suffix = manual.pdf.local_path.suffix.lower() or ".pdf"
        dest = output_dir / f"{slugify(manual.name or f'manual-{index}')}{suffix}"
        shutil.copy2(manual.pdf.local_path, dest)
        outputs.append(dest)

    return outputs, missing


def export_packed_images(items, output_path: Path, options, default_item_max_mm: float = 100.0, fit_mode: str = "width"):

    page_w, page_h = page_size_px(options)
    margin = mm_to_px(options.margin_mm, options.dpi)
    gutter = mm_to_px(options.gutter_mm, options.dpi)
    default_max_px = mm_to_px(default_item_max_mm, options.dpi)

    cache = ImageCache()
    missing = []
    prepared = []

    for item in items:

        name = item[0]
        asset = item[1]
        w_mm = item[2] if len(item) > 2 else None
        h_mm = item[3] if len(item) > 3 else None

        if asset is None or asset.local_path is None:
            missing.append(name)
            continue

        try:
            img = cache.load(asset.local_path).convert("RGB")
        except Exception:
            missing.append(name)
            continue

        if w_mm is not None and h_mm is not None:
            target_w = max(1, mm_to_px(w_mm, options.dpi))
            target_h = max(1, mm_to_px(h_mm, options.dpi))
            img_ar = img.width / img.height
            if fit_mode == "height":
                new_w = max(1, round(target_h * img_ar))
                scaled = img.resize((new_w, target_h), Image.Resampling.LANCZOS)
            elif fit_mode == "stretch":
                scaled = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
            else:  # "width"
                new_h = max(1, round(target_w / img_ar))
                scaled = img.resize((target_w, new_h), Image.Resampling.LANCZOS)
        else:
            scaled = ImageOps.contain(
                img, (default_max_px, default_max_px), Image.Resampling.LANCZOS
            )
        prepared.append(scaled)

    pages = []
    prepared.sort(
        key=lambda img: img.width * img.height,
        reverse=True,
    )

    for placements in pack_images(prepared, page_w, page_h, margin, gutter):

        page = Image.new("RGB", (page_w, page_h), "white")

        for _rid, img, x, y, rotated in placements:

            if rotated:
                img = img.rotate(90, expand=True)

            page.paste(img, (x, y))

        pages.append(page)

    if pages:
        save_pdf(pages, output_path, options.dpi)

    return ([output_path] if pages else []), missing


def export_packed_tile_pairs(items, output_dir: Path, options: PdfExportOptions,
                             default_item_max_mm: float = 100.0, fit_mode: str = "width"):
    """Pack tile fronts with rectpack and generate aligned back pages at the same positions.

    items: (name, front_asset, back_asset_or_None, w_mm, h_mm)
    """

    page_w, page_h = page_size_px(options)
    margin = mm_to_px(options.margin_mm, options.dpi)
    gutter = mm_to_px(options.gutter_mm, options.dpi)
    default_max_px = mm_to_px(default_item_max_mm, options.dpi)

    cache = ImageCache()
    missing = []
    fronts = []
    backs = []

    for item in items:

        name       = item[0]
        front_asset = item[1]
        back_asset  = item[2] if len(item) > 2 else None
        w_mm        = item[3] if len(item) > 3 else None
        h_mm        = item[4] if len(item) > 4 else None

        if front_asset is None or front_asset.local_path is None:
            missing.append(name)
            continue

        try:
            front_img = cache.load(front_asset.local_path).convert("RGB")
        except Exception:
            missing.append(name)
            continue

        if w_mm is not None and h_mm is not None:
            target_w = max(1, mm_to_px(w_mm, options.dpi))
            target_h = max(1, mm_to_px(h_mm, options.dpi))
            img_ar = front_img.width / front_img.height
            if fit_mode == "height":
                new_w = max(1, round(target_h * img_ar))
                scaled_front = front_img.resize((new_w, target_h), Image.Resampling.LANCZOS)
            elif fit_mode == "stretch":
                scaled_front = front_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
            else:  # "width"
                new_h = max(1, round(target_w / img_ar))
                scaled_front = front_img.resize((target_w, new_h), Image.Resampling.LANCZOS)
        else:
            scaled_front = ImageOps.contain(
                front_img, (default_max_px, default_max_px), Image.Resampling.LANCZOS
            )

        fronts.append(scaled_front)

        if back_asset is not None and back_asset.local_path is not None:
            try:
                back_img = cache.load(back_asset.local_path).convert("RGB")
                backs.append(back_img.resize(scaled_front.size, Image.Resampling.LANCZOS))
            except Exception:
                missing.append(f"{name} (back)")
                backs.append(None)
        else:
            backs.append(None)

    if not fronts:
        return [], missing

    # Sort by area largest-first, keeping fronts and backs in sync.
    order  = sorted(range(len(fronts)),
                    key=lambda i: fronts[i].width * fronts[i].height,
                    reverse=True)
    fronts = [fronts[i] for i in order]
    backs  = [backs[i]  for i in order]

    any_backs = any(b is not None for b in backs)

    front_page_placements = pack_images(fronts, page_w, page_h, margin, gutter)

    outputs     = []
    front_pages = []
    back_pages  = []

    for placements in front_page_placements:

        front_page = Image.new("RGB", (page_w, page_h), "white")
        back_page  = Image.new("RGB", (page_w, page_h), "white")
        has_backs  = False

        for rid, img, x, y, rotated in placements:

            if rotated:
                img = img.rotate(90, expand=True)
            front_page.paste(img, (x, y))

            back_img = backs[rid]
            if back_img is None:
                continue

            has_backs = True
            if rotated:
                back_img = back_img.rotate(90, expand=True)

            if options.mirror_backs:
                # Mirror x-axis so the page aligns when flipped for duplex printing.
                bx = page_w - x - back_img.width
                back_page.paste(back_img, (bx, y))
            else:
                back_page.paste(back_img, (x, y))

        if options.interleave_for_cutting:
            front_pages.append(front_page)
            if any_backs:
                front_pages.append(back_page)
        else:
            front_pages.append(front_page)
            if has_backs:
                back_pages.append(back_page)

    if options.interleave_for_cutting:
        path = output_dir / "tiles-interleaved.pdf"
        save_pdf(front_pages, path, options.dpi)
        outputs.append(path)
    else:
        if front_pages:
            fronts_path = output_dir / "tiles-fronts.pdf"
            save_pdf(front_pages, fronts_path, options.dpi)
            outputs.append(fronts_path)
        if back_pages:
            backs_path = output_dir / "tiles-backs.pdf"
            save_pdf(back_pages, backs_path, options.dpi)
            outputs.append(backs_path)

    return outputs, missing


def pack_images(prepared, page_w, page_h, margin, gutter):

    usable_w = page_w - 2 * margin
    usable_h = page_h - 2 * margin

    packer = newPacker(
        rotation=True,
    )

    images = {}

    for rid, img in enumerate(prepared):
        images[rid] = img

        packer.add_rect(
            img.width + gutter,
            img.height + gutter,
            rid=rid,
        )

    packer.add_bin(
        usable_w,
        usable_h,
        count=len(prepared),
    )

    packer.pack()

    pages = {}

    for bin_index, x, y, w, h, rid in packer.rect_list():

        img = images[rid]

        # rectpack swaps width/height when rotated.
        rotated = (
            w == img.height + gutter and
            h == img.width + gutter
        )

        pages.setdefault(bin_index, []).append(
            (
                rid,
                img,
                margin + x,
                margin + y,
                rotated,
            )
        )

    return [pages[i] for i in sorted(pages)]

def compute_obj_bounds(obj_path: Path, scale_factor: float):

    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    found = False

    with open(obj_path, "r", encoding="utf8", errors="ignore") as handle:

        for raw_line in handle:

            if not raw_line.startswith("v "):
                continue

            parts = raw_line.split()

            if len(parts) < 4:
                continue

            x = float(parts[1]) * scale_factor
            y = float(parts[2]) * scale_factor
            z = float(parts[3]) * scale_factor
            min_x = min(min_x, x); max_x = max(max_x, x)
            min_y = min(min_y, y); max_y = max(max_y, y)
            min_z = min(min_z, z); max_z = max(max_z, z)
            found = True

    if not found:
        return None

    return (max_x - min_x, max_y - min_y, max_z - min_z)


def export_model_textures_pdf(models, output_dir: Path, options, scale_factor: float = 0.0):

    items = []

    for model in models:

        if model.texture is None or model.texture.local_path is None:
            continue

        mesh_available = model.mesh is not None and model.mesh.local_path is not None
        w_mm, h_mm = None, None

        if scale_factor > 0 and mesh_available:

            bounds = compute_obj_bounds(model.mesh.local_path, scale_factor)

            if bounds:
                dims = sorted(bounds, reverse=True)
                w_mm, h_mm = dims[0], dims[1]

        label = model.name or "model"

        # For models with no exportable mesh, repeat the texture so the user
        # can print and cut out 2-D tokens instead.
        repeat = model.count if not mesh_available else 1

        for copy_index in range(repeat):
            suffix = f" ({copy_index + 1}/{repeat})" if repeat > 1 else ""
            items.append((label + suffix, model.texture, w_mm, h_mm))

    if not items:
        return [], []

    return export_packed_images(items, output_dir / "model-textures.pdf", options)


def export_models_to_stl(game, output_dir: Path, scale_factor: float):

    model_dir = output_dir / "models"
    model_dir.mkdir(parents=True, exist_ok=True)

    outputs = []
    missing = []

    # Pre-compute unique slugified base names so that models with the same
    # display name (e.g. the generic "Model") don't overwrite each other.
    base_names = [
        slugify(m.name or f"model-{i}") for i, m in enumerate(game.models, 1)
    ]
    name_counts: dict[str, int] = {}
    for n in base_names:
        name_counts[n] = name_counts.get(n, 0) + 1

    occurrence: dict[str, int] = {}
    unique_bases: list[str] = []
    for n in base_names:
        if name_counts[n] > 1:
            occurrence[n] = occurrence.get(n, 0) + 1
            unique_bases.append(f"{n}-{occurrence[n]}")
        else:
            unique_bases.append(n)

    for model, base_name in zip(game.models, unique_bases):

        model_name = f"{base_name}-x{model.count}" if model.count > 1 else base_name

        if model.mesh is None or model.mesh.local_path is None:
            missing.append(model.name or base_name)
        else:
            stl_path = model_dir / f"{model_name}.stl"
            convert_obj_to_stl(model.mesh.local_path, stl_path, scale_factor)
            outputs.append(stl_path)

        if model.texture is not None and model.texture.local_path is not None:
            texture_path = model_dir / f"{model_name}{model.texture.local_path.suffix.lower()}"
            shutil.copy2(model.texture.local_path, texture_path)
            outputs.append(texture_path)

    return outputs, missing


def dump_images(game, output_dir: Path) -> int:
    """Copy every individual game image to *output_dir* as plain PNG/image files.

    The print-copy count is embedded in each filename as ``_x{N}`` so it is
    clear how many copies of each image need to be printed.  Duplicate cards
    (same face position in a deck sheet) are saved once with the combined count
    rather than as separate files.

    Directory layout::

        output_dir/
            cards/
                <deck-name>/
                    0001_x2_front.png
                    0001_x2_back.png
                    …
            boards/
                <board-name>_x1.<ext>
                …
            tiles/
                <tile-name>_x1.<ext>
                <tile-name>_back_x1.<ext>
                …
            tokens/
                <token-name>_x1.<ext>
                …
            models/
                <model-name>_x{count}.<ext>
                …

    Returns the total number of files written.
    """
    from collections import Counter

    cache = ImageCache()
    count = 0

    # --- Cards (cropped from sprite sheets, deduplicated with copy count) ----
    for deck in game.decks:
        deck_name: str = slugify(deck.name)
        # Some games have a deck named "Con" which is a reserved keyword in Windows, so we rename it to avoid issues.
        if deck_name.lower() == "con":
            deck_name += "_"
        deck_dir = output_dir / "cards" / deck_name
        deck_dir.mkdir(parents=True, exist_ok=True)
        sheets = {sheet.deck_key: sheet for sheet in deck.sheets}

        copy_counts: Counter = Counter(
            (card.deck_key, card.column, card.row) for card in deck.cards
        )
        seen_keys: set = set()

        for card in deck.cards:
            sheet = sheets.get(card.deck_key)
            if sheet is None:
                continue

            face_key = (card.deck_key, card.column, card.row)
            if face_key in seen_keys:
                continue
            seen_keys.add(face_key)

            copies = copy_counts[face_key]
            name_base = f"{card.card_id:04d}_x{copies}"

            if sheet.face and sheet.face.local_path:
                try:
                    img = crop_sheet_card(
                        cache,
                        sheet.face.local_path,
                        sheet.num_width,
                        sheet.num_height,
                        card.column,
                        card.row,
                        deck.sideways,
                    )
                    if img:
                        img.save(deck_dir / f"{name_base}_front.png")
                        count += 1
                except Exception:
                    pass

            if sheet.back and sheet.back.local_path:
                try:
                    img = load_card_back(cache, deck, sheet, card)
                    if img:
                        img.save(deck_dir / f"{name_base}_back.png")
                        count += 1
                except Exception:
                    pass

    # --- Boards --------------------------------------------------------------
    board_counts = Counter(
        (board.image.url if board.image else None) for board in game.boards
    )
    seen_board_urls: set = set()
    for board in game.boards:
        url = board.image.url if board.image else None
        if url in seen_board_urls:
            continue
        seen_board_urls.add(url)
        if board.image and board.image.local_path:
            dest_dir = output_dir / "boards"
            dest_dir.mkdir(parents=True, exist_ok=True)
            src = Path(board.image.local_path)
            copies = board_counts[url]
            shutil.copy2(src, dest_dir / (slugify(board.name) + f"_x{copies}" + src.suffix))
            count += 1

    # --- Tiles ---------------------------------------------------------------
    tile_counts = Counter(
        ((tile.image.url if tile.image else None), (tile.back.url if tile.back else None))
        for tile in game.tiles
    )
    seen_tile_keys: set = set()
    for tile in game.tiles:
        key = ((tile.image.url if tile.image else None), (tile.back.url if tile.back else None))
        if key in seen_tile_keys:
            continue
        seen_tile_keys.add(key)
        copies = tile_counts[key]
        dest_dir = output_dir / "tiles"
        dest_dir.mkdir(parents=True, exist_ok=True)
        for asset, face_suffix in ((tile.image, ""), (tile.back, "_back")):
            if asset and asset.local_path:
                src = Path(asset.local_path)
                shutil.copy2(
                    src,
                    dest_dir / (slugify(tile.name) + face_suffix + f"_x{copies}" + src.suffix),
                )
                count += 1

    # --- Tokens --------------------------------------------------------------
    token_counts = Counter(
        (token.image.url if token.image else None) for token in game.tokens
    )
    seen_token_urls: set = set()
    for token in game.tokens:
        url = token.image.url if token.image else None
        if url in seen_token_urls:
            continue
        seen_token_urls.add(url)
        if token.image and token.image.local_path:
            dest_dir = output_dir / "tokens"
            dest_dir.mkdir(parents=True, exist_ok=True)
            src = Path(token.image.local_path)
            copies = token_counts[url]
            shutil.copy2(src, dest_dir / (slugify(token.name) + f"_x{copies}" + src.suffix))
            count += 1

    # --- Model textures ------------------------------------------------------
    for model in game.models:
        if model.texture and model.texture.local_path:
            dest_dir = output_dir / "models"
            dest_dir.mkdir(parents=True, exist_ok=True)
            src = Path(model.texture.local_path)
            copies = model.count if model.count else 1
            shutil.copy2(
                src,
                dest_dir / (slugify(model.name) + f"_x{copies}" + src.suffix),
            )
            count += 1

    return count


def crop_sheet_card(cache, path, num_width, num_height, column, row, sideways):

    if path is None or num_width is None or num_height is None:
        return None

    if column is None or row is None:
        return None

    image = cache.load(path)
    cell_width = image.width / num_width
    cell_height = image.height / num_height
    left = round(column * cell_width)
    top = round(row * cell_height)
    right = round((column + 1) * cell_width)
    bottom = round((row + 1) * cell_height)
    cropped = image.crop((left, top, right, bottom))

    #if sideways:
    #    cropped = cropped.rotate(90, expand=True)

    return cropped


def load_card_back(cache, deck, sheet, card):

    if sheet.back is None or sheet.back.local_path is None:
        return None

    if sheet.unique_back:
        return crop_sheet_card(
            cache=cache,
            path=sheet.back.local_path,
            num_width=sheet.num_width,
            num_height=sheet.num_height,
            column=card.column,
            row=card.row,
            sideways=deck.sideways,
        )

    back = cache.load(sheet.back.local_path).copy()

    #if deck.sideways:
    #    back = back.rotate(90, expand=True)

    return back


def render_card_pdf(images, output_path: Path, options: PdfExportOptions, mirror_rows: bool):

    page_width_px, page_height_px = page_size_px(options)
    pages = build_card_pages(images, options, mirror_rows=mirror_rows)
    save_pdf(pages, output_path, options.dpi)


def render_interleaved_card_pdf(
    fronts: list,
    backs: list,
    output_path: Path,
    options: PdfExportOptions,
):

    page_width_px, page_height_px = page_size_px(options)
    margin_px = mm_to_px(options.margin_mm, options.dpi)
    gutter_px = mm_to_px(options.gutter_mm, options.dpi)
    card_width_px = mm_to_px(options.card_width_mm, options.dpi)
    card_height_px = mm_to_px(options.card_height_mm, options.dpi)
    available_width = page_width_px - margin_px * 2
    available_height = page_height_px - margin_px * 2
    columns = max(1, (available_width + gutter_px) // (card_width_px + gutter_px))
    rows = max(1, (available_height + gutter_px) // (card_height_px + gutter_px))
    per_page = columns * rows

    pages = []

    for start in range(0, len(fronts), per_page):
        front_chunk = fronts[start : start + per_page]
        back_chunk = backs[start : start + per_page]
        pages.append(
            render_card_page(front_chunk, page_width_px, page_height_px, margin_px, gutter_px,
                             card_width_px, card_height_px, columns, rows,
                             mirror=False, fit_mode=options.card_fit_mode)
        )
        pages.append(
            render_card_page(back_chunk, page_width_px, page_height_px, margin_px, gutter_px,
                             card_width_px, card_height_px, columns, rows,
                             mirror=options.mirror_backs, fit_mode=options.card_fit_mode)
        )

    save_pdf(pages, output_path, options.dpi)


def build_card_pages(images, options: PdfExportOptions, mirror_rows: bool):

    page_width_px, page_height_px = page_size_px(options)
    margin_px = mm_to_px(options.margin_mm, options.dpi)
    gutter_px = mm_to_px(options.gutter_mm, options.dpi)
    card_width_px = mm_to_px(options.card_width_mm, options.dpi)
    card_height_px = mm_to_px(options.card_height_mm, options.dpi)
    available_width = page_width_px - margin_px * 2
    available_height = page_height_px - margin_px * 2
    columns = max(1, (available_width + gutter_px) // (card_width_px + gutter_px))
    rows = max(1, (available_height + gutter_px) // (card_height_px + gutter_px))
    per_page = columns * rows

    pages = []

    for start in range(0, len(images), per_page):
        chunk = images[start : start + per_page]
        pages.append(
            render_card_page(chunk, page_width_px, page_height_px, margin_px, gutter_px,
                             card_width_px, card_height_px, columns, rows,
                             mirror=mirror_rows, fit_mode=options.card_fit_mode)
        )

    return pages


def _fit_card_image(image, card_w, card_h, mode):

    img = image.convert("RGB")
    iw, ih = img.size

    if mode == "stretch":
        return img.resize((card_w, card_h), Image.Resampling.LANCZOS)

    if mode == "height":
        new_w = max(1, round(card_h * iw / ih))
        resized = img.resize((new_w, card_h), Image.Resampling.LANCZOS)
    else:  # "width"
        new_h = max(1, round(card_w * ih / iw))
        resized = img.resize((card_w, new_h), Image.Resampling.LANCZOS)

    rw, rh = resized.size

    if rw > card_w:
        x_off = (rw - card_w) // 2
        resized = resized.crop((x_off, 0, x_off + card_w, rh))
        rw = card_w

    if rh > card_h:
        y_off = (rh - card_h) // 2
        resized = resized.crop((0, y_off, rw, y_off + card_h))
        rh = card_h

    canvas = Image.new("RGB", (card_w, card_h), "white")
    canvas.paste(resized, ((card_w - rw) // 2, (card_h - rh) // 2))
    return canvas


def render_card_page(images, page_w, page_h, margin, gutter, card_w, card_h, columns, rows, mirror, fit_mode="width"):

    page = Image.new("RGB", (page_w, page_h), "white")

    # Center the card grid on the page so front and back pages align when overlaid.
    grid_w = columns * card_w + max(0, columns - 1) * gutter
    grid_h = rows * card_h + max(0, rows - 1) * gutter
    x_start = (page_w - grid_w) // 2
    y_start = (page_h - grid_h) // 2

    for index, image in enumerate(images):

        row_index = index // columns
        col_index = index % columns

        if mirror:
            col_index = columns - 1 - col_index

        x = x_start + col_index * (card_w + gutter)
        y = y_start + row_index * (card_h + gutter)
        prepared = _fit_card_image(image, card_w, card_h, fit_mode)
        page.paste(prepared, (x, y))

    return page


def tile_image_to_pages(image: Image.Image, options: PdfExportOptions):

    page_width_px, page_height_px = page_size_px(options)
    margin_px = mm_to_px(options.margin_mm, options.dpi)
    overlap_px = mm_to_px(options.tile_overlap_mm, options.dpi)
    cell_w = page_width_px - margin_px * 2
    cell_h = page_height_px - margin_px * 2

    img = image.convert("RGB")

    # Choose the orientation that requires fewer tiles.
    def tile_count(w, h):
        sx = max(1, cell_w - overlap_px)
        sy = max(1, cell_h - overlap_px)
        return math.ceil(w / sx) * math.ceil(h / sy)

    rotated = img.rotate(90, expand=True)
    if tile_count(rotated.width, rotated.height) < tile_count(img.width, img.height):
        img = rotated

    img_w, img_h = img.size

    step_x = max(1, cell_w - overlap_px)
    step_y = max(1, cell_h - overlap_px)

    tiles_x = math.ceil(img_w / step_x)
    tiles_y = math.ceil(img_h / step_y)
    total = tiles_x * tiles_y

    pages = []

    for ty in range(tiles_y):
        for tx in range(tiles_x):

            src_x = tx * step_x
            src_y = ty * step_y
            src_x2 = min(src_x + cell_w, img_w)
            src_y2 = min(src_y + cell_h, img_h)

            tile = img.crop((src_x, src_y, src_x2, src_y2))
            page = Image.new("RGB", (page_width_px, page_height_px), "white")
            page.paste(tile, (margin_px, margin_px))

            tile_label = f"{chr(ord('A') + ty)}{tx + 1}/{chr(ord('A') + tiles_y - 1)}{tiles_x}"
            _draw_tile_label(page, tile_label, margin_px)

            pages.append(page)

    return pages


def _draw_tile_label(page: Image.Image, label: str, margin_px: int):

    from PIL import ImageDraw

    draw = ImageDraw.Draw(page)
    text_margin = max(2, margin_px // 4)
    draw.text((text_margin, text_margin), label, fill=(180, 180, 180))


def fit_image_to_page(image, max_width, max_height):

    candidate = image.convert("RGBA")
    rotated = candidate.rotate(90, expand=True)

    normal_fit = ImageOps.contain(candidate, (max_width, max_height), Image.Resampling.LANCZOS)
    rotated_fit = ImageOps.contain(rotated, (max_width, max_height), Image.Resampling.LANCZOS)

    normal_area = normal_fit.width * normal_fit.height
    rotated_area = rotated_fit.width * rotated_fit.height

    if rotated_area > normal_area:
        return rotated_fit

    return normal_fit


def save_pdf(pages, output_path: Path, dpi: int):

    if not pages:
        return

    output_path.parent.mkdir(parents=True, exist_ok=True)
    head = pages[0].convert("RGB")
    tail = [page.convert("RGB") for page in pages[1:]]
    head.save(output_path, save_all=True, append_images=tail, resolution=dpi)


def mm_to_px(value_mm: float, dpi: int):

    return max(1, round(value_mm / 25.4 * dpi))


def page_size_px(options: PdfExportOptions):

    width_mm, height_mm = PAGE_SIZES_MM[options.page_size.upper()]
    return mm_to_px(width_mm, options.dpi), mm_to_px(height_mm, options.dpi)


def slugify(value: str):

    cleaned = [ch.lower() if ch.isalnum() else "-" for ch in value.strip()]
    slug = "".join(cleaned).strip("-")

    while "--" in slug:
        slug = slug.replace("--", "-")

    return slug or "export"


class ImageCache:

    def __init__(self):

        self._cache = {}

    def load(self, path: Path):

        if path not in self._cache:
            with Image.open(path) as image:
                self._cache[path] = image.copy()

        return self._cache[path]


def convert_obj_to_stl(obj_path: Path, stl_path: Path, scale_factor: float):

    vertices = []
    triangles = []

    with open(obj_path, "r", encoding="utf8", errors="ignore") as handle:

        for raw_line in handle:

            line = raw_line.strip()

            if not line or line.startswith("#"):
                continue

            if line.startswith("v "):
                _, x, y, z, *rest = line.split()
                vertices.append(
                    (
                        float(x) * scale_factor,
                        float(y) * scale_factor,
                        float(z) * scale_factor,
                    )
                )
                continue

            if not line.startswith("f "):
                continue

            refs = []

            for part in line.split()[1:]:
                vertex_ref = part.split("/")[0]

                if not vertex_ref:
                    continue

                index = int(vertex_ref)

                if index < 0:
                    index = len(vertices) + index + 1

                refs.append(index - 1)

            if len(refs) < 3:
                continue

            for offset in range(1, len(refs) - 1):
                triangles.append((refs[0], refs[offset], refs[offset + 1]))

    if not triangles:
        raise ValueError(f"No faces found in {obj_path}")

    stl_path.parent.mkdir(parents=True, exist_ok=True)

    with open(stl_path, "w", encoding="utf8") as handle:

        handle.write(f"solid {stl_path.stem}\n")

        for first, second, third in triangles:

            normal = face_normal(vertices[first], vertices[second], vertices[third])
            handle.write(
                f"  facet normal {format_float(normal[0])} {format_float(normal[1])} {format_float(normal[2])}\n"
            )
            handle.write("    outer loop\n")

            for vertex_index in (first, second, third):
                x, y, z = vertices[vertex_index]
                handle.write(
                    f"      vertex {format_float(x)} {format_float(y)} {format_float(z)}\n"
                )

            handle.write("    endloop\n")
            handle.write("  endfacet\n")

        handle.write(f"endsolid {stl_path.stem}\n")


def face_normal(a, b, c):

    ux = b[0] - a[0]
    uy = b[1] - a[1]
    uz = b[2] - a[2]
    vx = c[0] - a[0]
    vy = c[1] - a[1]
    vz = c[2] - a[2]

    nx = uy * vz - uz * vy
    ny = uz * vx - ux * vz
    nz = ux * vy - uy * vx
    length = math.sqrt(nx * nx + ny * ny + nz * nz)

    if length == 0:
        return (0.0, 0.0, 0.0)

    return (nx / length, ny / length, nz / length)


def format_float(value: float):

    return f"{value:.6g}"

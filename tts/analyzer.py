"""Parse a TTS save-file dict into the domain model defined in :mod:`tts.models`."""

from .models import Asset, Board, Deck, DeckCard, DeckSheet, Game, Manual, Model, Tile, Token


def analyze(save: dict) -> Game:
    """Parse a TTS save-file dict and return a fully populated :class:`~tts.models.Game`.

    The ``TableURL`` top-level field, if present, is included as a ``Board``
    named *Game Mat*.  All ``ObjectStates`` are processed recursively.
    After analysis, model entries that share the same mesh URL are
    deduplicated and their instance counts are summed.
    """

    game = Game(save.get("SaveName", "Unknown"))

    table_url = save.get("TableURL")

    if table_url:
        mat = Board("Game Mat")
        mat.image = Asset(table_url)
        game.boards.append(mat)

    for obj in save.get("ObjectStates", []):
        analyze_object(obj, game)

    game.models = _deduplicate_models(game.models)

    return game


def _deduplicate_models(models: list[Model]) -> list[Model]:
    """Merge :class:`~tts.models.Model` entries that share the same mesh URL.

    Each group of duplicates is collapsed into the first occurrence with
    ``count`` incremented for each additional entry.  Models without a mesh
    URL are kept as-is at the end of the list.
    """

    seen = {}
    no_mesh = []

    for model in models:

        if model.mesh and model.mesh.url:
            key = model.mesh.url

            if key in seen:
                seen[key].count += 1
            else:
                seen[key] = model
        else:
            no_mesh.append(model)

    return list(seen.values()) + no_mesh


def analyze_object(obj: dict, game: Game) -> None:
    """Classify a single TTS ``ObjectState`` dict and append it to *game*.

    Handles: ``CustomDeck`` (cards), ``CustomBoard`` (boards),
    ``CustomImage`` (tiles), ``CustomToken`` (tokens), ``CustomMesh`` (3-D
    models), ``Custom_PDF`` (manuals), and unrecognised built-in pieces.
    Recurses into ``ContainedObjects`` for bags and nested containers.
    """

    nickname = obj.get("Nickname", "").strip()

    # ------------------------
    # Decks
    # ------------------------

    if "CustomDeck" in obj:

        deck_cards = extract_deck_cards(obj)
        sheets = extract_deck_sheets(obj["CustomDeck"], deck_cards)
        transform = obj.get("Transform", {})

        deck = Deck(
            name=nickname or "Deck",
            card_count=len(deck_cards),
            sideways=obj.get("SidewaysCard", False),
            scale_x=transform.get("scaleX"),
            scale_z=transform.get("scaleZ"),
            sheets=sheets,
            cards=deck_cards,
        )

        if sheets:
            deck.face = sheets[0].face
            deck.back = sheets[0].back

        game.decks.append(deck)

    # ------------------------
    # Board
    # ------------------------

    elif "CustomBoard" in obj:

        board = Board(nickname or "Board")

        board.image = Asset(
            obj["CustomBoard"].get("ImageURL")
        )

        game.boards.append(board)

    # ------------------------
    # Tile (Custom_Tile uses CustomImage with nested CustomTile metadata)
    # ------------------------

    elif "CustomImage" in obj:

        custom_image = obj["CustomImage"]
        label = nickname or obj.get("Description", "").strip() or "Tile"
        tile = Tile(label)
        tile.image = Asset(custom_image.get("ImageURL"))
        secondary = custom_image.get("ImageSecondaryURL")
        if secondary:
            tile.back = Asset(secondary)
        transform = obj.get("Transform", {})
        tile.scale_x = transform.get("scaleX")
        tile.scale_z = transform.get("scaleZ")
        game.tiles.append(tile)

    # ------------------------
    # Token
    # ------------------------

    elif "CustomToken" in obj:

        token = Token(nickname or "Token")

        token.image = Asset(
            obj["CustomToken"].get("ImageURL")
        )
        transform = obj.get("Transform", {})
        token.scale_x = transform.get("scaleX")
        token.scale_z = transform.get("scaleZ")

        game.tokens.append(token)

    # ------------------------
    # Models
    # ------------------------

    elif "CustomMesh" in obj:

        model = Model(nickname or "Model")

        mesh = obj["CustomMesh"]

        model.mesh = Asset(mesh.get("MeshURL"))

        model.texture = Asset(mesh.get("DiffuseURL"))

        game.models.append(model)

    # ------------------------
    # Manuals
    # ------------------------

    elif obj.get("Name") == "Custom_PDF":

        manual = Manual(nickname or "Manual")

        manual.pdf = Asset(obj.get("CustomPDF", {}).get("PDFUrl"))

        game.manuals.append(manual)

    # ------------------------
    # Recurse
    # ------------------------

    elif obj.get("Name") not in ("", None, "Deck", "Card", "Bag", "Infinite_Bag"):

        known_custom = {
            "CustomDeck", "CustomBoard", "CustomImage", "CustomTile",
            "CustomToken", "CustomMesh", "CustomPDF",
        }

        if not any(k in obj for k in known_custom):
            game.builtin_pieces += 1

    for child in obj.get("ContainedObjects", []):

        analyze_object(child, game)


def extract_deck_cards(obj: dict) -> list[DeckCard]:
    """Return the list of :class:`~tts.models.DeckCard` entries encoded in *obj*.

    Works for both multi-card deck objects (``DeckIDs`` list) and single-card
    objects (``CardID`` integer).
    """

    card_ids = obj.get("DeckIDs")

    if card_ids:
        raw_ids = card_ids
    elif "CardID" in obj:
        raw_ids = [obj["CardID"]]
    else:
        raw_ids = []

    cards = []

    for card_id in raw_ids:

        deck_key = str(card_id // 100)
        slot_index = card_id % 100

        sheet = obj["CustomDeck"].get(deck_key, {})
        num_width = sheet.get("NumWidth")

        column = None
        row = None

        if isinstance(num_width, int) and num_width > 0:
            column = slot_index % num_width
            row = slot_index // num_width

        cards.append(
            DeckCard(
                card_id=card_id,
                deck_key=deck_key,
                slot_index=slot_index,
                column=column,
                row=row,
            )
        )

    return cards


def extract_deck_sheets(custom_deck: dict, cards: list[DeckCard]) -> list[DeckSheet]:
    """Build :class:`~tts.models.DeckSheet` objects from the ``CustomDeck`` mapping.

    Only sheet entries whose key appears in *cards* are included, so unused
    sheet definitions (e.g. from sub-decks that were split apart in TTS) are
    silently dropped.
    """

    used_keys = {card.deck_key for card in cards}
    sheets = []

    for deck_key, sheet in custom_deck.items():

        if used_keys and deck_key not in used_keys:
            continue

        sheets.append(
            DeckSheet(
                deck_key=deck_key,
                face=Asset(sheet.get("FaceURL")),
                back=Asset(sheet.get("BackURL")),
                num_width=sheet.get("NumWidth"),
                num_height=sheet.get("NumHeight"),
                back_is_hidden=sheet.get("BackIsHidden"),
                unique_back=sheet.get("UniqueBack"),
                type=sheet.get("Type"),
            )
        )

    return sheets

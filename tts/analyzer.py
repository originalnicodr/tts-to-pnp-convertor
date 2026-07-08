from .models import *


def analyze(save):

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


def _deduplicate_models(models):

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


def analyze_object(obj, game):

    nickname = obj.get("Nickname", "").strip()

    # ------------------------
    # Decks
    # ------------------------

    if "CustomDeck" in obj:

        deck_cards = extract_deck_cards(obj)
        sheets = extract_deck_sheets(obj["CustomDeck"], deck_cards)

        deck = Deck(
            name=nickname or "Deck",
            card_count=len(deck_cards),
            sideways=obj.get("SidewaysCard", False),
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


def extract_deck_cards(obj):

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


def extract_deck_sheets(custom_deck, cards):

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

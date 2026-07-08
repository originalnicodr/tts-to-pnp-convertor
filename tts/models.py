from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Asset:
    url: str | None = None
    local_path: Path | None = None


@dataclass
class DeckSheet:
    deck_key: str

    face: Asset | None = None
    back: Asset | None = None

    num_width: int | None = None
    num_height: int | None = None
    back_is_hidden: bool | None = None
    unique_back: bool | None = None
    type: int | None = None


@dataclass
class DeckCard:
    card_id: int
    deck_key: str
    slot_index: int
    column: int | None = None
    row: int | None = None


@dataclass
class Deck:
    name: str
    card_count: int

    face: Asset | None = None
    back: Asset | None = None

    sideways: bool = False
    sheets: list[DeckSheet] = field(default_factory=list)
    cards: list[DeckCard] = field(default_factory=list)


@dataclass
class Board:
    name: str

    image: Asset | None = None


@dataclass
class Tile:
    name: str

    image: Asset | None = None
    back: Asset | None = None
    scale_x: float | None = None
    scale_z: float | None = None


@dataclass
class Token:
    name: str

    image: Asset | None = None


@dataclass
class Model:
    name: str

    mesh: Asset | None = None
    texture: Asset | None = None
    count: int = 1


@dataclass
class Manual:
    name: str

    pdf: Asset | None = None


@dataclass
class Game:

    name: str

    decks: list[Deck] = field(default_factory=list)

    boards: list[Board] = field(default_factory=list)

    tiles: list[Tile] = field(default_factory=list)

    tokens: list[Token] = field(default_factory=list)

    models: list[Model] = field(default_factory=list)

    manuals: list[Manual] = field(default_factory=list)

    builtin_pieces: int = 0

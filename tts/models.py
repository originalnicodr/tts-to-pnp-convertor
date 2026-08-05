from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Asset:
    """A reference to a single game asset, identified by its source URL.

    ``local_path`` is populated by :class:`AssetResolver` (or the downloader)
    once the file has been located in or downloaded to the local cache.
    """

    url: str | None = None
    local_path: Path | None = None


@dataclass
class DeckSheet:
    """Metadata for one sprite-sheet entry inside a TTS ``CustomDeck`` mapping.

    A single :class:`Deck` may reference multiple sheets when cards from
    different sources were merged into one in-game deck object.
    """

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
    """A single card entry within a TTS deck, with its resolved sheet position."""

    card_id: int
    deck_key: str
    slot_index: int
    column: int | None = None
    row: int | None = None


@dataclass
class Deck:
    """A TTS card deck, consisting of one or more sprite sheets and a list of cards."""

    name: str
    card_count: int

    face: Asset | None = None
    back: Asset | None = None

    sideways: bool = False
    scale_x: float | None = None
    scale_z: float | None = None
    sheets: list[DeckSheet] = field(default_factory=list)
    cards: list[DeckCard] = field(default_factory=list)


@dataclass
class Board:
    """A flat game board with a single face image."""

    name: str

    image: Asset | None = None


@dataclass
class Tile:
    """A TTS custom tile (``CustomImage`` object) with optional back image and physical scale."""

    name: str

    image: Asset | None = None
    back: Asset | None = None
    scale_x: float | None = None
    scale_z: float | None = None


@dataclass
class Token:
    """A flat custom token with a single face image."""

    name: str

    image: Asset | None = None
    scale_x: float | None = None
    scale_z: float | None = None


@dataclass
class Model:
    """A 3-D model with an OBJ mesh, an optional diffuse texture, and an instance count.

    ``count`` is incremented by :func:`~tts.analyzer._deduplicate_models` when
    multiple objects in the scene share the same mesh URL.
    """

    name: str

    mesh: Asset | None = None
    texture: Asset | None = None
    count: int = 1


@dataclass
class Manual:
    """A rulebook or reference document distributed as a PDF."""

    name: str

    pdf: Asset | None = None


@dataclass
class Game:
    """All exportable content extracted from a single TTS save file.

    ``builtin_pieces`` counts objects that use TTS's own built-in geometry
    (pawns, dice, etc.) and therefore cannot be exported.
    """

    name: str

    decks: list[Deck] = field(default_factory=list)
    boards: list[Board] = field(default_factory=list)
    tiles: list[Tile] = field(default_factory=list)
    tokens: list[Token] = field(default_factory=list)
    models: list[Model] = field(default_factory=list)
    manuals: list[Manual] = field(default_factory=list)
    builtin_pieces: int = 0

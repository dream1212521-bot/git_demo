"""Server 與 Client 共用的規格常數。"""

from typing import Final, Literal

TargetRank = Literal["A", "K", "Q"]
CardRank = Literal["A", "K", "Q", "JOKER"]
Phase = Literal["LOBBY", "ROUND_START", "PLAYER_TURN", "RESOLUTION", "GAME_OVER"]

DEFAULT_HOST: Final = "127.0.0.1"
DEFAULT_PORT: Final = 1060
MAX_FRAME_BYTES: Final = 16_384
MAX_NAME_LENGTH: Final = 20

MIN_PLAYERS: Final = 2
MAX_PLAYERS: Final = 4
CARDS_PER_PLAYER: Final = 5
MIN_PLAY_CARDS: Final = 1
MAX_PLAY_CARDS: Final = 3
RISK_STAGES: Final = 6

TARGET_RANKS: Final[tuple[TargetRank, ...]] = ("A", "K", "Q")
DECK_COUNTS: Final[tuple[tuple[CardRank, int], ...]] = (
    ("A", 6),
    ("K", 6),
    ("Q", 6),
    ("JOKER", 2),
)
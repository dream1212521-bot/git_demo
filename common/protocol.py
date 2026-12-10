"""JSON 資料契約與模組間共用型別。"""

from collections.abc import Mapping
from typing import Literal, TypedDict

from .constants import CardRank, Phase, TargetRank


class Message(TypedDict):
    type: str
    request_id: int | None
    payload: Mapping[str, object]


class Card(TypedDict):
    card_id: str
    rank: CardRank


class LastPlay(TypedDict):
    player_id: str
    card_count: int


class PublicPlayer(TypedDict):
    player_id: str
    name: str
    is_host: bool
    ready: bool
    connected: bool
    alive: bool
    card_count: int
    risk_stage: int


class PublicState(TypedDict):
    state_version: int
    phase: Phase
    round_id: int | None
    turn_id: int | None
    target_rank: TargetRank | None
    active_player_id: str | None
    last_play: LastPlay | None
    players: list[PublicPlayer]


class PrivateHand(TypedDict):
    state_version: int
    cards: list[Card]


class FrameIssue(TypedDict):
    code: Literal["invalid_json", "invalid_message", "message_too_large"]
    request_id: int | None
    fatal: bool


class GameResult(TypedDict):
    reply: Message | None
    public_messages: list[Message]
    private_messages: dict[str, list[Message]]


class NetworkStatus(TypedDict):
    kind: Literal["connected", "connect_failed", "disconnected"]
    detail: str | None


class NetworkMessage(TypedDict):
    kind: Literal["message"]
    message: Message


NetworkEvent = NetworkStatus | NetworkMessage
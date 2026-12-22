"""共用 JSON 資料型別與 LF 訊框編解碼。"""

import json
import math
from collections.abc import Mapping
from typing import Literal, TypedDict, TypeGuard

from .constants import MAX_FRAME_BYTES, CardRank, Phase, TargetRank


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
    is_bot: bool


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


def _is_message(value: object) -> TypeGuard[Message]:
    if not isinstance(value, Mapping) or value.keys() != Message.__required_keys__:
        return False
    request_id = value["request_id"]
    return (
        isinstance(value["type"], str)
        and (request_id is None or type(request_id) is int)
        and isinstance(value["payload"], Mapping)
    )


def _json_value(value: object) -> object:
    # JSON 物件只接受字串鍵，避免 json.dumps 自動把數字鍵轉成字串。
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("JSON 物件的鍵必須是字串")
            result[key] = _json_value(item)
        return result
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise ValueError("訊息含有無效的 JSON 值")


def encode_message(message: Message) -> bytes:
    """將共用訊息編為一筆 UTF-8 JSON，並附加 LF。"""
    if not _is_message(message):
        raise ValueError("無效的訊息封套")
    try:
        body = json.dumps(
            _json_value(message),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("訊息含有無法編碼的 JSON 值") from exc
    if len(body) > MAX_FRAME_BYTES:
        raise ValueError("JSON 本體超過訊框長度上限")
    return body + b"\n"


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"無效的 JSON 常數：{value}")


def _parse_json_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("JSON 數值超出可表示的有限範圍")
    return number


def _decode_frame(frame: bytearray) -> Message | FrameIssue:
    try:
        value = json.loads(
            frame.decode("utf-8"),
            parse_constant=_reject_json_constant,
            parse_float=_parse_json_float,
        )
    except (ValueError, RecursionError):
        return FrameIssue(code="invalid_json", request_id=None, fatal=False)

    if _is_message(value):
        return value

    candidate = value.get("request_id") if isinstance(value, dict) else None
    request_id = candidate if type(candidate) is int and candidate > 0 else None
    return FrameIssue(code="invalid_message", request_id=request_id, fatal=False)


class MessageDecoder:
    """保留單一位元組串流尚未收齊的訊框。"""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._closed = False

    def feed(self, chunk: bytes) -> list[Message | FrameIssue]:
        """按收到的順序傳回完整訊息或訊框錯誤。"""
        results: list[Message | FrameIssue] = []
        if self._closed:
            return results

        start = 0
        while start < len(chunk):
            # LF 不計入上限，剛好到上限時仍可接收下一個位元組的 LF。
            remaining = MAX_FRAME_BYTES - len(self._buffer)
            newline = chunk.find(b"\n", start, start + remaining + 1)
            end = len(chunk) if newline == -1 else newline
            if end - start > remaining:
                self._buffer.clear()
                self._closed = True
                results.append(
                    FrameIssue(code="message_too_large", request_id=None, fatal=True)
                )
                break

            self._buffer.extend(chunk[start:end])
            if newline == -1:
                break

            # 收到 LF 後才解碼，讓跨次接收的多位元組中文字保持完整。
            results.append(_decode_frame(self._buffer))
            self._buffer.clear()
            start = newline + 1
        return results

    def finish(self) -> FrameIssue | None:
        """串流收到 EOF 後清除殘段，最多回報一次。"""
        self._closed = True
        if not self._buffer:
            return None
        self._buffer.clear()
        return FrameIssue(code="invalid_message", request_id=None, fatal=False)

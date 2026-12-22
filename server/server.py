"""TCP Server、玩家連線身分與公開、私人事件分派。"""

import argparse
import logging
import socket
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from queue import Queue
from threading import Event, Lock, Thread
from typing import Protocol, cast

from common.constants import DEFAULT_HOST, DEFAULT_PORT, MAX_NAME_LENGTH, MAX_PLAYERS
from common.protocol import (
    Card, FrameIssue, GameResult, LastPlay, Message, MessageDecoder,
    PrivateHand, PublicPlayer, PublicState, encode_message,
)

logger = logging.getLogger(__name__)
_POLL_INTERVAL = 0.2
_IO_TIMEOUT = 3.0
_RECV_BYTES = 4096
_FRAME_ERRORS = {
    "invalid_json": "訊框不是有效的 UTF-8 JSON",
    "invalid_message": "訊息封套格式有誤",
    "message_too_large": "訊框超過大小上限",
}
_REQUEST_FIELDS = {
    "join": {"name": str},
    "ready": {"ready": bool},
    "start": {},
    "play": {"round_id": int, "turn_id": int, "card_ids": list},
    "challenge": {"round_id": int, "turn_id": int},
    "give_up": {"round_id": int, "turn_id": int},
    "leave": {},
    "return_lobby": {},
    "rule_query": {"rule_id": (str, type(None))},
    "stats_query": {},
}
_PUBLIC_TYPES = {"reveal", "state", "game_over"}
_REVEAL_FIELDS = {
    "state_version", "round_id", "target_rank", "challenger_id", "played_by",
    "cards", "challenge_succeeded", "penalty_player_id", "risk_stage", "eliminated",
}
_GAME_OVER_FIELDS = {"state_version", "winner_id", "rounds", "players"}
_STATS_FIELDS = {"player_id", "games_played", "wins", "plays", "challenges", "challenges_won"}
_SCALARS = (str, int, bool, type(None))


def _error_reply(request_id: int | None, code: str, text: str) -> Message:
    return Message(
        type="error", request_id=request_id, payload={"code": code, "message": text}
    )


def _demo_reply(request: Message) -> Message:
    """以固定的規則清單回覆命令列連線測試。"""
    request_id = request["request_id"]
    if request["type"] == "rule_query" and request["payload"] == {"rule_id": None}:
        return Message(type="rule_result", request_id=request_id, payload={"items": []})
    return _error_reply(
        request_id, "wrong_phase", "目前為連線測試模式"
    )


class GameCore(Protocol):
    """B 組員的 Game 只需符合這兩個方法，即可由 Server 注入使用。"""

    def handle(self, player_id: str | None, request: Message) -> GameResult: ...

    def disconnect(self, player_id: str) -> GameResult | None: ...


class _DemoGame:
    """命令列驗收用的最小替身，涵蓋加入、離開與空規則清單。"""

    def __init__(self, reply: Callable[[Message], Message]) -> None:
        self._reply = reply
        self._players: set[str] = set()
        self._next_player = 1

    def handle(self, player_id: str | None, request: Message) -> GameResult:
        request_id = request["request_id"]
        if request["type"] == "join":
            if player_id is not None:
                reply = _error_reply(request_id, "already_joined", "這條連線已加入")
            elif len(self._players) >= MAX_PLAYERS:
                reply = _error_reply(request_id, "room_full", "房間已滿")
            else:
                player_id = f"p{self._next_player}"
                self._next_player += 1
                self._players.add(player_id)
                reply = Message(type="ack", request_id=request_id, payload={"player_id": player_id})
        elif request["type"] == "leave":
            if player_id is None:
                reply = _error_reply(request_id, "not_joined", "這條連線尚未加入")
            else:
                self.disconnect(player_id)
                reply = Message(type="ack", request_id=request_id, payload={})
        else:
            reply = self._reply(request)
        return GameResult(reply=reply, public_messages=[], private_messages={})

    def disconnect(self, player_id: str) -> None:
        self._players.discard(player_id)


@dataclass(eq=False)
class _Connection:
    socket: socket.socket
    address: tuple[str, int]
    closing: Event = field(default_factory=Event)
    # 身分和請求編號由遊戲執行緒獨自讀寫。網路位址不作為玩家身分。
    player_id: str | None = None
    last_request_id: int = 0


def _valid_payload(message_type: str, payload: Mapping[str, object]) -> bool:
    fields = _REQUEST_FIELDS[message_type]
    if payload.keys() != fields.keys():
        return False
    for name, expected in fields.items():
        value = payload[name]
        if expected is int:
            if type(value) is not int or value < 1:
                return False
        elif not isinstance(value, expected):
            return False

    if message_type == "join":
        return 1 <= len(cast(str, payload["name"]).strip()) <= MAX_NAME_LENGTH
    if message_type == "play":
        # 牌數、重複牌與所有權由核心以 invalid_cards 判定。
        return all(isinstance(card_id, str) for card_id in cast(list[object], payload["card_ids"]))
    return True


def _matches_fields(value: object, fields: set[str] | frozenset[str], *nested: str) -> bool:
    return (
        isinstance(value, Mapping)
        and value.keys() == fields
        and all(key in nested or type(item) in _SCALARS for key, item in value.items())
    )


def _matches_rows(value: object, fields: set[str] | frozenset[str]) -> bool:
    return isinstance(value, list) and all(_matches_fields(row, fields) for row in value)


def _valid_push_payload(kind: str, payload: Mapping[str, object]) -> bool:
    # 檢查巢狀公開欄位，避免核心誤把手牌或隱藏欄位混入公開快照。
    if kind == "state":
        return (
            _matches_fields(payload, PublicState.__required_keys__, "last_play", "players")
            and _matches_rows(payload["players"], PublicPlayer.__required_keys__)
            and (payload["last_play"] is None
                 or _matches_fields(payload["last_play"], LastPlay.__required_keys__))
        )
    if kind == "game_over":
        return (
            _matches_fields(payload, _GAME_OVER_FIELDS, "players")
            and _matches_rows(payload["players"], _STATS_FIELDS)
        )
    fields = _REVEAL_FIELDS if kind == "reveal" else PrivateHand.__required_keys__
    return _matches_fields(payload, fields, "cards") and _matches_rows(payload["cards"], Card.__required_keys__)


def _encode_push(message: Message, allowed: set[str]) -> tuple[int, bytes] | None:
    kind = message["type"]
    payload = message["payload"]
    version = payload.get("state_version")
    if (
        kind not in allowed or message["request_id"] is not None
        or type(version) is not int or version < 0 or not _valid_push_payload(kind, payload)
    ):
        logger.warning("略過類型、版本或欄位不符協定的推送")
        return None
    try:
        return version, encode_message(message)
    except ValueError:
        logger.warning("略過無法編碼的推送")
        return None


class TCPServer:
    """管理一次 Server 啟停。重新啟動時建立新的實例。"""

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        *,
        game: GameCore | None = None,
        reply: Callable[[Message], Message] | None = None,
    ) -> None:
        if game is not None and reply is not None:
            raise ValueError("請擇一提供 game 或測試用的 reply")
        self._host = host
        self._port = port
        self._game = game if game is not None else _DemoGame(reply or _demo_reply)
        self._stopping = Event()
        self._lifecycle_lock = Lock()
        self._clients_lock = Lock()
        self._clients: dict[_Connection, Thread] = {}
        self._players: dict[str, _Connection] = {}
        # 事件內的 None 代表該連線離線。整筆 None 用來停止遊戲執行緒。
        self._events: Queue[tuple[_Connection, Message | FrameIssue | None] | None] = Queue()
        self._accept_thread: Thread | None = None
        self._game_thread: Thread | None = None
        self._accept_error: OSError | None = None

    def start(self) -> tuple[str, int]:
        """完成綁定與監聽，啟動接受連線的執行緒，回傳實際位址與埠。"""
        with self._lifecycle_lock:
            if self._accept_thread is not None or self._stopping.is_set():
                raise RuntimeError("請建立新的 TCPServer 實例再啟動")

            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                # Windows 採獨占綁定。其他平台允許正常重啟時重用位址。
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                else:
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind((self._host, self._port))
                listener.listen()
                # 讓接受執行緒定期檢查停止事件，並由它自己關閉監聽 Socket。
                listener.settimeout(_POLL_INTERVAL)
                address = listener.getsockname()
                game_thread = Thread(target=self._dispatch_events, name="tcp-game")
                accept_thread = Thread(
                    target=self._accept_clients, args=(listener,), name="tcp-accept"
                )
                game_thread.start()
                try:
                    accept_thread.start()
                except BaseException:
                    self._events.put(None)
                    game_thread.join()
                    raise
            except BaseException:
                listener.close()
                raise

            self._accept_thread = accept_thread
            self._game_thread = game_thread
            logger.info("伺服器開始監聽 %s:%s", *address)
            return address

    def serve_forever(self) -> None:
        """啟動監聽並等待停止，適用於命令列入口。"""
        self.start()
        try:
            # 定期返回主執行緒，讓 Windows 終端機也能處理 Ctrl+C。
            while not self._stopping.wait(_POLL_INTERVAL):
                pass
            if self._accept_error is not None:
                raise self._accept_error
        finally:
            self.close()

    def close(self) -> None:
        """由啟停流程呼叫，停止接受新連線，再等待接收執行緒關閉 Socket。"""
        with self._lifecycle_lock:
            if self._accept_thread is None:
                return

            self._stopping.set()
            self._accept_thread.join()
            # 此時不會再新增連線。複製清單後放開鎖，接收執行緒才能移除自己。
            with self._clients_lock:
                clients = list(self._clients.items())

            for client, _ in clients:
                try:
                    client.socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    # 用戶端可能已離線，接收執行緒會完成自己的清理。
                    pass
            for _, worker in clients:
                worker.join()

            # 接收執行緒全部排入離線事件後，才讓遊戲執行緒退出佇列。
            self._events.put(None)
            if self._game_thread is not None:
                self._game_thread.join()
                self._game_thread = None
            self._accept_thread = None
            logger.info("伺服器已停止")

    def _accept_clients(self, listener: socket.socket) -> None:
        try:
            with listener:
                while not self._stopping.is_set():
                    try:
                        connection, address = listener.accept()
                    except TimeoutError:
                        continue

                    if self._stopping.is_set():
                        connection.close()
                        break
                    self._start_receiver(connection, address)
        except OSError as exc:
            self._accept_error = exc
            self._stopping.set()

    def _start_receiver(self, connection: socket.socket, address: tuple[str, int]) -> None:
        client = _Connection(connection, address)
        worker = Thread(target=self._receive, args=(client,), name="tcp-recv")
        try:
            # 共用 Socket 逾時也限制 sendall，避免單一用戶端阻塞遊戲佇列。
            connection.settimeout(_IO_TIMEOUT)
            with self._clients_lock:
                self._clients[client] = worker
                worker.start()
        except (OSError, RuntimeError) as exc:
            connection.close()
            with self._clients_lock:
                self._clients.pop(client, None)
            logger.warning("無法啟動 %s:%s 的接收執行緒：%s", *address, exc)

    def _receive(self, client: _Connection) -> None:
        # TCP 的 recv() 邊界由系統決定。每條連線用自己的解碼器保存殘段。
        decoder = MessageDecoder()
        try:
            logger.info("接受連線 %s:%s", *client.address)
            while not self._stopping.is_set() and not client.closing.is_set():
                try:
                    chunk = client.socket.recv(_RECV_BYTES)
                except TimeoutError:
                    continue
                if not chunk:
                    if decoder.finish() is not None and not self._stopping.is_set():
                        if not client.closing.is_set():
                            logger.warning("連線 %s:%s 在未完成訊框時收到 EOF", *client.address)
                    break
                for item in decoder.feed(chunk):
                    self._events.put((client, item))
                    if "code" in item and item["fatal"]:
                        return
        except OSError as exc:
            if not self._stopping.is_set() and not client.closing.is_set():
                logger.warning("連線接收失敗 %s:%s：%s", *client.address, exc)
        finally:
            # 排在已收請求後面，保留對方半關閉送出方向時的回覆機會。
            self._events.put((client, None))
            with self._clients_lock:
                self._clients.pop(client, None)

    def _dispatch_events(self) -> None:
        while (event := self._events.get()) is not None:
            client, item = event
            if item is None:
                result = self._disconnect(client)
                # 收到離線事件時，接收執行緒已結束 recv()，可以釋放 Socket。
                try:
                    client.socket.close()
                except OSError as exc:
                    logger.warning("連線 %s:%s 關閉失敗：%s", *client.address, type(exc).__name__)
                logger.info("連線已關閉 %s:%s", *client.address)
                self._publish(result)
                continue
            if self._stopping.is_set() or client.closing.is_set():
                continue

            try:
                result = None
                if "code" in item:
                    code = item["code"]
                    logger.warning("連線 %s:%s 收到訊框錯誤 %s", *client.address, code)
                    response = _error_reply(item["request_id"], code, _FRAME_ERRORS[code])
                    close_after_reply = item["fatal"]
                else:
                    response, close_after_reply, result = self._dispatch_request(client, item)
                frame = encode_message(response)
            except Exception as exc:
                logger.warning("連線 %s:%s 處理失敗：%s", *client.address, type(exc).__name__)
                self._publish(self._disconnect(client))
                continue

            sent = self._send(client, frame)
            disconnected = self._disconnect(client) if close_after_reply or not sent else None
            self._publish(result, disconnected)

    def _dispatch_request(
        self, client: _Connection, request: Message
    ) -> tuple[Message, bool, GameResult | None]:
        request_id = request["request_id"]
        message_type = request["type"]
        if request_id is None or request_id < 1:
            return _error_reply(None, "invalid_message", "請求編號必須是正整數"), False, None
        if request_id <= client.last_request_id:
            return _error_reply(request_id, "duplicate_request", "請求編號必須遞增"), False, None
        if message_type not in _REQUEST_FIELDS:
            return _error_reply(request_id, "unknown_type", "未知請求類型"), False, None
        if not _valid_payload(message_type, request["payload"]):
            return _error_reply(request_id, "invalid_message", "請求欄位或值格式有誤"), False, None

        # 通過網路層驗證即消耗編號。核心拒絕後重送同號也不會再次執行。
        client.last_request_id = request_id
        if message_type == "join":
            name = cast(str, request["payload"]["name"])
            request = Message(type=message_type, request_id=request_id, payload={"name": name.strip()})
        result = self._game.handle(client.player_id, request)
        response = result["reply"]
        if response is None or response["request_id"] != request_id:
            raise ValueError("核心回覆必須帶有原請求的編號")
        if response["type"] not in {"ack", "error", "rule_result", "stats_result"}:
            raise ValueError("核心回傳了無效的回覆類型")
        if response["type"] == "error":
            return response, False, None
        if response["type"] == "ack":
            if message_type == "join":
                player_id = response["payload"].get("player_id")
                if (
                    client.player_id is not None
                    or not isinstance(player_id, str)
                    or not player_id
                    or player_id in self._players
                ):
                    raise ValueError("核心回傳的玩家身分無法綁定")
                client.player_id = player_id
                self._players[player_id] = client
            elif message_type == "leave":
                # 核心已處理離開，先解除身分；送出 ACK 後再終止 Socket。
                self._remove_player(client)
                return response, True, result
        return response, False, result

    def _send(self, client: _Connection, frames: bytes) -> bool:
        # 所有 Socket 都由遊戲執行緒寫入。失敗時交由呼叫端安排離線事件。
        try:
            client.socket.sendall(frames)
            return True
        except OSError as exc:
            logger.warning("連線 %s:%s 傳送失敗：%s", *client.address, type(exc).__name__)
            return False

    def _publish(self, *results: GameResult | None) -> None:
        pending = deque(result for result in results if result is not None)
        while pending and not self._stopping.is_set():
            result = pending.popleft()
            try:
                failed = self._fan_out(result)
            except (KeyError, TypeError, AttributeError):
                logger.warning("略過格式有誤的核心推送結果")
                continue
            # 先處理完當前版本的收件人，才在後面派送斷線產生的新版本。
            for client in failed:
                update = self._disconnect(client)
                if update is not None:
                    pending.append(update)

    def _fan_out(self, result: GameResult) -> list[_Connection]:
        public: dict[int, dict[str, list[bytes]]] = {}
        for message in result["public_messages"]:
            encoded = _encode_push(message, _PUBLIC_TYPES)
            if encoded is not None:
                version, frame = encoded
                bucket = public.setdefault(version, {})
                bucket.setdefault(message["type"], []).append(frame)

        failed = []
        for player_id, client in self._players.items():
            if self._stopping.is_set():
                break
            # 以已驗證的連線身分查表，只取出這位玩家的私人資料。
            hands: dict[int, bytes] = {}
            for message in result["private_messages"].get(player_id, []):
                encoded = _encode_push(message, {"hand"})
                if encoded is not None:
                    version, frame = encoded
                    hands.setdefault(version, frame)

            frames: list[bytes] = []
            for version, batch in sorted(public.items()):
                state = batch.get("state", [])
                if state and (len(state) != 1 or version not in hands):
                    logger.warning("略過無法配對公開快照與私人手牌的版本 %s", version)
                    continue
                frames.extend(batch.get("reveal", []))
                if state:
                    frames.extend((state[0], hands[version]))
                frames.extend(batch.get("game_over", []))
            if frames and not self._send(client, b"".join(frames)):
                failed.append(client)
        return failed

    def _remove_player(self, client: _Connection) -> str | None:
        player_id = client.player_id
        if player_id is not None:
            del self._players[player_id]
            client.player_id = None
        return player_id

    def _disconnect(self, client: _Connection) -> GameResult | None:
        if client.closing.is_set():
            return None
        client.closing.set()
        player_id = self._remove_player(client)
        try:
            client.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        if player_id is not None:
            try:
                return self._game.disconnect(player_id)
            except Exception as exc:
                logger.warning("核心斷線清理失敗：%s", type(exc).__name__)
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="啟動 TCP Server 的連線測試模式")
    parser.add_argument("--host", default=DEFAULT_HOST, help="監聽的 IPv4 位址")
    parser.add_argument("--port", default=DEFAULT_PORT, type=int, help="監聽埠（0 為自動選埠）")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("監聽埠必須介於 0 與 65535")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    server = TCPServer(args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        logger.error("伺服器執行失敗 %s:%s：%s", args.host, args.port, exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
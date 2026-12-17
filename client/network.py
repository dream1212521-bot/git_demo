"""供 Client 使用的背景 TCP 連線與 JSON 訊息收發。"""

import logging
import select
import socket
from collections.abc import Mapping
from dataclasses import dataclass, field
from queue import Empty, Queue
from threading import Lock, Thread

from common.constants import DEFAULT_PORT
from common.protocol import (
    Message,
    MessageDecoder,
    NetworkEvent,
    NetworkMessage,
    NetworkStatus,
    encode_message,
)

logger = logging.getLogger(__name__)
_IO_TIMEOUT = 3.0
_POLL_INTERVAL = 0.05
_RECV_BYTES = 4096


@dataclass
class _Session:
    """每條連線各有自己的待傳佇列與請求編號。"""

    outgoing: Queue[bytes] = field(default_factory=Queue)
    connection: socket.socket | None = None
    next_request_id: int = 1


class ClientNetwork:
    def __init__(self) -> None:
        self.events: Queue[NetworkEvent] = Queue()
        self._lock = Lock()
        self._session: _Session | None = None

    def connect(self, host: str, port: int = DEFAULT_PORT) -> None:
        """在背景開啟 TCP。呼叫端從 events 取得連線結果。"""
        with self._lock:
            if self._session is not None:
                raise ConnectionError("目前已有連線或正在連線")

            # 重新連線時丟棄尚未取用的舊事件，避免舊快照混入新連線。
            while True:
                try:
                    self.events.get_nowait()
                except Empty:
                    break
            session = _Session()
            self._session = session
            worker = Thread(
                target=self._run, args=(session, host, port), name="tcp-client", daemon=True
            )
            try:
                worker.start()
            except RuntimeError:
                self._session = None
                raise

    def send(self, message_type: str, payload: Mapping[str, object]) -> int:
        """排入已編碼的訊框並回傳編號。伺服器回覆另由 events 送達。"""
        with self._lock:
            session = self._session
            if session is None or session.connection is None:
                raise ConnectionError("尚未連線到伺服器")

            # 編號、編碼與排入佇列一起保護，確保送出順序與編號一致。
            request_id = session.next_request_id
            message = Message(type=message_type, request_id=request_id, payload=payload)
            session.outgoing.put(encode_message(message))
            session.next_request_id += 1
            return request_id

    def close(self) -> None:
        """結束連線或取消連線嘗試。可重複呼叫。"""
        with self._lock:
            session = self._session
            if session is None:
                return

            # 先撤銷這次連線。背景執行緒之後若才完成連線，也不會發布舊事件。
            self._session = None
            connection = session.connection
            detail = "已取消連線"
            if connection is not None:
                detail = "已關閉連線"
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            self.events.put(NetworkStatus(kind="disconnected", detail=detail))

    def _run(self, session: _Session, host: str, port: int) -> None:
        connected = False
        detail = None
        try:
            if not 1 <= port <= 65535:
                raise ValueError("伺服器埠必須介於 1 與 65535")
            with socket.create_connection((host, port), timeout=_IO_TIMEOUT) as connection:
                with self._lock:
                    if self._session is not session:
                        return
                    session.connection = connection
                    connected = True
                    self.events.put(NetworkStatus(kind="connected", detail=None))
                detail = self._exchange(session, connection)
        except (OSError, ValueError) as exc:
            detail = f"網路連線發生錯誤：{exc}"
        finally:
            # Socket 由背景執行緒釋放。只有目前這次連線可以發布結束事件。
            with self._lock:
                if self._session is session:
                    self._session = None
                    kind = "disconnected" if connected else "connect_failed"
                    self.events.put(NetworkStatus(kind=kind, detail=detail))

    def _exchange(self, session: _Session, connection: socket.socket) -> str | None:
        decoder = MessageDecoder()
        while True:
            with self._lock:
                if self._session is not session:
                    return None

            # 每輪最多寫一筆，再檢查可讀資料。等待期間主執行緒仍可操作介面。
            try:
                frame = session.outgoing.get_nowait()
            except Empty:
                wait = _POLL_INTERVAL
            else:
                connection.sendall(frame)
                wait = 0.0

            readable, _, _ = select.select([connection], [], [], wait)
            if not readable:
                continue

            chunk = connection.recv(_RECV_BYTES)
            if not chunk:
                if decoder.finish() is not None:
                    return "伺服器在訊框傳完前關閉連線"
                return "伺服器已關閉連線"

            for item in decoder.feed(chunk):
                if "code" in item:
                    if item["fatal"]:
                        return "伺服器送出的訊框超過大小上限"
                    logger.warning("略過伺服器的訊框錯誤 %s", item["code"])
                    continue
                with self._lock:
                    if self._session is not session:
                        return None
                    self.events.put(NetworkMessage(kind="message", message=item))
"""TCP Server 生命週期、JSON 訊框收發與連線測試入口。"""

import argparse
import logging
import socket
from collections.abc import Callable
from threading import Event, Lock, Thread

from common.constants import DEFAULT_HOST, DEFAULT_PORT
from common.protocol import Message, MessageDecoder, encode_message

logger = logging.getLogger(__name__)
_POLL_INTERVAL = 0.2
_RECV_BYTES = 4096
_FRAME_ERRORS = {
    "invalid_json": "訊框不是有效的 UTF-8 JSON",
    "invalid_message": "訊息封套格式有誤",
    "message_too_large": "訊框超過大小上限",
}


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
        request_id, "wrong_phase", "連線測試模式只處理 rule_id 為 null 的規則查詢"
    )


class TCPServer:
    """管理一次 Server 啟停。重新啟動時建立新的實例。"""

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        *,
        reply: Callable[[Message], Message] = _demo_reply,
    ) -> None:
        self._host = host
        self._port = port
        self._reply = reply
        self._stopping = Event()
        self._lifecycle_lock = Lock()
        self._clients_lock = Lock()
        self._clients: dict[socket.socket, Thread] = {}
        self._accept_thread: Thread | None = None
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
                accept_thread = Thread(
                    target=self._accept_clients, args=(listener,), name="tcp-accept"
                )
                accept_thread.start()
            except BaseException:
                listener.close()
                raise

            self._accept_thread = accept_thread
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

            for connection, _ in clients:
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    # 用戶端可能已離線，接收執行緒會完成自己的清理。
                    pass
            for _, worker in clients:
                worker.join()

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
        worker = Thread(target=self._receive, args=(connection, address), name="tcp-recv")
        try:
            connection.setblocking(True)
            with self._clients_lock:
                self._clients[connection] = worker
                worker.start()
        except (OSError, RuntimeError) as exc:
            connection.close()
            with self._clients_lock:
                self._clients.pop(connection, None)
            logger.warning("無法啟動 %s:%s 的接收執行緒：%s", *address, exc)

    def _receive(self, connection: socket.socket, address: tuple[str, int]) -> None:
        # TCP 的 recv() 邊界由系統決定。每條連線用自己的解碼器保存殘段。
        decoder = MessageDecoder()
        try:
            with connection:
                logger.info("接受連線 %s:%s", *address)
                while not self._stopping.is_set():
                    chunk = connection.recv(_RECV_BYTES)
                    if not chunk:
                        if decoder.finish() is not None and not self._stopping.is_set():
                            logger.warning("連線 %s:%s 在未完成訊框時收到 EOF", *address)
                        break
                    for item in decoder.feed(chunk):
                        if "code" in item:
                            code = item["code"]
                            logger.warning("連線 %s:%s 收到訊框錯誤 %s", *address, code)
                            response = _error_reply(
                                item["request_id"], code, _FRAME_ERRORS[code]
                            )
                            connection.sendall(encode_message(response))
                            if item["fatal"]:
                                return
                            continue

                        request_id = item["request_id"]
                        if request_id is None or request_id < 1:
                            response = _error_reply(
                                None, "invalid_message", "請求編號必須是正整數"
                            )
                        else:
                            # 測試回覆函式無共享遊戲狀態。接入 Game 時，請求及斷線
                            # 事件須排入同一條佇列，由單一遊戲流程處理。
                            response = self._reply(item)
                        # 只有本連線的接收執行緒寫入這個 Socket，回覆順序與請求一致。
                        connection.sendall(encode_message(response))
        except OSError as exc:
            if not self._stopping.is_set():
                logger.warning("連線接收失敗 %s:%s：%s", *address, exc)
        finally:
            logger.info("連線已關閉 %s:%s", *address)
            with self._clients_lock:
                self._clients.pop(connection, None)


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
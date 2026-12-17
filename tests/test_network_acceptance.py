"""A 組員的最終網路驗收。所有連線都在本機 loopback 上執行。"""

import socket
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from queue import Empty, Queue
from threading import Barrier, Event, Thread, current_thread
from time import monotonic
from unittest.mock import patch

from client.network import ClientNetwork
from common.constants import DEFAULT_HOST, MAX_FRAME_BYTES, MAX_PLAYERS
from common.protocol import GameResult, Message, encode_message
from server.server import TCPServer
from tests.test_network import _read_wire_messages
from tests.test_network_dispatch import ScriptedGame

_TIMEOUT = 10.0
_SNAPSHOT_COUNT = 24
_MAX_BACKPRESSURE_BATCHES = 8


@dataclass(frozen=True)
class SlowWrite:
    size: int
    send_buffer: int
    elapsed: float
    sent: bool


class BatchedGame(ScriptedGame):
    """產生一次固定大小的合法訊框批次，供 Socket 背壓測試。"""

    def handle(self, player_id: str | None, request: Message) -> GameResult:
        result = super().handle(player_id, request)
        if request["type"] != "start":
            return result

        for _ in range(_SNAPSHOT_COUNT - 1):
            snapshot = self.snapshot(None)
            result["public_messages"].extend(snapshot["public_messages"])
            for recipient, hands in snapshot["private_messages"].items():
                result["private_messages"][recipient].extend(hands)

        # 每筆都小於協定上限。只有不讀取的 p1 會收到較大的測試手牌。
        result["private_messages"]["p1"] = [
            Message(type="hand", request_id=None, payload={
                "state_version": hand["payload"]["state_version"],
                "cards": [{"card_id": "p1-" + "x" * 8192, "rank": "Q"}],
            })
            for hand in result["private_messages"]["p1"]
        ]
        return result


class SmallSendBufferServer(TCPServer):
    """只在測試中縮小第一條連線的送出緩衝，仍使用原本的 sendall。"""

    def __init__(self) -> None:
        super().__init__(DEFAULT_HOST, 0, game=BatchedGame())
        self._first = True
        self.slow_writes: Queue[SlowWrite] = Queue()

    def _start_receiver(self, connection: socket.socket, address: tuple[str, int]) -> None:
        if self._first:
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 2048)
            self._first = False
        super()._start_receiver(connection, address)

    def _send(self, client, frames: bytes) -> bool:
        # 單筆回覆不列入統計。批次仍走正式的 sendall 與 Socket 逾時。
        if client.player_id != "p1" or len(frames) <= MAX_FRAME_BYTES + 1:
            return super()._send(client, frames)
        send_buffer = client.socket.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        started = monotonic()
        sent = super()._send(client, frames)
        self.slow_writes.put(SlowWrite(len(frames), send_buffer, monotonic() - started, sent))
        return sent


class NetworkAcceptanceTests(unittest.TestCase):
    def start_server(self, server: TCPServer) -> tuple[str, int]:
        self.addCleanup(server.close)
        return server.start()

    def connect_client(self, address: tuple[str, int]) -> ClientNetwork:
        client = ClientNetwork()
        self.addCleanup(client.close)
        self.connect(client, address)
        return client

    def connect(self, client: ClientNetwork, address: tuple[str, int]) -> None:
        client.connect(*address)
        self.assertEqual(client.events.get(timeout=_TIMEOUT)["kind"], "connected")

    def message(self, client: ClientNetwork, kind: str, request_id: int | None = None) -> Message:
        try:
            event = client.events.get(timeout=_TIMEOUT)
        except Empty:
            self.fail(f"{_TIMEOUT:g} 秒內未收到 {kind}（request_id={request_id}）")
        self.assertEqual(event["kind"], "message", event)
        message = event["message"]
        self.assertEqual((message["type"], message["request_id"]), (kind, request_id))
        return message

    def snapshot(self, client: ClientNetwork, version: int, card_ids: list[str]) -> Message:
        state = self.message(client, "state")
        hand = self.message(client, "hand")
        for message in (state, hand):
            self.assertEqual(message["payload"]["state_version"], version)
        self.assertEqual([card["card_id"] for card in hand["payload"]["cards"]], card_ids)
        return state

    def test_four_players_send_interleaved_requests_with_isolated_hands(self) -> None:
        address = self.start_server(TCPServer(DEFAULT_HOST, 0, game=ScriptedGame()))
        clients = [self.connect_client(address) for _ in range(4)]
        for version, joining in enumerate(clients, 1):
            reply = self.message(joining, "ack", joining.send("join", {"name": f"玩家{version}"}))
            self.assertEqual(reply["payload"]["player_id"], f"p{version}")
            for client in clients[:version]:
                self.snapshot(client, version, [])

        self.message(clients[0], "ack", clients[0].send("start", {}))
        for index, client in enumerate(clients, 1):
            self.snapshot(client, 5, [f"p{index}-card"])

        # 兩輪都讓四個 Client 一起排入請求。跨連線先後交由 TCP Server 決定。
        barrier = Barrier(len(clients), timeout=_TIMEOUT)

        def send_ready(client: ClientNetwork) -> list[int]:
            request_ids = []
            for ready in (True, False):
                barrier.wait()
                request_ids.append(client.send("ready", {"ready": ready}))
            return request_ids

        with ThreadPoolExecutor(max_workers=4) as executor:
            numbers = list(executor.map(send_ready, clients))
        self.assertEqual(numbers, [[3, 4], [2, 3], [2, 3], [2, 3]])

        full_states = []
        for index, client in enumerate(clients, 1):
            replies = []
            states = []
            for version in range(6, 14):
                event = client.events.get(timeout=_TIMEOUT)
                self.assertEqual(event["kind"], "message", event)
                state = event["message"]
                if state["type"] == "ack":
                    replies.append(state["request_id"])
                    state = self.message(client, "state")
                self.assertEqual(state["type"], "state")
                self.assertIsNone(state["request_id"])
                self.assertEqual(state["payload"]["state_version"], version)
                states.append(state)
                hand = self.message(client, "hand")
                self.assertEqual(hand["payload"], {
                    "state_version": version,
                    "cards": [{"card_id": f"p{index}-card", "rank": "Q"}],
                })
            self.assertEqual(replies, numbers[index - 1])
            full_states.append(states)
        self.assertTrue(all(states == full_states[0] for states in full_states))

    def test_fifth_player_is_rejected_until_seat_frees_and_can_reconnect(self) -> None:
        # 使用 Server 現有測試核心，涵蓋實際命令列入口採用的房間上限。
        address = self.start_server(TCPServer(DEFAULT_HOST, 0))
        players = [self.connect_client(address) for _ in range(MAX_PLAYERS)]
        for index, client in enumerate(players, 1):
            joined = self.message(client, "ack", client.send("join", {"name": f"玩家{index}"}))
            self.assertEqual(joined["payload"]["player_id"], f"p{index}")

        extra = self.connect_client(address)
        blocked = self.message(extra, "error", extra.send("join", {"name": "候補"}))
        self.assertEqual(blocked["payload"]["code"], "room_full")
        first = players[0]
        self.message(first, "ack", first.send("leave", {}))
        self.assertEqual(first.events.get(timeout=_TIMEOUT)["kind"], "disconnected")
        admitted = self.message(extra, "ack", extra.send("join", {"name": "候補"}))
        self.assertEqual(admitted["payload"]["player_id"], f"p{MAX_PLAYERS + 1}")

        self.message(extra, "ack", extra.send("leave", {}))
        self.assertEqual(extra.events.get(timeout=_TIMEOUT)["kind"], "disconnected")
        self.connect(first, address)
        fresh_id = first.send("join", {"name": "重新加入"})
        self.assertEqual(fresh_id, 1)
        rejoined = self.message(first, "ack", fresh_id)
        self.assertEqual(rejoined["payload"]["player_id"], f"p{MAX_PLAYERS + 2}")

    def test_incomplete_request_does_not_block_other_connection(self) -> None:
        address = self.start_server(TCPServer(DEFAULT_HOST, 0))
        with socket.create_connection(address, timeout=_TIMEOUT) as partial:
            # 只送出一段 JSON。先驗證其他連線的回覆，再送 EOF 測試清理。
            partial.sendall(b'{"type":"join",')
            healthy = self.connect_client(address)
            self.message(healthy, "ack", healthy.send("join", {"name": "其他玩家"}))
            partial.shutdown(socket.SHUT_WR)
            self.assertEqual(partial.recv(1), b"")
            self.message(healthy, "rule_result", healthy.send("rule_query", {"rule_id": None}))

    def test_server_can_rebind_used_port_after_peer_eof(self) -> None:
        server = TCPServer(DEFAULT_HOST, 0)
        address = self.start_server(server)
        with socket.create_connection(address, timeout=_TIMEOUT) as client:
            request = Message(type="join", request_id=1, payload={"name": "初次加入"})
            client.sendall(encode_message(request))
            (reply,) = _read_wire_messages(client, 1)
            self.assertEqual(reply["type"], "ack")
            # 用戶端先送 FIN，讓 Server 完成被動關閉，再停止監聽和重新綁定。
            client.shutdown(socket.SHUT_WR)
            self.assertEqual(client.recv(1), b"")
        server.close()

        actual = self.start_server(TCPServer(*address))
        self.assertEqual(actual, address)
        restarted = self.connect_client(actual)
        self.message(restarted, "rule_result", restarted.send("rule_query", {"rule_id": None}))

    def test_cancelled_pending_connect_cannot_publish_stale_events(self) -> None:
        old_address = self.start_server(TCPServer(DEFAULT_HOST, 0))
        new_address = self.start_server(TCPServer(DEFAULT_HOST, 0))
        original_connect = socket.create_connection
        old_worker: Queue[Thread] = Queue()
        allow_old_connection = Event()
        self.addCleanup(allow_old_connection.set)
        client = ClientNetwork()
        self.addCleanup(client.close)

        def delayed_connect(address, *args, **kwargs):
            if address == old_address:
                old_worker.put(current_thread())
                if not allow_old_connection.wait(_TIMEOUT):
                    raise TimeoutError("測試未放行舊連線")
            return original_connect(address, *args, **kwargs)

        # 模擬舊的背景連線先卡住。新連線完成後，才讓舊連線繼續執行。
        with patch.object(socket, "create_connection", side_effect=delayed_connect):
            client.connect(*old_address)
            worker = old_worker.get(timeout=_TIMEOUT)
            client.close()
            self.connect(client, new_address)
            allow_old_connection.set()
            worker.join(_TIMEOUT)
            self.assertFalse(worker.is_alive())

        number = client.send("rule_query", {"rule_id": None})
        self.assertEqual(number, 1)
        self.message(client, "rule_result", number)
        self.assertTrue(client.events.empty())

    def test_nonreading_client_times_out_and_healthy_client_continues(self) -> None:
        server = SmallSendBufferServer()
        address = self.start_server(server)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as slow:
            slow.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2048)
            slow.settimeout(_TIMEOUT)
            slow.connect(address)
            slow.sendall(encode_message(Message(type="join", request_id=1, payload={"name": "慢速"})))
            replies = _read_wire_messages(slow, 3)
            self.assertEqual([reply["type"] for reply in replies], ["ack", "state", "hand"])
            self.assertEqual(replies[0]["payload"]["player_id"], "p1")

            healthy = self.connect_client(address)
            self.message(healthy, "ack", healthy.send("join", {"name": "其他玩家"}))
            self.snapshot(healthy, 2, [])
            slow_host, slow_port = slow.getsockname()
            receive_buffer = slow.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
            first_version = 3
            attempts: list[SlowWrite] = []

            # p1 保持連線且不再讀取。不同系統可先接納不同大小的資料；
            # 每批都確認 p2 完整收件，直到觀察到實際寫入失敗才驗證離線推送。
            with self.assertLogs("server.server", level="WARNING") as warnings:
                for _ in range(_MAX_BACKPRESSURE_BATCHES):
                    self.message(healthy, "ack", healthy.send("start", {}))
                    end_version = first_version + _SNAPSHOT_COUNT
                    for version in range(first_version, end_version):
                        self.snapshot(healthy, version, ["p2-card"])
                    first_version = end_version

                    try:
                        attempted = server.slow_writes.get(timeout=_TIMEOUT)
                    except Empty:
                        self.fail(f"未取得慢速連線的寫入結果，最後已收到版本 {end_version - 1}")
                    attempts.append(attempted)
                    if not attempted.sent:
                        break
                else:
                    self.fail(
                        f"{_MAX_BACKPRESSURE_BATCHES} 批寫入皆成功，未觸發背壓逾時。"
                        f" SO_RCVBUF={receive_buffer}，寫入紀錄={attempts}"
                    )

            failure = f"連線 {slow_host}:{slow_port} 傳送失敗：TimeoutError"
            self.assertTrue(any(failure in line for line in warnings.output), warnings.output)
            state = self.snapshot(healthy, first_version, ["p2-card"])
            self.assertEqual([row["player_id"] for row in state["payload"]["players"]], ["p2"])
            self.message(healthy, "rule_result", healthy.send("rule_query", {"rule_id": None}))


if __name__ == "__main__":
    unittest.main()
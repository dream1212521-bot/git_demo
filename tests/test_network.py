"""透過本機 IPv4 TCP 測試連線、訊框收發與資源清理。"""

import select
import socket
import unittest
from queue import Queue
from threading import Thread, current_thread

from client.network import ClientNetwork
from common.constants import DEFAULT_HOST, MAX_FRAME_BYTES
from common.protocol import GameResult, Message, MessageDecoder, NetworkEvent, encode_message
from server.server import TCPServer

_TIMEOUT = 5.0


def _rule_reply(request: Message) -> Message:
    """測試替身將查詢 ID 放在協定定義的 RuleItem 中，便於比對收件人。"""
    rule_id = request["payload"]["rule_id"]
    items = [{"id": rule_id, "question": "測試問題", "answer": "測試答案"}]
    return Message(
        type="rule_result", request_id=request["request_id"], payload={"items": items}
    )


def _read_wire_messages(client: socket.socket, count: int) -> list[Message]:
    decoder = MessageDecoder()
    messages: list[Message] = []
    while len(messages) < count:
        chunk = client.recv(4096)
        if not chunk:
            raise AssertionError("收到完整回覆前，伺服器已關閉連線")
        for item in decoder.feed(chunk):
            if "code" in item:
                raise AssertionError(f"伺服器送出無法解碼的訊框：{item}")
            messages.append(item)
    if len(messages) != count:
        raise AssertionError("收到的回覆數量不符預期")
    return messages


class ObservedServer(TCPServer):
    """讓測試等到接收執行緒真的啟動，避免用固定睡眠推測時序。"""

    def __init__(self) -> None:
        super().__init__(DEFAULT_HOST, 0, reply=_rule_reply)
        self.accepted: Queue[tuple[str, int]] = Queue()

    def _start_receiver(self, connection: socket.socket, address: tuple[str, int]) -> None:
        super()._start_receiver(connection, address)
        self.accepted.put(address)


class ServerLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        # 由作業系統分配埠，避免影響手動測試或電腦上的其他服務。
        self.server = ObservedServer()
        self.addCleanup(self.server.close)
        self.address = self.server.start()

    def connect_client(self) -> socket.socket:
        client = socket.create_connection(self.address, timeout=_TIMEOUT)
        self.addCleanup(client.close)
        return client

    def test_close_disconnects_four_accepted_clients(self) -> None:
        clients = [self.connect_client() for _ in range(4)]
        accepted = {self.server.accepted.get(timeout=_TIMEOUT) for _ in clients}
        self.assertEqual(accepted, {client.getsockname() for client in clients})

        self.server.close()
        for client in clients:
            self.assertEqual(client.recv(1), b"")

    def test_client_eof_leaves_other_connections_usable(self) -> None:
        first = self.connect_client()
        second = self.connect_client()
        accepted = {self.server.accepted.get(timeout=_TIMEOUT) for _ in range(2)}
        self.assertEqual(accepted, {first.getsockname(), second.getsockname()})

        # 半關閉送出方向後，仍可接收 Server 的 EOF，確認該 Socket 已被清理。
        first.shutdown(socket.SHUT_WR)
        self.assertEqual(first.recv(1), b"")

        third = self.connect_client()
        self.assertEqual(self.server.accepted.get(timeout=_TIMEOUT), third.getsockname())
        # 此時仍開啟的第二條連線不應可讀到資料或 EOF。
        readable, _, _ = select.select([second], [], [], 0.1)
        self.assertEqual(readable, [])
        for client in (second, third):
            client.shutdown(socket.SHUT_WR)
            self.assertEqual(client.recv(1), b"")

    def test_close_is_repeatable_and_releases_idle_listener(self) -> None:
        self.server.close()
        self.server.close()

        replacement = TCPServer(*self.address)
        self.addCleanup(replacement.close)
        self.assertEqual(replacement.start(), self.address)

    def test_occupied_port_is_reported_and_bind_can_be_retried(self) -> None:
        competing = TCPServer(*self.address)
        self.addCleanup(competing.close)
        with self.assertRaises(OSError):
            competing.start()

        self.server.close()
        self.assertEqual(competing.start(), self.address)


class MessageExchangeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = TCPServer(DEFAULT_HOST, 0, reply=_rule_reply)
        self.addCleanup(self.server.close)
        self.address = self.server.start()

    def new_client(self) -> ClientNetwork:
        client = ClientNetwork()
        self.addCleanup(client.close)
        return client

    def next_event(self, client: ClientNetwork, kind: str) -> NetworkEvent:
        event = client.events.get(timeout=_TIMEOUT)
        self.assertEqual(event["kind"], kind, event)
        return event

    def assert_rule_reply(self, client: ClientNetwork, request_id: int, rule_id: str) -> None:
        event = self.next_event(client, "message")
        request = Message(type="rule_query", request_id=request_id, payload={"rule_id": rule_id})
        expected = _rule_reply(request)
        self.assertEqual(event, {"kind": "message", "message": expected})

    def test_two_clients_receive_only_their_own_replies_in_order(self) -> None:
        first, second = self.new_client(), self.new_client()
        for client in (first, second):
            client.connect(*self.address)
        for client in (first, second):
            self.next_event(client, "connected")

        # 兩條連線各自從 1 編號，且交錯送出不同的中文查詢資料。
        clients_and_queries = ((first, "小青"), (second, "小林"))
        for request_id in (1, 2):
            for client, name in clients_and_queries:
                actual = client.send("rule_query", {"rule_id": f"{name}{request_id}"})
                self.assertEqual(actual, request_id)
        for client, name in clients_and_queries:
            for request_id in (1, 2):
                self.assert_rule_reply(client, request_id, f"{name}{request_id}")

    def test_server_handles_chunks_and_recovers_after_bad_frames(self) -> None:
        requests = [
            Message(type="rule_query", request_id=number, payload={"rule_id": "規則"})
            for number in (1, 2)
        ]
        first, second = [encode_message(request) for request in requests]
        split = first.index("規".encode("utf-8")) + 1
        bad_envelope = b'{"type":"rule_query","request_id":3,"payload":[] }\n'
        with socket.create_connection(self.address, timeout=_TIMEOUT) as client:
            client.sendall(first[:split])
            client.sendall(first[split:] + b"{\n" + bad_envelope + second)
            replies = _read_wire_messages(client, 4)
        self.assertEqual(replies[0], _rule_reply(requests[0]))
        self.assertEqual(replies[1]["type"], "error")
        self.assertIsNone(replies[1]["request_id"])
        self.assertEqual(replies[1]["payload"]["code"], "invalid_json")
        self.assertEqual(replies[2]["type"], "error")
        self.assertEqual(replies[2]["request_id"], 3)
        self.assertEqual(replies[2]["payload"]["code"], "invalid_message")
        self.assertEqual(replies[3], _rule_reply(requests[1]))

    def test_oversized_frame_closes_only_its_connection(self) -> None:
        healthy = self.new_client()
        healthy.connect(*self.address)
        self.next_event(healthy, "connected")
        with socket.create_connection(self.address, timeout=_TIMEOUT) as oversized:
            oversized.sendall(b" " * (MAX_FRAME_BYTES + 1))
            (reply,) = _read_wire_messages(oversized, 1)
            self.assertEqual(reply["type"], "error")
            self.assertIsNone(reply["request_id"])
            self.assertEqual(reply["payload"]["code"], "message_too_large")
            self.assertEqual(oversized.recv(1), b"")

        self.assertEqual(healthy.send("rule_query", {"rule_id": "仍可通訊"}), 1)
        self.assert_rule_reply(healthy, 1, "仍可通訊")

    def test_client_reports_server_shutdown(self) -> None:
        client = self.new_client()
        client.connect(*self.address)
        self.next_event(client, "connected")
        self.server.close()
        self.next_event(client, "disconnected")
        with self.assertRaises(ConnectionError):
            client.send("rule_query", {"rule_id": None})

    def test_client_can_close_twice_and_reconnect_with_fresh_ids(self) -> None:
        client = self.new_client()
        client.connect(*self.address)
        self.next_event(client, "connected")
        self.assertEqual(client.send("rule_query", {"rule_id": "原連線"}), 1)
        self.assert_rule_reply(client, 1, "原連線")
        client.close()
        client.close()
        self.next_event(client, "disconnected")
        self.assertTrue(client.events.empty())

        client.connect(*self.address)
        self.next_event(client, "connected")
        self.assertEqual(client.send("rule_query", {"rule_id": "新連線"}), 1)
        self.assert_rule_reply(client, 1, "新連線")

    def test_client_reports_connection_failure(self) -> None:
        client = self.new_client()
        # 綁住一個 TCP 埠但不 listen，測試實際連線失敗並避免埠被其他程式占用。
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as idle:
            idle.bind((DEFAULT_HOST, 0))
            client.connect(*idle.getsockname())
            self.next_event(client, "connect_failed")


class RecordingGame:
    """紀錄核心收到的參數與執行緒，讓測試驗證身分和事件次序。"""

    def __init__(self) -> None:
        self.calls: Queue[tuple[Thread, str | None, Message | None]] = Queue()
        self.next_player = 1

    def handle(self, player_id: str | None, request: Message) -> GameResult:
        self.calls.put((current_thread(), player_id, request))
        message_type = request["type"]
        request_id = request["request_id"]
        if message_type == "rule_query":
            reply = _rule_reply(request)
        elif message_type == "join" and request["payload"]["name"] != "拒絕":
            reply = Message(type="ack", request_id=request_id, payload={"player_id": f"p{self.next_player}"})
            self.next_player += 1
        elif player_id is None:
            reply = Message(type="error", request_id=request_id, payload={"code": "not_joined", "message": "測試拒絕"})
        else:
            reply = Message(type="ack", request_id=request_id, payload={})
        return GameResult(reply=reply, public_messages=[], private_messages={})

    def disconnect(self, player_id: str) -> None:
        self.calls.put((current_thread(), player_id, None))


class GameDispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = RecordingGame()
        self.server = TCPServer(DEFAULT_HOST, 0, game=self.game)
        self.addCleanup(self.server.close)
        self.address = self.server.start()

    def connect_client(self) -> socket.socket:
        client = socket.create_connection(self.address, timeout=_TIMEOUT)
        self.addCleanup(client.close)
        return client

    def send(self, client: socket.socket, message_type: str, request_id: int, **payload: object) -> Message:
        client.sendall(encode_message(Message(type=message_type, request_id=request_id, payload=payload)))
        (reply,) = _read_wire_messages(client, 1)
        self.assertEqual(reply["request_id"], request_id)
        return reply

    def next_call(self, player_id: str | None, request_type: str | None) -> Thread:
        thread, actual_id, request = self.game.calls.get(timeout=_TIMEOUT)
        self.assertEqual(actual_id, player_id)
        self.assertEqual(request["type"] if request is not None else None, request_type)
        return thread

    def test_two_clients_use_socket_identity_and_one_game_thread(self) -> None:
        first, second = self.connect_client(), self.connect_client()
        self.assertEqual(self.send(first, "join", 1, name=" 小青 ")["payload"], {"player_id": "p1"})
        self.assertEqual(self.send(second, "join", 1, name="小林")["payload"], {"player_id": "p2"})
        thread, player_id, request = self.game.calls.get(timeout=_TIMEOUT)
        self.assertIsNone(player_id)
        self.assertEqual(request, Message(type="join", request_id=1, payload={"name": "小青"}))
        self.assertIs(self.next_call(None, "join"), thread)

        forged = self.send(second, "ready", 2, ready=True, player_id="p1")
        self.assertEqual(forged["payload"]["code"], "invalid_message")
        self.assertEqual(self.send(second, "ready", 2, ready=True)["type"], "ack")
        self.assertEqual(self.send(first, "ready", 2, ready=True)["type"], "ack")
        self.assertIs(self.next_call("p2", "ready"), thread)
        self.assertIs(self.next_call("p1", "ready"), thread)

    def test_invalid_unknown_and_duplicate_requests_do_not_reach_core(self) -> None:
        client = self.connect_client()
        self.assertEqual(self.send(client, "ready", 1, ready=True)["payload"]["code"], "not_joined")
        thread = self.next_call(None, "ready")
        cases = (
            ("rule_query", 1, {"rule_id": None}, "duplicate_request"),
            ("mystery", 2, {}, "unknown_type"),
            ("play", 2, {"round_id": True, "turn_id": 2, "card_ids": ["c1"]}, "invalid_message"),
            ("play", 2, {"round_id": 1, "turn_id": 2, "card_ids": [12]}, "invalid_message"),
        )
        for kind, number, payload, expected in cases:
            with self.subTest(kind=kind, payload=payload):
                self.assertEqual(self.send(client, kind, number, **payload)["payload"]["code"], expected)
        client.sendall(b'{"type":"rule_query","request_id":0,"payload":{"rule_id":null}}\n')
        (invalid,) = _read_wire_messages(client, 1)
        self.assertIsNone(invalid["request_id"])
        self.assertEqual(invalid["payload"]["code"], "invalid_message")

        self.assertEqual(self.send(client, "rule_query", 2, rule_id=None)["type"], "rule_result")
        self.assertIs(self.next_call(None, "rule_query"), thread)
        self.assertEqual(self.send(client, "rule_query", 1, rule_id=None)["payload"]["code"], "duplicate_request")
        self.assertTrue(self.game.calls.empty())

    def test_join_error_keeps_connection_unbound_and_leave_ack_precedes_eof(self) -> None:
        client = self.connect_client()
        self.assertEqual(self.send(client, "join", 1, name="拒絕")["type"], "error")
        thread = self.next_call(None, "join")
        self.assertEqual(self.send(client, "join", 2, name="小青")["type"], "ack")
        self.assertIs(self.next_call(None, "join"), thread)

        self.assertEqual(self.send(client, "leave", 3)["type"], "ack")
        self.assertEqual(client.recv(1), b"")
        self.assertIs(self.next_call("p1", "leave"), thread)
        self.server.close()
        self.assertTrue(self.game.calls.empty())

    def test_give_up_uses_socket_identity_and_rejects_duplicate(self) -> None:
        client = self.connect_client()
        self.assertEqual(self.send(client, "join", 1, name="小青")["type"], "ack")
        game_thread = self.next_call(None, "join")
        payload = {"round_id": 1, "turn_id": 4}
        self.assertEqual(self.send(client, "give_up", 5, **payload), Message(
            type="ack", request_id=5, payload={},
        ))
        thread, player_id, request = self.game.calls.get(timeout=_TIMEOUT)
        self.assertIs(thread, game_thread)
        self.assertEqual(player_id, "p1")
        self.assertEqual(request, Message(type="give_up", request_id=5, payload=payload))

        for number in (5, 4):
            with self.subTest(request_id=number):
                reply = self.send(client, "give_up", number, **payload)
                self.assertEqual((reply["type"], reply["payload"]["code"]),
                                 ("error", "duplicate_request"))
        # 接下來仍可以在原連線查詢，放棄質疑沒有解除身分或關閉 Socket。
        self.assertEqual(self.send(client, "rule_query", 6, rule_id=None)["type"], "rule_result")
        self.assertIs(self.next_call("p1", "rule_query"), game_thread)
        self.assertTrue(self.game.calls.empty())

    def test_give_up_rejects_missing_or_extra_fields(self) -> None:
        client = self.connect_client()
        cases = ({}, {"round_id": 1}, {"turn_id": 4},
                 {"round_id": 1, "turn_id": 4, "player_id": "p2"})
        for payload in cases:
            with self.subTest(payload=payload):
                reply = self.send(client, "give_up", 1, **payload)
                self.assertEqual((reply["type"], reply["payload"]["code"]),
                                 ("error", "invalid_message"))
        # 欄位錯誤不進核心，也不消耗這個請求編號。
        self.assertEqual(self.send(client, "rule_query", 1, rule_id=None)["type"], "rule_result")
        self.next_call(None, "rule_query")
        self.assertTrue(self.game.calls.empty())

    def test_give_up_rejects_invalid_round_or_turn_numbers(self) -> None:
        client = self.connect_client()
        for field in ("round_id", "turn_id"):
            for value in (True, "1", 1.0, None, 0, -1):
                with self.subTest(field=field, value=value):
                    payload: dict[str, object] = {"round_id": 1, "turn_id": 4}
                    payload[field] = value
                    reply = self.send(client, "give_up", 1, **payload)
                    self.assertEqual((reply["type"], reply["payload"]["code"]),
                                     ("error", "invalid_message"))
        self.assertTrue(self.game.calls.empty())

    def test_give_up_forwards_core_error_and_consumes_request_number(self) -> None:
        client = self.connect_client()
        payload = {"round_id": 1, "turn_id": 4}
        self.assertEqual(self.send(client, "give_up", 1, **payload), Message(
            type="error", request_id=1, payload={"code": "not_joined", "message": "測試拒絕"},
        ))
        self.next_call(None, "give_up")
        # 格式合法時即使核心拒絕，也不能用同一編號再執行一次。
        reply = self.send(client, "give_up", 1, **payload)
        self.assertEqual((reply["type"], reply["payload"]["code"]), ("error", "duplicate_request"))
        self.assertEqual(self.send(client, "join", 2, name="小青")["type"], "ack")
        self.next_call(None, "join")
        self.assertTrue(self.game.calls.empty())

    def test_half_close_delivers_pending_reply_then_disconnects_on_same_thread(self) -> None:
        client = self.connect_client()
        self.assertEqual(self.send(client, "join", 1, name="小青")["type"], "ack")
        thread = self.next_call(None, "join")
        request = Message(type="ready", request_id=2, payload={"ready": True})
        client.sendall(encode_message(request))
        client.shutdown(socket.SHUT_WR)
        (reply,) = _read_wire_messages(client, 1)
        self.assertEqual(reply, Message(type="ack", request_id=2, payload={}))
        self.assertEqual(client.recv(1), b"")
        self.assertIs(self.next_call("p1", "ready"), thread)
        self.assertIs(self.next_call("p1", None), thread)
        self.server.close()
        self.assertTrue(self.game.calls.empty())

    def test_server_stop_cleans_up_joined_players(self) -> None:
        first, second = self.connect_client(), self.connect_client()
        self.send(first, "join", 1, name="小青")
        self.send(second, "join", 1, name="小林")
        thread = self.next_call(None, "join")
        self.assertIs(self.next_call(None, "join"), thread)
        self.server.close()

        disconnected = set()
        for _ in range(2):
            actual_thread, player_id, request = self.game.calls.get(timeout=_TIMEOUT)
            self.assertIs(actual_thread, thread)
            self.assertIsNone(request)
            disconnected.add(player_id)
        self.assertEqual(disconnected, {"p1", "p2"})
        self.assertTrue(self.game.calls.empty())


if __name__ == "__main__":
    unittest.main()
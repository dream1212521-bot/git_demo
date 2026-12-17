"""透過本機 IPv4 TCP 測試連線、訊框收發與資源清理。"""

import select
import socket
import unittest
from queue import Queue

from client.network import ClientNetwork
from common.constants import DEFAULT_HOST, MAX_FRAME_BYTES
from common.protocol import Message, MessageDecoder, NetworkEvent, encode_message
from server.server import TCPServer

_TIMEOUT = 5.0


def _rule_reply(request: Message) -> Message:
    """測試替身將查詢 ID 放在協定定義的 RuleItem 中，便於比對收件人。"""
    rule_id = request["payload"]["rule_id"]
    items = [{"id": rule_id, "question": "測試問題", "answer": "測試答案"}]
    return Message(
        type="rule_result", request_id=request["request_id"], payload={"items": items}
    )


class ObservedServer(TCPServer):
    """讓測試等到接收執行緒真的啟動，避免用固定睡眠推測時序。"""

    def __init__(self) -> None:
        super().__init__(DEFAULT_HOST, 0, reply=_rule_reply)
        self.accepted: Queue[tuple[str, int]] = Queue()

    def _receive(self, connection: socket.socket, address: tuple[str, int]) -> None:
        self.accepted.put(address)
        super()._receive(connection, address)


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

    def read_wire_messages(self, client: socket.socket, count: int) -> list[Message]:
        decoder = MessageDecoder()
        messages: list[Message] = []
        while len(messages) < count:
            chunk = client.recv(4096)
            self.assertTrue(chunk, "收到完整回覆前，伺服器已關閉連線")
            for item in decoder.feed(chunk):
                if "code" in item:
                    self.fail(f"伺服器送出無法解碼的訊框：{item}")
                messages.append(item)
        self.assertEqual(len(messages), count)
        return messages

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
            replies = self.read_wire_messages(client, 4)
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
            (reply,) = self.read_wire_messages(oversized, 1)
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


if __name__ == "__main__":
    unittest.main()
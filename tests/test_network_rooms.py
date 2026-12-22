"""透過真實 TCP 驗證編號房間及舊版共用房。"""

import json
import socket
import unittest
from unittest.mock import Mock, patch

from client.network import ClientNetwork
from common.protocol import GameResult, Message, encode_message
from server.server import TCPServer
from tests.network_demo import DemoGame


class RejectJoinGame(DemoGame):
    def handle(self, player_id: str | None, request: Message) -> GameResult:
        if request["type"] == "join":
            return GameResult(
                reply=Message(type="error", request_id=request["request_id"],
                              payload={"code": "wrong_phase", "message": "測試拒絕加入"}),
                public_messages=[], private_messages={},
            )
        return super().handle(player_id, request)


class NetworkRoomTests(unittest.TestCase):
    def start(self, factory=DemoGame) -> None:
        self.server = TCPServer(port=0, game_factory=factory)
        self.addCleanup(self.server.close)
        self.address = self.server.start()

    def client(self) -> ClientNetwork:
        client = ClientNetwork()
        self.addCleanup(client.close)
        client.connect(*self.address)
        self.assertEqual(client.events.get(timeout=5)["kind"], "connected")
        return client

    def message(self, client, kind, number=None):
        event = client.events.get(timeout=5)
        self.assertEqual(event["kind"], "message", event)
        message = event["message"]
        self.assertEqual((message["type"], message["request_id"]), (kind, number), message)
        return message["payload"]

    def request(self, client, kind, expected="ack", **payload):
        return self.message(client, expected, client.send(kind, payload))

    def snapshot(self, client, *names):
        state = self.message(client, "state")
        hand = self.message(client, "hand")
        self.assertEqual(state["state_version"], hand["state_version"])
        self.assertEqual([player["name"] for player in state["players"]], list(names))
        return state, hand

    def create(self, client, name):
        reply = self.request(client, "join", name=name, room_id="")
        self.assertEqual(reply["player_id"], "p1")
        self.assertRegex(reply["room_id"], r"^[0-9]{4}$")
        self.snapshot(client, name)
        return reply["room_id"]

    def ping(self, client):
        # 同連線的查詢回覆也用來確認前面沒有非預期的推送。
        self.request(client, "rule_query", "rule_result", rule_id=None)

    def test_create_and_join_by_room_id_preserve_leading_zeroes(self):
        self.start()
        first, second = self.client(), self.client()
        room = self.create(first, "甲")
        self.assertEqual(room, "0000")
        self.assertEqual(self.request(second, "join", name="乙", room_id=room),
                         {"player_id": "p2", "room_id": room})
        first_state, _ = self.snapshot(first, "甲", "乙")
        second_state, _ = self.snapshot(second, "甲", "乙")
        self.assertEqual(first_state, second_state)
        self.assertTrue(second_state["players"][0]["is_host"])

    def test_multiple_queued_creates_have_unique_codes_and_cores(self):
        self.start()
        clients = [self.client() for _ in range(3)]
        numbers = [client.send("join", {"name": str(index), "room_id": ""})
                   for index, client in enumerate(clients)]
        codes = set()
        for index, (client, number) in enumerate(zip(clients, numbers)):
            reply = self.message(client, "ack", number)
            self.assertEqual(reply["player_id"], "p1")
            self.assertRegex(reply["room_id"], r"^[0-9]{4}$")
            codes.add(reply["room_id"])
            state, _ = self.snapshot(client, str(index))
            self.assertEqual(state["state_version"], 1)
            self.ping(client)
        self.assertEqual(codes, {"0000", "0001", "0002"})

    def test_unknown_and_malformed_room_ids_allow_retry(self):
        self.start()
        owner, guest = self.client(), self.client()
        room = self.create(owner, "甲")
        for value in ("0", "00000", "A000", " 000", "０１２３", "¹²³⁴", 0, False, None, []):
            with self.subTest(value=value):
                error = self.request(guest, "join", "error", name="乙", room_id=value)
                self.assertEqual(error["code"], "invalid_message")
        error = self.request(guest, "join", "error", name="乙", room_id="9999")
        self.assertEqual(error["code"], "room_not_found")
        error = self.request(guest, "join", "error", name="乙", room_id=room, player_id="p1")
        self.assertEqual(error["code"], "invalid_message")
        self.assertEqual(self.request(guest, "join", name="乙", room_id=room)["player_id"], "p2")
        for client in (owner, guest):
            self.snapshot(client, "甲", "乙")

    def test_room_lookup_error_consumes_request_id_but_format_error_does_not(self):
        self.start()
        with socket.create_connection(self.address, timeout=5) as wire:
            with wire.makefile("rb") as reader:
                for room, number, code in (("bad", 1, "invalid_message"),
                                           ("9999", 1, "room_not_found"),
                                           ("", 1, "duplicate_request")):
                    request = Message(type="join", request_id=number,
                                      payload={"name": "甲", "room_id": room})
                    wire.sendall(encode_message(request))
                    reply = json.loads(reader.readline())
                    self.assertEqual((reply["type"], reply["request_id"], reply["payload"]["code"]),
                                     ("error", number, code))

    def test_full_room_rejects_fifth_then_allows_other_room(self):
        self.start()
        members = [self.client()]
        room = self.create(members[0], "1")
        for count in range(2, 5):
            client = self.client()
            self.assertEqual(self.request(client, "join", name=str(count), room_id=room)["player_id"],
                             f"p{count}")
            members.append(client)
            for member in members:
                self.snapshot(member, *(str(index) for index in range(1, count + 1)))
        fifth = self.client()
        self.assertEqual(self.request(fifth, "join", "error", name="5", room_id=room)["code"],
                         "room_full")
        self.assertNotEqual(self.create(fifth, "5"), room)
        for member in members:
            self.ping(member)

    def test_started_room_rejects_join_and_other_room_accepts(self):
        self.start()
        owner, partner, guest = self.client(), self.client(), self.client()
        room = self.create(owner, "甲")
        self.request(partner, "join", name="乙", room_id=room)
        for client in (owner, partner):
            self.snapshot(client, "甲", "乙")
        self.request(owner, "start")
        for client in (owner, partner):
            self.assertEqual(self.snapshot(client, "甲", "乙")[0]["phase"], "PLAYER_TURN")
        self.assertEqual(self.request(guest, "join", "error", name="丙", room_id=room)["code"],
                         "wrong_phase")
        self.assertNotEqual(self.create(guest, "丙"), room)

    def test_joined_socket_cannot_switch_or_create_another_room(self):
        self.start()
        first, second = self.client(), self.client()
        room = self.create(first, "甲")
        other = self.create(second, "乙")
        for fields in ({"room_id": room}, {"room_id": other}, {"room_id": ""}, {}):
            self.assertEqual(self.request(first, "join", "error", name="偽名", **fields)["code"],
                             "already_joined")
        self.request(first, "ready", ready=True)
        self.snapshot(first, "甲")
        self.ping(second)
        third = self.client()
        self.assertEqual(self.request(third, "join", name="丙", room_id=room)["player_id"], "p2")
        self.snapshot(first, "甲", "丙")
        self.snapshot(third, "甲", "丙")

    def test_legacy_clients_share_default_room_with_original_ack(self):
        self.start()
        first, second, numbered = self.client(), self.client(), self.client()
        self.assertEqual(self.request(first, "join", name="甲"), {"player_id": "p1"})
        self.snapshot(first, "甲")
        self.create(numbered, "編號房")
        self.assertEqual(self.request(second, "join", name="乙"), {"player_id": "p2"})
        self.snapshot(first, "甲", "乙")
        self.snapshot(second, "甲", "乙")
        self.ping(numbered)

    def test_numbered_room_routes_give_up_with_private_hands(self):
        self.start()
        first, second, other = self.client(), self.client(), self.client()
        room = self.create(first, "甲")
        self.create(other, "另一房")
        self.request(second, "join", name="乙", room_id=room)
        for client in (first, second):
            self.snapshot(client, "甲", "乙")
        self.request(first, "start")
        for client in (first, second):
            self.snapshot(client, "甲", "乙")
        self.request(second, "give_up", round_id=1, turn_id=1)
        for index, client in enumerate((first, second), 1):
            state, hand = self.snapshot(client, "甲", "乙")
            self.assertEqual(state["state_version"], 4)
            self.assertEqual([card["card_id"] for card in hand["cards"]], [f"p{index}-card"])
        self.ping(other)

    def test_failed_factory_or_rejected_join_does_not_publish_room(self):
        default = DemoGame()
        factory = Mock(side_effect=[default, RuntimeError(), default, RejectJoinGame(), DemoGame()])
        self.start(factory)
        client = self.client()
        for expected in ("room_unavailable", "room_unavailable", "wrong_phase"):
            error = self.request(client, "join", "error", name="甲", room_id="")
            self.assertEqual(error["code"], expected)
            probe = self.request(client, "join", "error", name="甲", room_id="0000")
            self.assertEqual(probe["code"], "room_not_found")
        self.assertEqual(self.create(client, "甲"), "0000")

    def test_failed_create_ack_leaves_no_room(self):
        self.start()
        original = self.server._send

        def fail_create_ack(client, frames):
            if b'"room_id":"0000"' in frames:
                return False
            return original(client, frames)

        first = self.client()
        with patch.object(self.server, "_send", side_effect=fail_create_ack):
            first.send("join", {"name": "甲", "room_id": ""})
            self.assertEqual(first.events.get(timeout=5)["kind"], "disconnected")
        next_client = self.client()
        error = self.request(next_client, "join", "error", name="乙", room_id="0000")
        self.assertEqual(error["code"], "room_not_found")
        self.assertEqual(self.create(next_client, "乙"), "0000")


if __name__ == "__main__":
    unittest.main()
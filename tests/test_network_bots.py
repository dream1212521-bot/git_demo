"""以替身 Game 經真實 TCP 驗收 Bot 大廳通訊與房間分流。"""

import logging
import sys
import unittest
from unittest.mock import patch

from client.network import ClientNetwork
from common.constants import MAX_PLAYERS
from common.protocol import GameResult, Message
from server.server import TCPServer
from tests.test_network_room_lifecycle import RoomLifecycleGame


class BotDemoGame(RoomLifecycleGame):
    """只模擬座位規則與多版本回傳，供 A 驗收通訊。"""

    def __init__(self):
        super().__init__()
        self.bots = []
        self.bot_requests = []
        self.last_private_ids = set()

    def handle(self, player_id, request):
        kind, number = request["type"], request["request_id"]
        if kind not in ("add_bot", "remove_bot"):
            result = super().handle(player_id, request)
            if kind == "start" and self.bots and result["reply"]["type"] == "ack":
                # 模擬 B 自動推進後，合併第二份快照。此替身不執行決策。
                step = self.snapshot(None)
                result["public_messages"].extend(step["public_messages"])
                for pid, messages in step["private_messages"].items():
                    result["private_messages"].setdefault(pid, []).extend(messages)
            return result

        self.bot_requests.append((player_id, kind, request["payload"]))
        if self.phase != "LOBBY":
            error = "wrong_phase"
        elif player_id != next(iter(self.players), None):
            error = "not_host"
        elif kind == "add_bot" and len(self.players) == MAX_PLAYERS:
            error = "room_full"
        elif kind == "remove_bot" and not self.bots:
            error = "no_bot"
        else:
            if kind == "add_bot":
                bot_id = f"p{self.next_player}"
                self.next_player += 1
                self.bots.append(bot_id)
                self.players[bot_id] = f"Bot-{bot_id}"
            else:
                del self.players[self.bots.pop()]
            return self.snapshot(Message(type="ack", request_id=number, payload={}))
        return GameResult(
            reply=Message(type="error", request_id=number, payload={"code": error, "message": "替身拒絕"}),
            public_messages=[], private_messages={},
        )

    def snapshot(self, reply):
        result = super().snapshot(reply)
        for row in result["public_messages"][0]["payload"]["players"]:
            row["is_bot"] = row["player_id"] in self.bots
        # 刻意保留替身產生的 Bot 私牌，測試網路端只會依真人 Socket 收件。
        self.last_private_ids = set(result["private_messages"])
        return result

    def disconnect(self, player_id):
        result = super().disconnect(player_id)
        if result is not None:
            # 父類別會在快照建好後補上離線座位，因此也補齊新版欄位。
            for row in result["public_messages"][0]["payload"]["players"]:
                row.setdefault("is_bot", row["player_id"] in self.bots)
        return result


class NetworkBotTests(unittest.TestCase):
    def setUp(self):
        self.server = TCPServer(port=0, game_factory=BotDemoGame)
        self.addCleanup(self.server.close)
        self.address = self.server.start()

    def client(self):
        client = ClientNetwork()
        self.addCleanup(client.close)
        client.connect(*self.address)
        self.assertEqual(client.events.get(timeout=5)["kind"], "connected")
        return client

    def message(self, client, kind, request_id=None):
        event = client.events.get(timeout=5)
        self.assertEqual(event["kind"], "message", event)
        message = event["message"]
        self.assertEqual((message["type"], message["request_id"]), (kind, request_id), message)
        return message["payload"]

    def request(self, client, kind, expected="ack", **payload):
        return self.message(client, expected, client.send(kind, payload))

    def snapshot(self, client, version, *cards):
        state = self.message(client, "state")
        hand = self.message(client, "hand")
        self.assertEqual((state["state_version"], hand["state_version"]), (version, version))
        self.assertEqual([card["card_id"] for card in hand["cards"]], list(cards))
        return state

    def create(self, name):
        client = self.client()
        result = self.request(client, "join", name=name, room_id="")
        self.snapshot(client, 1)
        return result["room_id"], client

    def pair(self, name):
        room_id, host = self.create(name)
        guest = self.client()
        self.request(guest, "join", name=f"{name}Guest", room_id=room_id)
        self.assertEqual(self.snapshot(host, 2), self.snapshot(guest, 2))
        return room_id, host, guest

    def check_players(self, state, expected):
        self.assertEqual({row["player_id"]: row["is_bot"] for row in state["players"]}, expected)
        self.assertTrue(all(type(row["is_bot"]) is bool for row in state["players"]))

    def query(self, *clients):
        # 若先收到任何意外推送，message 會直接讓測試失敗。
        for client in clients:
            self.request(client, "rule_query", "rule_result", rule_id=None)

    def leave(self, client):
        self.request(client, "leave")
        self.assertEqual(client.events.get(timeout=5)["kind"], "disconnected")

    def test_host_adds_and_removes_bot_through_game_only(self):
        room_id, host, guest = self.pair("Alpha")
        for version, expected in (
            (3, {"p1": False, "p2": False, "p3": True}),
            (4, {"p1": False, "p2": False, "p3": True, "p4": True}),
        ):
            self.request(host, "add_bot")
            state = self.snapshot(host, version)
            self.check_players(state, expected)
            self.assertEqual(self.snapshot(guest, version), state)
        self.assertEqual(set(self.server._rooms[room_id].players), {"p1", "p2"})
        self.assertEqual(len(self.server._clients), 2)

        for version, expected in (
            (5, {"p1": False, "p2": False, "p3": True}),
            (6, {"p1": False, "p2": False}),
        ):
            self.request(host, "remove_bot")
            state = self.snapshot(host, version)
            self.check_players(state, expected)
            self.assertEqual(self.snapshot(guest, version), state)
        self.assertEqual(self.request(host, "remove_bot", "error")["code"], "no_bot")
        self.query(guest)
        self.assertEqual(self.server._rooms[room_id].game.bot_requests, [
            ("p1", "add_bot", {}), ("p1", "add_bot", {}),
            ("p1", "remove_bot", {}), ("p1", "remove_bot", {}), ("p1", "remove_bot", {}),
        ])

    def test_bad_payload_and_unjoined_requests_do_not_reach_game(self):
        room_id, host, _ = self.pair("Alpha")
        observer = self.client()
        for kind in ("add_bot", "remove_bot"):
            with self.subTest(kind=kind):
                for fields in ({"player_id": "p1"}, {"room_id": room_id}, {"bot_id": "p3"}):
                    self.assertEqual(self.request(host, kind, "error", **fields)["code"],
                                     "invalid_message")
                self.assertEqual(self.request(observer, kind, "error")["code"], "not_joined")
        self.assertEqual(self.server._rooms[room_id].game.bot_requests, [])
        self.assertEqual(self.server._default_room.game.bot_requests, [])
        self.query(host, observer)

    def test_core_errors_forward_to_requester_and_keep_room_state(self):
        room_id, host, guest = self.pair("Alpha")
        for kind in ("add_bot", "remove_bot"):
            self.assertEqual(self.request(guest, kind, "error")["code"], "not_host")
        for version in (3, 4):
            self.request(host, "add_bot")
            self.snapshot(host, version)
            self.snapshot(guest, version)
        self.assertEqual(self.request(host, "add_bot", "error")["code"], "room_full")
        self.request(host, "start")
        for client, cards in ((host, "Alpha-p1-card"), (guest, "Alpha-p2-card")):
            self.snapshot(client, 5, cards)
            self.snapshot(client, 6, cards)
        for kind in ("add_bot", "remove_bot"):
            self.assertEqual(self.request(host, kind, "error")["code"], "wrong_phase")
        self.query(host, guest)
        self.assertEqual(self.server._rooms[room_id].game.version, 6)

    def test_two_rooms_match_each_version_and_never_send_bot_private_hands(self):
        first, a, b = self.pair("Alpha")
        second, c, d = self.pair("Beta")
        observer = self.client()
        for host, guest in ((a, b), (c, d)):
            self.request(host, "add_bot")
            state = self.snapshot(host, 3)
            self.assertEqual(self.snapshot(guest, 3), state)
            self.check_players(state, {"p1": False, "p2": False, "p3": True})
        for room_id, label, host, guest, other in (
            (first, "Alpha", a, b, (c, d)),
            (second, "Beta", c, d, (a, b)),
        ):
            self.request(host, "start")
            host_states = [self.snapshot(host, version, f"{label}-p1-card") for version in (4, 5)]
            guest_states = [self.snapshot(guest, version, f"{label}-p2-card") for version in (4, 5)]
            self.assertEqual(host_states, guest_states)
            self.assertEqual(self.server._rooms[room_id].game.last_private_ids, {"p1", "p2", "p3"})
            self.assertEqual(set(self.server._rooms[room_id].players), {"p1", "p2"})
            self.query(host, guest, *other, observer)
        c.close()
        state = self.snapshot(d, 6, "Beta-p2-card")
        self.check_players(state, {"p1": False, "p2": False, "p3": True})
        departed = next(row for row in state["players"] if row["player_id"] == "p1")
        self.assertFalse(departed["connected"])
        self.query(a, b, d, observer)

    def test_invalid_bot_flags_or_extra_public_fields_drop_snapshot_and_hand(self):
        room_id, host, guest = self.pair("Alpha")
        game = self.server._rooms[room_id].game
        original = game.snapshot
        variants = ({"is_bot": 1}, {"is_bot": "false"}, {"is_bot": None},
                    {"is_bot": True, "hand": []}, {})
        for fields in variants:
            with self.subTest(fields=fields):
                def malformed(reply):
                    result = original(reply)
                    row = result["public_messages"][0]["payload"]["players"][0]
                    del row["is_bot"]
                    row.update(fields)
                    return result

                with patch.object(game, "snapshot", side_effect=malformed):
                    self.request(host, "ready", ready=True)
                    self.query(host, guest)
        self.request(host, "ready", ready=False)
        self.check_players(self.snapshot(host, 8), {"p1": False, "p2": False})
        self.snapshot(guest, 8)

    def test_last_human_leaving_reclaims_room_even_when_game_keeps_bot(self):
        room_id, host = self.create("Alpha")
        other_id, other = self.create("Beta")
        self.request(host, "add_bot")
        self.snapshot(host, 2)
        game = self.server._rooms[room_id].game
        self.leave(host)
        probe = self.client()
        self.assertEqual(self.request(probe, "join", "error", name="Probe", room_id=room_id)["code"],
                         "room_not_found")
        self.assertEqual(game.players, {"p2": "Bot-p2"})
        self.assertEqual(game.leaves, ["p1"])
        self.assertEqual(game.disconnects, [])
        self.assertEqual(self.server._rooms[other_id].game.version, 1)
        self.query(other)

    def test_shutdown_contacts_only_humans_in_rooms_with_bots(self):
        first, a = self.create("Alpha")
        second, b = self.create("Beta")
        cores = [self.server._rooms[code].game for code in (first, second)]
        for client in (a, b):
            self.request(client, "add_bot")
            self.snapshot(client, 2)
        self.server.close()
        for client, game in zip((a, b), cores):
            self.assertEqual(client.events.get(timeout=5)["kind"], "disconnected")
            self.assertEqual(game.disconnects, ["p1"])
        self.assertEqual(self.server._rooms, {})


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve-demo"]:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
        try:
            TCPServer(game_factory=BotDemoGame).serve_forever()
        except KeyboardInterrupt:
            pass
    else:
        unittest.main()

"""以真實 TCP 驗證房間隔離、離線處理與房號重用。"""

import logging
import sys
import unittest
from threading import Event
from unittest.mock import Mock, patch
from weakref import ref

from client.network import ClientNetwork
from common.protocol import GameResult, Message
from server.server import TCPServer
from tests.network_demo import DemoGame


class RoomLifecycleGame(DemoGame):
    """沿用展示核心，以房主暱稱區分測試手牌。"""

    def __init__(self):
        super().__init__()
        self.label = ""
        self.leaves = []
        self.disconnects = []

    def handle(self, player_id, request):
        if request["type"] == "join" and not self.players:
            self.label = request["payload"]["name"]
        if request["type"] == "leave":
            self.leaves.append(player_id)
        return super().handle(player_id, request)

    def snapshot(self, reply):
        result = super().snapshot(reply)
        for messages in result["private_messages"].values():
            for card in messages[0]["payload"]["cards"]:
                card["card_id"] = f"{self.label}-{card['card_id']}"
        return result

    def disconnect(self, player_id):
        self.disconnects.append(player_id)
        name = self.players.get(player_id)
        result = super().disconnect(player_id)
        if result is not None and self.phase == "PLAYER_TURN":
            # 測試核心模擬遊戲中離線淘汰，測試只驗證網路如何轉送這份結果。
            state = result["public_messages"][0]["payload"]
            state["players"].append({
                "player_id": player_id, "name": name, "is_host": False, "ready": False,
                "connected": False, "alive": False, "card_count": 0, "risk_stage": 0,
            })
        return result


class RoomLifecycleTests(unittest.TestCase):
    def start(self, factory=RoomLifecycleGame):
        self.server = TCPServer(port=0, game_factory=factory)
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
        self.assertEqual(result["player_id"], "p1")
        self.snapshot(client, 1)
        return result["room_id"], client

    def pair(self, label):
        room_id, host = self.create(label)
        guest = self.client()
        self.assertEqual(self.request(guest, "join", name=f"{label}Guest", room_id=room_id),
                         {"player_id": "p2", "room_id": room_id})
        self.assertEqual(self.snapshot(host, 2), self.snapshot(guest, 2))
        return room_id, host, guest

    def query(self, *clients):
        # 查詢回覆之前若收到非預期推送，message 會直接讓測試失敗。
        for client in clients:
            self.request(client, "rule_query", "rule_result", rule_id=None)

    def leave(self, client):
        self.request(client, "leave")
        self.assertEqual(client.events.get(timeout=5)["kind"], "disconnected")

    def test_matching_ids_and_versions_keep_state_hands_and_reveals_in_room(self):
        self.start()
        first_room, a, b = self.pair("Alpha")
        second_room, c, d = self.pair("Beta")
        observer = self.client()
        self.assertEqual((first_room, second_room), ("0000", "0001"))
        for label, host, guest in (("Alpha", a, b), ("Beta", c, d)):
            self.request(host, "start")
            state = self.snapshot(host, 3, f"{label}-p1-card")
            self.assertEqual(self.snapshot(guest, 3, f"{label}-p2-card"), state)
            self.assertEqual([row["name"] for row in state["players"]], [label, f"{label}Guest"])

        self.request(b, "challenge", round_id=1, turn_id=1)
        for client, player in ((a, "p1"), (b, "p2")):
            reveal = self.message(client, "reveal")
            self.assertEqual(reveal["state_version"], 4)
            self.assertEqual(reveal["cards"], [{"card_id": "revealed-card", "rank": "K"}])
            self.assertEqual(self.snapshot(client, 4, f"Alpha-{player}-card")["phase"], "GAME_OVER")
            result = self.message(client, "game_over")
            self.assertEqual((result["winner_id"], result["state_version"]), ("p2", 4))
        self.query(c, d, observer)

        self.request(d, "give_up", round_id=1, turn_id=1)
        state = self.snapshot(c, 4, "Beta-p1-card")
        self.assertEqual(self.snapshot(d, 4, "Beta-p2-card"), state)
        self.assertEqual(state["phase"], "PLAYER_TURN")
        self.query(a, b, observer)

    def test_host_leave_uses_core_result_without_duplicate_disconnect(self):
        self.start()
        first_room, a, b = self.pair("Alpha")
        second_room, c, d = self.pair("Beta")
        game = self.server._rooms[first_room].game
        self.leave(a)
        state = self.snapshot(b, 3)
        self.assertEqual([(row["player_id"], row["is_host"]) for row in state["players"]],
                         [("p2", True)])
        self.query(c, d, b)
        self.assertEqual(game.leaves, ["p1"])
        self.assertEqual(game.disconnects, [])
        self.assertEqual(self.server._rooms[second_room].game.version, 2)

    def test_unannounced_disconnect_sends_elimination_only_in_origin_room(self):
        self.start()
        first_room, a, b = self.pair("Alpha")
        second_room, c, d = self.pair("Beta")
        self.request(a, "start")
        self.snapshot(a, 3, "Alpha-p1-card")
        self.snapshot(b, 3, "Alpha-p2-card")

        a.close()
        state = self.snapshot(b, 4, "Alpha-p2-card")
        departed = next(row for row in state["players"] if row["player_id"] == "p1")
        self.assertEqual((departed["connected"], departed["alive"], departed["card_count"]),
                         (False, False, 0))
        self.query(b, c, d)
        self.assertEqual(self.server._rooms[first_room].game.disconnects, ["p1"])
        self.assertEqual(self.server._rooms[second_room].game.disconnects, [])

    def test_send_failure_preserves_current_version_then_updates_origin_room(self):
        self.start()
        first_room, a, b = self.pair("Alpha")
        second_room, c, d = self.pair("Beta")
        original_send = self.server._send

        def fail_first_room_host(client, frames):
            if client.room.room_id == first_room and client.player_id == "p1":
                return False
            return original_send(client, frames)

        with patch.object(self.server, "_send", side_effect=fail_first_room_host):
            self.request(b, "start")
            state = self.snapshot(b, 3, "Alpha-p2-card")
            self.assertEqual(len(state["players"]), 2)
            state = self.snapshot(b, 4, "Alpha-p2-card")
            self.assertFalse(next(row for row in state["players"] if row["player_id"] == "p1")["alive"])
            self.assertEqual(a.events.get(timeout=5)["kind"], "disconnected")
        self.query(c, d, b)
        self.assertEqual(self.server._rooms[first_room].game.disconnects, ["p1"])
        self.assertEqual(self.server._rooms[second_room].game.version, 2)

    def test_last_leave_releases_room_and_legacy_lobby_persists(self):
        self.start()
        room_id, first = self.create("Alpha")
        game_ref = ref(self.server._rooms[room_id].game)
        legacy = self.client()
        self.assertEqual(self.request(legacy, "join", name="舊版"), {"player_id": "p1"})
        self.snapshot(legacy, 1)

        self.leave(first)
        lookup = self.client()
        self.assertEqual(self.request(lookup, "join", "error", name="查詢", room_id=room_id)["code"],
                         "room_not_found")
        self.assertNotIn(room_id, self.server._rooms)
        self.assertIsNone(game_ref())
        self.query(legacy)

        self.leave(legacy)
        self.assertEqual(self.request(lookup, "join", name="新舊版玩家"), {"player_id": "p2"})
        self.snapshot(lookup, 3)

    def test_last_tcp_disconnect_reclaims_numbered_room(self):
        self.start()
        room_id, client = self.create("Alpha")
        game = self.server._rooms[room_id].game
        notified = Event()
        original_disconnect = game.disconnect

        def record_disconnect(player_id):
            result = original_disconnect(player_id)
            notified.set()
            return result

        with patch.object(game, "disconnect", side_effect=record_disconnect):
            client.close()
            self.assertTrue(notified.wait(5))
        probe = self.client()
        self.assertEqual(self.request(probe, "join", "error", name="查詢", room_id=room_id)["code"],
                         "room_not_found")
        self.assertEqual(game.disconnects, ["p1"])

    def test_exhaustion_does_not_call_factory_and_wrap_skips_active_code(self):
        factory = Mock(side_effect=RoomLifecycleGame)
        with patch("server.server._MAX_NUMBERED_ROOMS", 2):
            self.start(factory)
            first, a = self.create("Alpha")
            second, b = self.create("Beta")
            extra = self.client()
            self.assertEqual((first, second), ("0000", "0001"))
            self.assertEqual(self.request(extra, "join", "error", name="新房", room_id="")["code"],
                             "room_limit")
            self.assertEqual(factory.call_count, 3)  # 一個預設房、兩個編號房。

            self.leave(b)
            self.assertEqual(self.request(extra, "join", name="新房", room_id=""),
                             {"player_id": "p1", "room_id": second})
            self.snapshot(extra, 1)
            self.query(a)

    def test_reused_code_has_new_core_and_drops_delayed_old_room_events(self):
        with patch("server.server._MAX_NUMBERED_ROOMS", 1):
            self.start()
            with patch.object(self.server, "_publish", wraps=self.server._publish) as publish:
                room_id, old_client = self.create("Alpha")
                old_update = publish.call_args.args[0]
            old_room, _ = old_update
            old_connection = old_room.players["p1"]
            self.leave(old_client)

            original_publish = self.server._publish
            late_request = Message(type="ready", request_id=50, payload={"ready": True})

            def replay_on_new_join(*updates):
                if any(update is not None and update[0].room_id == room_id for update in updates):
                    original_publish(old_update)
                    self.server._events.put((old_connection, late_request))
                    self.server._events.put((old_connection, None))
                original_publish(*updates)

            with patch.object(self.server, "_publish", side_effect=replay_on_new_join):
                with patch.object(self.server, "_fan_out", wraps=self.server._fan_out) as fan_out:
                    new_id, new_client = self.create("Beta")
                    self.assertEqual(room_id, new_id)
                    self.query(new_client)
                    self.assertTrue(all(call.args[0] is not old_room for call in fan_out.call_args_list))
            new_room = self.server._rooms[room_id]
            self.assertIsNot(new_room, old_room)
            self.assertIsNot(new_room.game, old_room.game)
            self.assertEqual(new_room.game.players, {"p1": "Beta"})
            self.assertEqual(old_room.game.leaves, ["p1"])
            self.assertEqual(old_room.game.disconnects, [])

    def test_shutdown_notifies_each_room_core_once_and_clears_numbered_rooms(self):
        self.start()
        first_room, a, b = self.pair("Alpha")
        second_room, c, d = self.pair("Beta")
        first = self.server._rooms[first_room].game
        second = self.server._rooms[second_room].game
        observer = self.client()
        self.server.close()
        self.server.close()
        for client in (a, b, c, d, observer):
            self.assertEqual(client.events.get(timeout=5)["kind"], "disconnected")
        self.assertCountEqual(first.disconnects, ["p1", "p2"])
        self.assertCountEqual(second.disconnects, ["p1", "p2"])
        self.assertEqual(self.server._default_room.game.disconnects, [])
        self.assertEqual(self.server._rooms, {})


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve-demo"]:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
        try:
            TCPServer(game_factory=RoomLifecycleGame).serve_forever()
        except KeyboardInterrupt:
            pass
    else:
        unittest.main()
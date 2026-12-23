"""透過本機 TCP 驗證公開廣播、手牌隔離與推送順序。"""

import logging
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from client.network import ClientNetwork
from common.constants import DEFAULT_HOST
from common.protocol import GameResult, Message
from server.server import TCPServer


class ScriptedGame:
    """測試及手動展示用的固定情境，產生 v0.1 快照及每人的測試手牌。"""

    def __init__(self) -> None:
        self.players: dict[str, str] = {}
        self.version = 0
        self.next_player = 1
        self.phase = "LOBBY"

    def handle(self, player_id: str | None, request: Message) -> GameResult:
        kind = request["type"]
        number = request["request_id"]
        reply = Message(type="ack", request_id=number, payload={})
        if kind == "rule_query":
            reply = Message(type="rule_result", request_id=number, payload={"items": []})
            return GameResult(reply=reply, public_messages=[], private_messages={})
        if kind == "join":
            player_id = f"p{self.next_player}"
            self.next_player += 1
            self.players[player_id] = str(request["payload"]["name"])
            reply = Message(type="ack", request_id=number, payload={"player_id": player_id})
        elif kind == "leave":
            self.players.pop(player_id, None)
        elif kind == "start":
            self.phase = "PLAYER_TURN"
        elif kind == "challenge":
            self.phase = "GAME_OVER"
            result = self.snapshot(reply)
            # 刻意把 game_over 放在 state 前、reveal 放在最後，驗證送出順序。
            result["public_messages"].insert(0, Message(
                type="game_over", request_id=None,
                payload={"state_version": self.version, "winner_id": player_id, "rounds": 1, "players": []},
            ))
            result["public_messages"].append(Message(
                type="reveal", request_id=None,
                payload={
                    "state_version": self.version, "round_id": 1, "target_rank": "K",
                    "challenger_id": player_id, "played_by": "p1",
                    "cards": [{"card_id": "revealed-card", "rank": "K"}],
                    "challenge_succeeded": False, "penalty_player_id": player_id,
                    "risk_stage": 1, "eliminated": True,
                },
            ))
            return result
        return self.snapshot(reply)

    def disconnect(self, player_id: str) -> GameResult | None:
        if self.players.pop(player_id, None) is None:
            return None
        return self.snapshot(None)

    def snapshot(self, reply: Message | None) -> GameResult:
        self.version += 1
        host = next(iter(self.players), None)
        lobby = self.phase == "LOBBY"
        state = Message(type="state", request_id=None, payload={
            "state_version": self.version, "phase": self.phase,
            "round_id": None if lobby else 1, "turn_id": None if lobby else 1,
            "target_rank": None if lobby else "K",
            "active_player_id": host if self.phase == "PLAYER_TURN" else None,
            "last_play": None,
            "players": [
                {"player_id": pid, "name": name, "is_host": pid == host, "ready": False,
                 "connected": True, "alive": True, "card_count": int(not lobby), "risk_stage": 0}
                for pid, name in self.players.items()
            ],
        })
        hands = {
            pid: [Message(type="hand", request_id=None, payload={
                "state_version": self.version,
                "cards": [] if lobby else [{"card_id": f"{pid}-card", "rank": "Q"}],
            })]
            for pid in self.players
        }
        return GameResult(reply=reply, public_messages=[state], private_messages=hands)


class BroadcastTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = ScriptedGame()
        self.server = TCPServer(DEFAULT_HOST, 0, game=self.game)
        self.addCleanup(self.server.close)
        self.address = self.server.start()

    def client(self) -> ClientNetwork:
        client = ClientNetwork()
        self.addCleanup(client.close)
        client.connect(*self.address)
        self.assertEqual(client.events.get(timeout=5)["kind"], "connected")
        return client

    def message(self, client: ClientNetwork, kind: str, number: int | None = None) -> Message:
        event = client.events.get(timeout=5)
        self.assertEqual(event["kind"], "message", event)
        message = event["message"]
        self.assertEqual((message["type"], message["request_id"]), (kind, number))
        return message

    def snapshot(self, client: ClientNetwork, version: int, *card_ids: str) -> Message:
        state = self.message(client, "state")
        hand = self.message(client, "hand")
        self.assertEqual(state["payload"]["state_version"], version)
        self.assertEqual(hand["payload"]["state_version"], version)
        self.assertEqual([card["card_id"] for card in hand["payload"]["cards"]], list(card_ids))
        return state

    def two_players(self) -> tuple[ClientNetwork, ClientNetwork]:
        first, second = self.client(), self.client()
        self.message(first, "ack", first.send("join", {"name": "小青"}))
        self.snapshot(first, 1)
        self.message(second, "ack", second.send("join", {"name": "小林"}))
        self.snapshot(first, 2)
        self.snapshot(second, 2)
        return first, second

    def ping(self, client: ClientNetwork) -> None:
        # 同一連線的後續回覆也用來確認前面沒有多收到推送。
        self.message(client, "rule_result", client.send("rule_query", {"rule_id": None}))

    def test_public_state_and_separate_hands_only_reach_joined_players(self) -> None:
        observer = self.client()
        first, second = self.two_players()
        self.message(first, "ack", first.send("start", {}))
        self.assertEqual(self.snapshot(first, 3, "p1-card"), self.snapshot(second, 3, "p2-card"))
        for client in (first, second, observer):
            self.ping(client)

    def test_reveal_precedes_state_and_game_over_follows_hand(self) -> None:
        first, second = self.two_players()
        self.message(second, "ack", second.send("challenge", {"round_id": 1, "turn_id": 1}))
        for client, card_id in ((first, "p1-card"), (second, "p2-card")):
            reveal = self.message(client, "reveal")
            self.assertEqual(reveal["payload"]["cards"], [{"card_id": "revealed-card", "rank": "K"}])
            self.snapshot(client, 3, card_id)
            self.assertEqual(self.message(client, "game_over")["payload"]["state_version"], 3)

    def test_give_up_ack_precedes_matching_private_snapshots_without_reveal(self) -> None:
        first, second = self.two_players()
        self.message(first, "ack", first.send("start", {}))
        self.snapshot(first, 3, "p1-card")
        self.snapshot(second, 3, "p2-card")

        # 替身回傳一組固定公開快照與私人手牌，讓測試專注於 TCP 分派。
        number = second.send("give_up", {"round_id": 1, "turn_id": 4})
        self.message(second, "ack", number)
        first_state = self.snapshot(first, 4, "p1-card")
        second_state = self.snapshot(second, 4, "p2-card")
        self.assertEqual(first_state, second_state)
        # 確認兩條連線都沒多收到 ACK、翻牌或別人的手牌，且仍可收發。
        self.ping(first)
        self.ping(second)

    def test_misplaced_hand_and_hidden_fields_never_broadcast(self) -> None:
        first, second = self.two_players()
        original = self.game.handle

        def mistake(player_id, request):
            result = original(player_id, request)
            state = result["public_messages"][0]
            leaked_state = Message(type="state", request_id=None, payload={
                **state["payload"], "state_version": 4,
                "last_play": {"player_id": "p1", "card_count": 1, "cards": ["p1-secret"]},
            })
            result["public_messages"].extend((
                result["private_messages"]["p1"][0], leaked_state,
            ))
            result["private_messages"]["p1"] = [Message(
                type="hand", request_id=None,
                payload={"state_version": 4, "cards": [{"card_id": "p1-orphan", "rank": "K"}]},
            )]
            return result

        with patch.object(self.game, "handle", side_effect=mistake):
            self.message(first, "ack", first.send("start", {}))
            self.snapshot(second, 3, "p2-card")
        self.ping(first)
        self.ping(second)

    def test_abrupt_disconnect_updates_survivor_and_leave_excludes_sender(self) -> None:
        first, second = self.two_players()
        first.close()
        state = self.snapshot(second, 3)
        self.assertEqual([row["player_id"] for row in state["payload"]["players"]], ["p2"])
        third = self.client()
        self.message(third, "ack", third.send("join", {"name": "小白"}))
        self.snapshot(second, 4)
        self.snapshot(third, 4)
        self.message(third, "ack", third.send("leave", {}))
        self.assertEqual(third.events.get(timeout=5)["kind"], "disconnected")
        self.snapshot(second, 5)
        self.ping(second)

    def test_write_failure_delivers_current_version_before_disconnect_update(self) -> None:
        first, second = self.two_players()
        original = self.server._send

        def broken_write(client, frames):
            if client.player_id == "p1":
                return False
            return original(client, frames)

        with patch.object(self.server, "_send", side_effect=broken_write):
            self.message(second, "ack", second.send("start", {}))
            self.snapshot(second, 3, "p2-card")
            state = self.snapshot(second, 4, "p2-card")
        self.assertEqual([row["player_id"] for row in state["payload"]["players"]], ["p2"])
        self.assertEqual(first.events.get(timeout=5)["kind"], "disconnected")
        self.ping(second)

    def test_concurrent_requests_have_same_snapshot_order_for_both_clients(self) -> None:
        first, second = self.two_players()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(client.send, "ready", {"ready": True}) for client in (first, second)]
            self.assertEqual([future.result(timeout=5) for future in futures], [2, 2])
        for client in (first, second):
            events = [client.events.get(timeout=5) for _ in range(5)]
            messages = [event["message"] for event in events]
            self.assertEqual([msg["request_id"] for msg in messages if msg["type"] == "ack"], [2])
            self.assertEqual(
                [(msg["type"], msg["payload"]["state_version"]) for msg in messages if msg["type"] != "ack"],
                [("state", 3), ("hand", 3), ("state", 4), ("hand", 4)],
            )


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve-demo"]:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
        try:
            TCPServer(game=ScriptedGame()).serve_forever()
        except KeyboardInterrupt:
            pass
    else:
        unittest.main()
"""在回環 TCP 上驗收 A 的 Client／Server 與 B 的正式 Game。"""

import json
import unittest
from itertools import count
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from client.network import ClientNetwork
from common.protocol import Card, LastPlay, PrivateHand, PublicPlayer, PublicState
from server.game import Game
from server.server import TCPServer


class FormalGameTCPTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.stats_path = Path(temp.name) / "stats.json"
        seeds = count(20261223)

        def new_game():
            return Game(rng=Random(next(seeds)), stats_path=self.stats_path)

        server = TCPServer(host="127.0.0.1", port=0, game_factory=new_game)
        self.addCleanup(server.close)
        self.address = server.start()
        self.ids = {}
        self.states = {}

    def client(self):
        client = ClientNetwork()
        self.addCleanup(client.close)
        client.connect(*self.address)
        self.assertEqual(client.events.get(timeout=5)["kind"], "connected")
        return client

    def message(self, client, kind, number=None):
        event = client.events.get(timeout=5)
        self.assertEqual(event["kind"], "message", event)
        msg = event["message"]
        self.assertEqual((msg["type"], msg["request_id"]), (kind, number), msg)
        return msg["payload"]

    def request(self, client, kind, payload=None, reply="ack"):
        number = client.send(kind, {} if payload is None else payload)
        return self.message(client, reply, number)

    def reject(self, client, kind, code, payload=None):
        self.assertEqual(self.request(client, kind, payload, "error")["code"], code)

    def quiet(self, *clients):
        # 查詢回覆是同一 Socket 的順序界線，前面出現任何意外推送都會失敗。
        for client in clients:
            rules = self.request(client, "rule_query", {"rule_id": "duel"}, "rule_result")
            self.assertEqual([item["id"] for item in rules["items"]], ["duel"])

    def update(self, clients, *, reveal=False):
        public = hands = shown = final = None
        for client in clients:
            flipped = self.message(client, "reveal") if reveal else None
            state = self.message(client, "state")
            prior_phase = self.states.get(client, {}).get("phase")
            cards = self.read_hand(client, state)
            settlement = None
            if state["phase"] == "GAME_OVER" and prior_phase != "GAME_OVER":
                settlement = self.message(client, "game_over")
            if public is None:
                public, hands, shown, final = state, {}, flipped, settlement
            else:
                self.assertEqual((state, flipped, settlement), (public, shown, final))
            hands[self.ids[client]] = cards
            for result in (flipped, settlement):
                if result is not None:
                    self.assertEqual(result["state_version"], state["state_version"])
        ids = [card["card_id"] for cards in hands.values() for card in cards]
        self.assertEqual(len(ids), len(set(ids)))
        return public, hands, shown, final

    def read_hand(self, client, state):
        self.assertEqual(state.keys(), PublicState.__required_keys__)
        for player in state["players"]:
            self.assertEqual(player.keys(), PublicPlayer.__required_keys__)
        if state["last_play"] is not None:
            self.assertEqual(state["last_play"].keys(), LastPlay.__required_keys__)
        version = state["state_version"]
        previous = self.states.get(client)
        if previous is not None:
            self.assertEqual(version, previous["state_version"] + 1)
        self.states[client] = state
        hand = self.message(client, "hand")
        self.assertEqual(hand.keys(), PrivateHand.__required_keys__)
        self.assertEqual(hand["state_version"], version)
        cards = hand["cards"]
        for card in cards:
            self.assertEqual(card.keys(), Card.__required_keys__)
        seat = next(p for p in state["players"] if p["player_id"] == self.ids[client])
        self.assertEqual(len(cards), seat["card_count"])
        return cards

    def room(self, *names):
        clients = []
        room_id = ""
        for name in names:
            client = self.client()
            reply = self.request(client, "join", {"name": name, "room_id": room_id})
            self.assertRegex(reply["room_id"], r"^[0-9]{4}$")
            if room_id:
                self.assertEqual(reply["room_id"], room_id)
            room_id = reply["room_id"]
            self.ids[client] = reply["player_id"]
            clients.append(client)
            state, _, _, _ = self.update(clients)
            self.assertEqual([p["name"] for p in state["players"]], list(names[:len(clients)]))
        return room_id, clients

    def start_humans(self, clients):
        for client in clients[1:]:
            self.request(client, "ready", {"ready": True})
            self.update(clients)
        self.request(clients[0], "start")
        state, hands, _, _ = self.update(clients)
        self.assertEqual(state["phase"], "PLAYER_TURN")
        self.assertEqual([p["player_id"] for p in state["players"]], list(hands))
        self.assertEqual([len(cards) for cards in hands.values()], [5] * len(clients))
        return state, hands

    def actor(self, clients, state):
        return next(client for client in clients if self.ids[client] == state["active_player_id"])

    @staticmethod
    def turn(state):
        return {"round_id": state["round_id"], "turn_id": state["turn_id"]}

    def play(self, client, state, cards):
        self.request(client, "play", {**self.turn(state), "card_ids": [c["card_id"] for c in cards]})

    def stats(self, client):
        stats = self.request(client, "stats_query", reply="stats_result")
        self.assertEqual(stats.keys(), {"games_total", "rounds_total", "player"})
        self.assertEqual(stats["player"]["player_id"], self.ids[client])
        return stats

    def challenge_round(self, clients, state, hands, card):
        player = self.actor(clients, state)
        self.play(player, state, [card])
        next_state, after_play, _, _ = self.update(clients)
        pid = self.ids[player]
        self.assertEqual(next_state["last_play"], {"player_id": pid, "card_count": 1})
        self.assertEqual(next_state["round_id"], state["round_id"])
        self.assertGreater(next_state["turn_id"], state["turn_id"])
        for owner, cards in hands.items():
            self.assertEqual(after_play[owner], [c for c in cards if c != card])

        caller = self.actor(clients, next_state)
        success = card["rank"] not in (state["target_rank"], "JOKER")
        penalized = pid if success else self.ids[caller]
        self.request(caller, "challenge", self.turn(next_state))
        state_after, hands_after, flipped, final = self.update(clients, reveal=True)
        self.assertEqual(flipped["challenge_succeeded"], success)
        self.assertEqual(flipped["penalty_player_id"], penalized)
        self.assertEqual(flipped["played_by"], pid)
        self.assertEqual(flipped["challenger_id"], self.ids[caller])
        self.assertEqual(flipped["round_id"], state["round_id"])
        self.assertEqual(flipped["target_rank"], state["target_rank"])
        self.assertEqual(flipped["cards"], [card])
        self.assertEqual(flipped["eliminated"], final is not None)

        if final is not None:
            self.assertEqual(state_after["phase"], "GAME_OVER")
            self.assertIsNone(state_after["active_player_id"])
            self.assertEqual(final["winner_id"], next(p for p in hands_after if p != penalized))
            self.assertFalse(any(hands_after.values()))
        else:
            self.assertEqual(state_after["phase"], "PLAYER_TURN")
            self.assertEqual(state_after["active_player_id"], penalized)
            self.assertEqual(state_after["round_id"], state["round_id"] + 1)
            self.assertEqual([len(cards) for cards in hands_after.values()], [5, 5])
        return state_after, hands_after, final

    def finish_humans(self, clients, state, hands):
        # 兩人局每輪有一人受罰，任一人的門檻至多六次。
        for _ in range(11):
            card = hands[state["active_player_id"]][0]
            state, hands, final = self.challenge_round(clients, state, hands, card)
            if final is not None:
                return state, final
        self.fail("兩人局沒有在淘汰規則的輪數上限內結算")

    def test_two_humans_complete_match_and_restart(self):
        _, clients = self.room("甲", "乙")
        host, guest = clients
        self.reject(host, "start", "not_ready")
        self.reject(guest, "start", "not_host")
        self.quiet(*clients)
        state, hands = self.start_humans(clients)
        self.assertFalse(state["players"][0]["ready"])
        self.assertFalse(self.stats_path.exists())
        for client in clients:
            self.assertEqual(self.stats(client)["games_total"], 0)
        state, final = self.finish_humans(clients, state, hands)
        self.assertEqual(sum(p["wins"] for p in final["players"]), 1)
        self.assertEqual(sum(p["plays"] for p in final["players"]), final["rounds"])
        self.assertEqual(sum(p["challenges"] for p in final["players"]), final["rounds"])
        correct = sum(p["challenges_won"] for p in final["players"])
        self.assertLess(0, correct)
        self.assertLess(correct, final["rounds"])
        rows = {p["player_id"]: p for p in final["players"]}
        for client in clients:
            self.assertEqual(self.stats(client), {
                "games_total": 1, "rounds_total": final["rounds"],
                "player": rows[self.ids[client]],
            })
        self.reject(guest, "return_lobby", "not_host")
        self.request(host, "return_lobby")
        lobby, empty, _, _ = self.update(clients)
        self.assertEqual(lobby["phase"], "LOBBY")
        self.assertTrue(all(not p["ready"] for p in lobby["players"]))
        self.assertFalse(any(empty.values()))
        self.reject(host, "start", "not_ready")
        again, _ = self.start_humans(clients)
        self.assertGreater(again["round_id"], state["round_id"])
        self.assertGreater(again["turn_id"], state["turn_id"])
        self.assertEqual(self.stats(host)["games_total"], 1)

    def test_three_humans_prepare_and_sync(self):
        _, clients = self.room("甲", "乙", "丙")
        state, hands = self.start_humans(clients)
        self.assertFalse(any(p["is_bot"] for p in state["players"]))
        self.assertEqual(len({c["card_id"] for cards in hands.values() for c in cards}), 15)

    def test_four_humans_fill_room_and_sync(self):
        room, clients = self.room("甲", "乙", "丙", "丁")
        self.reject(clients[0], "add_bot", "room_full")
        extra = self.client()
        self.reject(extra, "join", "room_full", {"name": "戊", "room_id": room})
        state, hands = self.start_humans(clients)
        self.assertEqual(len({c["card_id"] for cards in hands.values() for c in cards}), 20)
        self.reject(extra, "join", "wrong_phase", {"name": "戊", "room_id": room})
        self.quiet(extra)
        self.assertIn(state["active_player_id"], hands)

    def test_invalid_moves_and_give_up_do_not_reveal_cards(self):
        _, clients = self.room("甲", "乙")
        state, hands = self.start_humans(clients)
        actor = self.actor(clients, state)
        other = next(c for c in clients if c is not actor)
        own = hands[self.ids[actor]]
        foreign = hands[self.ids[other]][0]["card_id"]
        turn = self.turn(state)
        self.reject(actor, "challenge", "no_last_play", turn)
        self.reject(other, "play", "not_your_turn", {**turn, "card_ids": [foreign]})
        for ids in ([], [foreign], [own[0]["card_id"]] * 2, [c["card_id"] for c in own[:4]]):
            self.reject(actor, "play", "invalid_cards", {**turn, "card_ids": ids})
        self.quiet(*clients)
        self.play(actor, state, own[:3])
        state, hands, _, _ = self.update(clients)
        self.assertEqual(hands[self.ids[actor]], own[3:])
        self.reject(other, "give_up", "wrong_phase", self.turn(state))
        self.reject(actor, "play", "stale_turn", {**turn, "card_ids": [own[3]["card_id"]]})
        self.play(other, state, hands[self.ids[other]][:1])
        state, hands, _, _ = self.update(clients)
        self.play(actor, state, hands[self.ids[actor]])
        state, hands, _, _ = self.update(clients)
        self.assertEqual(hands[self.ids[actor]], [])
        self.assertEqual(state["active_player_id"], self.ids[other])
        self.assertEqual(state["last_play"], {"player_id": self.ids[actor], "card_count": 2})
        self.reject(other, "play", "wrong_phase", {
            **self.turn(state), "card_ids": [hands[self.ids[other]][0]["card_id"]],
        })
        self.request(other, "give_up", self.turn(state))
        new_state, new_hands, _, final = self.update(clients)
        self.assertEqual(new_state["phase"], "GAME_OVER")
        self.assertEqual(new_state["round_id"], state["round_id"])
        self.assertEqual(final["winner_id"], self.ids[actor])
        self.assertFalse(any(new_hands.values()))
        self.assertEqual(self.stats(other)["player"]["challenges"], 0)
        self.quiet(*clients)

    def bot_updates(self, client):
        # Bot 的整批事件由原請求觸發。用規則查詢界定整批結尾並檢查事件順序。
        number = client.send("rule_query", {"rule_id": "duel"})
        updates = []
        while True:
            event = client.events.get(timeout=5)
            self.assertEqual(event["kind"], "message", event)
            msg = event["message"]
            if msg["request_id"] == number:
                self.assertEqual(msg["type"], "rule_result", msg)
                return updates
            self.assertIsNone(msg["request_id"])
            flipped = None
            if msg["type"] == "reveal":
                flipped = msg["payload"]
                state = self.message(client, "state")
                self.assertEqual(flipped["state_version"], state["state_version"])
            else:
                self.assertEqual(msg["type"], "state", msg)
                state = msg["payload"]
            cards = self.read_hand(client, state)
            final = None
            if state["phase"] == "GAME_OVER":
                final = self.message(client, "game_over")
                self.assertEqual(final["state_version"], state["state_version"])
            updates.append((state, cards, final))

    def test_bots_auto_play_full_match_with_versioned_private_hand(self):
        room, (human,) = self.room("真人")
        self.reject(human, "start", "not_enough_players")
        self.reject(human, "remove_bot", "no_bot")
        self.request(human, "add_bot")
        self.update([human])
        self.request(human, "remove_bot")
        self.update([human])
        for _ in range(2):
            self.request(human, "add_bot")
            state, _, _, _ = self.update([human])
        bots = {p["player_id"] for p in state["players"] if p["is_bot"] and p["ready"]}
        self.assertEqual(len(bots), 2)
        self.assertFalse(state["players"][0]["ready"])
        self.request(human, "start")
        saw_bot_turn = False
        for _ in range(100):
            batch = self.bot_updates(human)
            self.assertTrue(batch)
            saw_bot_turn |= len(batch) > 1
            for snapshot, _, _ in batch[:-1]:
                self.assertIn(snapshot["active_player_id"], bots)
            state, cards, final = batch[-1]
            if final is not None:
                break
            self.assertEqual(state["active_player_id"], self.ids[human])
            if state["last_play"] is not None:
                self.request(human, "challenge", self.turn(state))
            else:
                self.play(human, state, cards[:1])
        else:
            self.fail("固定亂數的人機對局沒有結算")
        self.assertTrue(saw_bot_turn)
        self.assertEqual({p["player_id"] for p in final["players"]}, bots | {self.ids[human]})
        self.assertIn(final["winner_id"], {p["player_id"] for p in final["players"]})
        self.assertTrue(any(p["plays"] or p["challenges"] for p in final["players"]
                            if p["player_id"] in bots))
        self.assertFalse(cards)
        self.assertEqual(self.stats(human)["games_total"], 1)
        self.request(human, "return_lobby")
        lobby, _, _, _ = self.update([human])
        self.assertEqual({p["player_id"] for p in lobby["players"] if p["ready"]}, bots)
        self.leave(human)
        self.reject(self.client(), "join", "room_not_found", {"name": "查房", "room_id": room})

    def leave(self, client):
        self.request(client, "leave")
        self.assertEqual(client.events.get(timeout=5)["kind"], "disconnected")

    def test_two_live_rooms_isolate_events_and_share_persisted_totals(self):
        first, clients = self.room("一甲", "一乙")
        second, neighbors = self.room("二甲", "二乙")
        self.assertNotEqual(first, second)
        self.assertEqual(len(set(self.ids.values())), 4)
        state_a, hands_a = self.start_humans(clients)
        state_b, hands_b = self.start_humans(neighbors)
        self.assertEqual(state_a["state_version"], state_b["state_version"])
        self.assertEqual({p["player_id"] for p in state_a["players"]}, set(hands_a))
        self.assertEqual({p["player_id"] for p in state_b["players"]}, set(hands_b))
        self.assertNotEqual(list(hands_a.values()), list(hands_b.values()))
        _, end_a = self.finish_humans(clients, state_a, hands_a)
        self.quiet(*neighbors)
        self.assertEqual(self.stats(neighbors[0]), {
            "games_total": 1, "rounds_total": end_a["rounds"],
            "player": {"player_id": self.ids[neighbors[0]], "games_played": 0,
                       "wins": 0, "plays": 0, "challenges": 0, "challenges_won": 0},
        })
        _, end_b = self.finish_humans(neighbors, state_b, hands_b)
        self.quiet(*clients)
        rounds = end_a["rounds"] + end_b["rounds"]
        players = end_a["players"] + end_b["players"]
        self.assertEqual(json.loads(self.stats_path.read_text(encoding="utf-8")), {
            "games_total": 2, "rounds_total": rounds,
            "players": {p["player_id"]: {k: v for k, v in p.items() if k != "player_id"}
                        for p in players},
        })
        for client, row in zip(clients + neighbors, players):
            self.assertEqual(self.stats(client), {
                "games_total": 2, "rounds_total": rounds, "player": row,
            })
        probe = self.client()
        for room, group in ((first, clients), (second, neighbors)):
            host, guest = group
            self.leave(host)
            self.update([guest])
            self.leave(guest)
            self.reject(probe, "join", "room_not_found", {"name": "查房", "room_id": room})
        new_room, [new_host] = self.room("新房")
        self.assertNotIn(new_room, (first, second))
        self.assertEqual(self.states[new_host]["state_version"], 1)
        self.assertEqual(self.stats(new_host)["games_total"], 2)
        self.assertEqual(self.stats(new_host)["player"]["games_played"], 0)

    def test_host_transfer_disconnect_redeal_and_finish(self):
        room, clients = self.room("原房主", "接任", "丙", "丁")
        previous_host, *remaining = clients
        self.leave(previous_host)
        state, _, _, _ = self.update(remaining)
        self.assertEqual([p["player_id"] for p in state["players"] if p["is_host"]],
                         [self.ids[remaining[0]]])
        state, hands = self.start_humans(remaining)
        actor = self.actor(remaining, state)
        others = [c for c in remaining if c is not actor]
        self.play(actor, state, hands[self.ids[actor]][:1])
        self.update(remaining)
        actor.close()  # 遊戲中直接關 Socket，經 Server 的 EOF 清理路徑處理。
        after, hands, _, _ = self.update(others)
        self.assertEqual(after["round_id"], state["round_id"] + 1)
        self.assertIsNone(after["last_play"])
        self.assertEqual([len(cards) for cards in hands.values()], [5, 5])
        lost = next(p for p in after["players"] if p["player_id"] == self.ids[actor])
        self.assertFalse(lost["connected"])
        self.assertFalse(lost["alive"])
        self.assertTrue(all(p["risk_stage"] == 0 for p in after["players"]))
        drop, survivor = others
        drop.close()
        end, hands, _, final = self.update([survivor])
        self.assertEqual(end["phase"], "GAME_OVER")
        self.assertEqual(hands, {self.ids[survivor]: []})
        self.assertEqual(final["winner_id"], self.ids[survivor])
        self.assertEqual({p["player_id"] for p in final["players"]}, {self.ids[c] for c in remaining})
        self.assertEqual(self.stats(survivor)["games_total"], 1)
        self.leave(survivor)
        self.reject(self.client(), "join", "room_not_found", {"name": "查房", "room_id": room})


if __name__ == "__main__":
    unittest.main()

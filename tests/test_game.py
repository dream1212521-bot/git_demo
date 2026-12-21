"""B 的純核心驗收。用 Game.handle 模擬 A 交給核心的請求，不載入 TCP 或 GUI。"""

# 執行方式：在專案根目錄輸入 python -m unittest -v tests.test_game。
# 下方測試以玩家的請求推進對局，檢查回覆、公開狀態與私人手牌。
import copy
import json
import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from common.constants import MAX_FRAME_BYTES, RISK_STAGES, TARGET_RANKS
from common.protocol import GameResult, Message, PublicPlayer, PublicState
from server.deck import ordered_deck
from server.game import Game
from server.player import Player
from server.statistics import Statistics, rates


class Fixed(random.Random):
    """讓第 1 人先出，指定 A，並控制每位玩家第幾次受罰會淘汰。"""

    def __init__(self, limit=6):
        super().__init__(0)
        self.limit = limit

    def choice(self, seq):
        # 在測試中永遠選第一個選項，因此起始座位與目標牌型可以事先預測。
        return seq[0]

    def randint(self, a, b):
        # 把 limit 設成 1 可立刻測到淘汰，設成 6 則可驗證多輪風險累積。
        return self.limit


def fixed_deck(_rng):
    # 固定順序為 A、K、Q、Joker。前五張都是 A，第二位拿到 A-6 和 K-1 至 K-4。
    return ordered_deck()


def event(result, kind):
    # 一次操作可能同時產生翻牌、狀態和結算。依名稱查找，方便單獨核對某一種事件。
    return next(m["payload"] for m in result["public_messages"] if m["type"] == kind)


class CoreTests(unittest.TestCase):
    def setUp(self):
        # unittest 在每項測試開始前呼叫 setUp。關閉戰績存檔，避免不同測試互相影響。
        self.game = Game(rng=Fixed(), deck_factory=fixed_deck, stats_path=None)
        self.number = 0

    def send(self, who, kind, **fields):
        # 模擬 A 分派請求。每次使用新編號，讓測試可以核對伺服器回覆的是哪次操作。
        self.number += 1
        request = Message(type=kind, request_id=self.number, payload=fields)
        result = self.game.handle(who, request)
        self.assertEqual(set(result), GameResult.__required_keys__)
        self.assertEqual(result["reply"]["request_id"], self.number)
        self.assertTrue(all(m["request_id"] is None for m in result["public_messages"]))
        return result

    def ok(self, who, kind, **fields):
        # 適用於預期收到 ack 的一般操作。規則與戰績查詢會回傳不同類型的訊息。
        result = self.send(who, kind, **fields)
        self.assertEqual(result["reply"]["type"], "ack", result["reply"])
        return result

    def reject(self, expected, who, kind, **fields):
        # 錯誤操作連隱藏狀態及手牌也不能改動。
        g = self.game
        # 用深層複製保存操作前的內容，否則原本的手牌被改動時，比較用的資料也可能跟著變動。
        before = copy.deepcopy((g.public_state(), g.players, g._last, g._remaining))
        result = self.send(who, kind, **fields)
        self.assertEqual(result["reply"]["type"], "error")
        self.assertEqual(result["reply"]["payload"]["code"], expected)
        self.assertEqual(result["public_messages"], [])
        self.assertEqual(result["private_messages"], {})
        self.assertEqual(before, (g.public_state(), g.players, g._last, g._remaining))

    def join(self, name):
        # 沿用伺服器在加入成功時回傳的 ID，模擬實際連線的身分綁定。
        return self.ok(None, "join", name=name)["reply"]["payload"]["player_id"]

    def start(self, n=2, limit=6):
        # 建立乾淨牌桌，讓指定人數依序加入並準備。房主最後呼叫 start。
        self.game = Game(rng=Fixed(limit), deck_factory=fixed_deck, stats_path=None)
        for name in "甲乙丙丁"[:n]:
            self.ok(self.join(name), "ready", ready=True)
        return self.ok("p1", "start")

    def ids(self):
        # 每次請求預設帶上最新編號。測試過期操作時則刻意重用之前存下來的值。
        return {"round_id": self.game.round_id, "turn_id": self.game.turn_id}

    def play(self, count=1):
        # 從當前玩家的手牌挑出指定張數，只送卡牌 ID，讓伺服器自己查出真實牌面。
        pid = self.game.active_player_id
        ids = [c["card_id"] for c in self.game.players[pid].hand[:count]]
        self.assertEqual(len(ids), count)
        return self.ok(pid, "play", card_ids=ids, **self.ids())

    def duel(self, limit=6):
        # 重現最後兩人的牌局。p1 先出三張、p2 出一張、p1 再出兩張。
        self.start(limit=limit)
        self.play(3)
        self.play()
        self.play(2)  # p1 剛出完，p2 只有質疑或放棄兩種選擇。

    # 大廳、身分與開局
    def test_join_and_full_lobby(self):
        # 滿四人後拒絕第五人。房主離開會讓出座位，但舊 ID 不能配給新加入者。
        self.reject("not_joined", None, "ready", ready=True)
        self.reject("invalid_message", None, "join", name=" ")
        self.reject("invalid_message", None, "join", name="名" * 21)
        one = self.join(" 甲 ")
        self.assertEqual(self.game.players[one].name, "甲")
        self.reject("already_joined", one, "join", name="分身")
        for name in "乙丙丁":
            self.join(name)
        self.reject("room_full", None, "join", name="戊")
        self.ok(one, "leave")
        self.assertTrue(self.game.players["p2"].is_host)
        self.assertEqual(self.join("戊"), "p5")

    def test_only_host_and_everyone_ready(self):
        # 依序測試人數不足、非房主、房主未準備、取消準備，以及開局後的操作限制。
        a = self.join("A")
        self.reject("not_enough_players", a, "start")
        b = self.join("B")
        self.reject("not_host", b, "start")
        self.ok(b, "ready", ready=True)
        self.reject("not_ready", a, "start")
        self.ok(a, "ready", ready=True)
        self.ok(b, "ready", ready=False)
        self.reject("not_ready", a, "start")
        self.ok(b, "ready", ready=True)
        self.ok(a, "start")
        self.reject("wrong_phase", a, "start")
        self.reject("wrong_phase", None, "join", name="C")
        self.reject("wrong_phase", a, "ready", ready=False)
        self.reject("wrong_phase", a, "return_lobby")

    def test_initial_snapshot_and_idempotent_ready(self):
        # 同一個準備狀態重送時，只需回覆成功，不應多產生一版狀態。
        result = self.ok(None, "join", name="甲")
        state = event(result, "state")
        for key in ("target_rank", "last_play", "active_player_id", "round_id", "turn_id"):
            self.assertIsNone(state[key])
        self.assertEqual(result["private_messages"]["p1"][0]["payload"]["cards"], [])
        self.assertFalse(self.ok("p1", "ready", ready=False)["public_messages"])
        self.assertEqual(state, self.game.public_state())

    def test_same_name_different_id_and_no_impersonation(self):
        # 同名玩家仍有不同身分。沒有加入的 ID 不能要求開始或讀取個人戰績。
        self.assertNotEqual(self.join("同名"), self.join("同名"))
        self.reject("not_joined", "p99", "start")
        self.reject("not_joined", None, "stats_query")

    # 發牌、私人資料與輪次編號
    def test_deal_for_all_sizes_and_privacy(self):
        # 逐一比對每人收到的牌與公開張數，並確認沒有人能從公開狀態取得牌面或隱藏門檻。
        for n in (2, 3, 4):
            result = self.start(n)
            state = event(result, "state")
            self.assertEqual(set(state), PublicState.__required_keys__)
            self.assertEqual(len(self.game._remaining), 20 - n * 5)
            self.assertEqual(len(result["private_messages"]), n)
            all_ids = set()
            for row in state["players"]:
                self.assertEqual(set(row), PublicPlayer.__required_keys__)
                self.assertEqual(row["card_count"], 5)
                self.assertEqual(row["risk_stage"], 0)
                hand, = result["private_messages"][row["player_id"]]
                self.assertIsNone(hand["request_id"])
                self.assertEqual(hand["payload"]["state_version"], state["state_version"])
                self.assertEqual(len(hand["payload"]["cards"]), 5)
                for c in hand["payload"]["cards"]:
                    self.assertNotIn(c["card_id"], all_ids)
                    all_ids.add(c["card_id"])
            self.assertNotIn("card_id", json.dumps(state))
            self.assertNotIn("threshold", json.dumps(result))

    def test_seed_controls_first_player_and_target(self):
        # 用一批固定種子測試正式的隨機選擇，確認各座位和三種目標牌都能出現。
        outcomes = set()
        for seed in range(20):
            self.game = Game(rng=random.Random(seed), stats_path=None)
            for name in "甲乙丙丁":
                self.ok(self.join(name), "ready", ready=True)
            result = self.ok("p1", "start")
            state = event(result, "state")
            outcomes.add((state["active_player_id"], state["target_rank"]))
        self.assertEqual({pid for pid, rank in outcomes}, {"p1", "p2", "p3", "p4"})
        self.assertEqual({rank for pid, rank in outcomes}, set(TARGET_RANKS))

    def test_turn_and_first_play_guards(self):
        # 首位玩家沒有上一手能質疑，其他玩家也不能提前行動。
        self.start()
        self.reject("no_last_play", "p1", "challenge", **self.ids())
        self.reject("not_your_turn", "p2", "play", card_ids=["K-1"], **self.ids())
        self.play()
        self.reject("not_your_turn", "p1", "challenge", **self.ids())
        self.reject("wrong_phase", "p2", "give_up", **self.ids())

    def test_invalid_cards_are_atomic(self):
        # 只要混入一張不合法的牌就整手退回，包括別人的牌、重複 ID 和錯誤的資料型別。
        self.start()
        for cards in ([], ["A-1"] * 2, ["A-1", "A-2", "A-3", "A-4"],
                      ["A-6"], ["missing"], ["A-1", "K-1"], "A-2", [{}], [True], None):
            self.reject("invalid_cards", "p1", "play", card_ids=cards, **self.ids())

    def test_expired_and_duplicate_actions(self):
        # 驗證過去的輪次編號、重複操作、布林值和浮點數都無法通過編號檢查。
        self.start()
        old = self.ids()
        for rid, tid in ((0, 1), (1, 0), (True, 1), (1, True), (1.0, 1)):
            self.reject("stale_turn", "p1", "play", card_ids=["A-1"], round_id=rid, turn_id=tid)
        self.play(2)
        self.reject("stale_turn", "p1", "play", card_ids=["A-1", "A-2"], **old)
        old = self.ids()
        self.ok("p2", "challenge", **old)
        self.reject("stale_turn", "p2", "challenge", **old)

    def test_snapshot_is_a_copy(self):
        # 修改接收到的手牌不能改到伺服器的牌。伺服器出牌也不該改動舊快照。
        result = self.start()
        hand = result["private_messages"]["p1"][0]["payload"]["cards"]
        hand[0]["rank"] = "Q"
        self.assertEqual(self.game.players["p1"].hand[0]["rank"], "A")
        newer = self.play(3)
        self.assertEqual(len(hand), 5)
        self.assertEqual(event(newer, "state")["last_play"], {"player_id": "p1", "card_count": 3})
        self.assertEqual(self.game.players["p1"].plays, 1)
        self.assertEqual(len(self.game.players["p1"].hand), 2)
        self.assertNotIn("A-1", json.dumps(newer["public_messages"]))

    # 真假判定、下莊與最終對決
    def test_only_last_play_revealed_and_liar_starts_next(self):
        # 指定 A 時，第二位玩家混入一張 K。只能翻第二位的牌，並由他受罰及開始下一輪。
        self.start()
        self.play(2)
        self.ok("p2", "play", card_ids=["A-6", "K-1"], **self.ids())
        previous = self.ids()
        result = self.ok("p1", "challenge", **previous)
        reveal = event(result, "reveal")
        self.assertTrue(reveal["challenge_succeeded"])
        self.assertEqual([c["card_id"] for c in reveal["cards"]], ["A-6", "K-1"])
        self.assertEqual(reveal["penalty_player_id"], "p2")
        self.assertEqual(reveal["round_id"], previous["round_id"])
        state = event(result, "state")
        self.assertEqual(state["active_player_id"], "p2")
        self.assertEqual(state["state_version"], reveal["state_version"])
        self.assertEqual(state["round_id"], previous["round_id"] + 1)
        self.assertIsNone(state["last_play"])
        self.assertEqual(self.game.players["p1"].challenges_won, 1)
        self.assertEqual(self.game.players["p2"].risk_stage, 1)
        self.assertTrue(all(len(p.hand) == 5 for p in self.game.players.values()))

    def test_all_jokers_truthful_in_real_game(self):
        # 四人固定牌組中，兩張 Joker 都在第四位。此時質疑失敗，由第一位受罰。
        self.start(4)
        for _ in range(3):
            self.play()
        self.ok("p4", "play", card_ids=["JOKER-1", "JOKER-2"], **self.ids())
        reveal = event(self.ok("p1", "challenge", **self.ids()), "reveal")
        self.assertFalse(reveal["challenge_succeeded"])
        self.assertEqual(reveal["penalty_player_id"], "p1")

    def test_skip_safe_player_until_new_round(self):
        # 第一位玩家出完後，另外兩位繼續行動。第一位必須等重新發牌才能回到輪轉。
        self.start(3)
        for count in (3, 1, 1, 2, 1, 1):
            self.play(count)
        self.assertFalse(self.game.players["p1"].hand)
        self.assertEqual(self.game.active_player_id, "p2")
        self.reject("not_your_turn", "p1", "challenge", **self.ids())
        self.ok("p2", "challenge", **self.ids())
        self.assertEqual(self.game.players["p1"].risk_stage, 0)
        self.assertEqual(len(self.game.players["p1"].hand), 5)

    def test_duel_truthful_no_more_play(self):
        # 最終對決不能再跟牌。若上一手都符合目標牌型，質疑者受罰。
        self.duel()
        self.reject("wrong_phase", "p2", "play", card_ids=["K-1"], **self.ids())
        reveal = event(self.ok("p2", "challenge", **self.ids()), "reveal")
        self.assertEqual(reveal["penalty_player_id"], "p2")
        self.assertEqual(self.game.active_player_id, "p2")

    def test_duel_liar_penalized_even_with_empty_hand(self):
        # 第二位玩家最後打出不符的牌，即使手上已經沒牌，仍須為最後一手受罰。
        self.start()
        for count in (1, 3, 1, 2):
            self.play(count)
        reveal = event(self.ok("p1", "challenge", **self.ids()), "reveal")
        self.assertTrue(reveal["challenge_succeeded"])
        self.assertEqual(reveal["penalty_player_id"], "p2")

    def test_duel_give_up_is_private_and_not_a_challenge(self):
        # 放棄時不揭露上一手，也不增加質疑次數。只更新風險進度並進入下一輪。
        self.duel()
        result = self.ok("p2", "give_up", **self.ids())
        self.assertEqual([m["type"] for m in result["public_messages"]], ["state"])
        self.assertEqual(self.game.players["p2"].risk_stage, 1)
        self.assertEqual(self.game.players["p2"].challenges, 0)
        self.assertEqual(self.game.active_player_id, "p2")

    # 淘汰、觀戰與勝負
    def test_sixth_risk_always_eliminates_and_no_new_deal(self):
        # 讓同一位玩家連續受罰，檢查重新發牌沒有把風險歸零，第六次後不能多發一輪。
        self.start()
        for stage in range(1, 7):
            if stage == 1:
                self.play()
                caller = "p2"
            else:
                self.ok("p2", "play", card_ids=["K-1"], **self.ids())
                caller = "p1"
            result = self.ok(caller, "challenge", **self.ids())
            reveal = event(result, "reveal")
            self.assertEqual(reveal["risk_stage"], stage)
            self.assertEqual(reveal["eliminated"], stage == 6)
        self.assertEqual(event(result, "game_over")["winner_id"], "p1")
        self.assertEqual(event(result, "game_over")["rounds"], 6)
        self.assertEqual(self.game.rounds, 6)
        self.assertEqual(self.game.phase, "GAME_OVER")
        self.assertIsNone(self.game.active_player_id)

    def test_all_six_hidden_thresholds(self):
        # 直接逐一測試六種門檻，避免靠抽樣猜測哪一次應該淘汰。
        for threshold in range(1, RISK_STAGES + 1):
            p = Player("p", "甲")
            p.reset(threshold)
            self.assertEqual([p.apply_risk() for _ in range(threshold)],
                             [False] * (threshold - 1) + [True])
            self.assertFalse(p.alive)

    def test_eliminated_player_spectates_and_next_seat_starts(self):
        # 第二位淘汰後收到空手牌，第三位先出。輪轉時跳過旁觀者。
        self.start(3, limit=1)
        self.play()
        result = self.ok("p2", "challenge", **self.ids())
        self.assertTrue(event(result, "reveal")["eliminated"])
        self.assertEqual(self.game.active_player_id, "p3")
        self.assertEqual(result["private_messages"]["p2"][0]["payload"]["cards"], [])
        self.reject("not_your_turn", "p2", "play", card_ids=["A-1"], **self.ids())
        self.reject("not_your_turn", "p2", "challenge", **self.ids())
        self.play()
        self.assertEqual(self.game.active_player_id, "p1")

    def test_final_result_order_and_one_winner(self):
        # 核對事件順序與唯一勝者。勝者在結算後離線不能更改戰績。
        self.start(limit=1)
        self.play()
        result = self.ok("p2", "challenge", **self.ids())
        self.assertEqual([m["type"] for m in result["public_messages"]],
                         ["reveal", "state", "game_over"])
        final = event(result, "game_over")
        self.assertEqual(sum(row["wins"] for row in final["players"]), 1)
        self.assertEqual(final["winner_id"], "p1")
        self.reject("wrong_phase", "p1", "play", card_ids=["A-1"], **self.ids())
        self.assertIsNone(self.game.disconnect("missing"))
        self.game.disconnect("p1")
        self.assertEqual(self.game.phase, "GAME_OVER")
        self.assertEqual(self.game._stats.games_total, 1)
        self.ok("p2", "return_lobby")

    def test_give_up_can_end_game_without_reveal(self):
        # 若放棄質疑恰好觸發淘汰，應直接公布勝者，且不翻出最後一手。
        self.duel(limit=1)
        result = self.ok("p2", "give_up", **self.ids())
        self.assertEqual(event(result, "game_over")["winner_id"], "p1")
        self.assertNotIn("reveal", [m["type"] for m in result["public_messages"]])

    # 突然斷線、主動離開與再開局
    def test_disconnect_keeps_seat_and_moves_host_until_settlement(self):
        # 比較突然斷線和主動離開。兩位離開者都會列入這一場的結算，只有主動離開有回覆。
        self.start(3)
        result = self.game.disconnect("p1")
        self.assertIsNone(result["reply"])
        self.assertNotIn("p1", result["private_messages"])
        self.assertEqual(self.game.active_player_id, "p2")
        self.assertTrue(self.game.players["p2"].is_host)
        self.assertFalse(self.game.players["p1"].connected)
        self.assertFalse(self.game.players["p1"].alive)
        self.assertFalse(self.game.players["p1"].hand)
        self.assertIsNone(self.game.disconnect("p1"))
        self.reject("not_joined", "p1", "challenge", **self.ids())
        final = self.ok("p3", "leave")
        self.assertNotIn("p3", final["private_messages"])
        self.assertEqual(event(final, "game_over")["winner_id"], "p2")
        self.assertEqual(len(event(final, "game_over")["players"]), 3)
        self.assertEqual(list(self.game.players), ["p2"])
        self.assertIsNone(self.game.disconnect("p3"))
        self.assertEqual(self.game._stats.games_total, 1)

    def test_previous_player_disconnect_starts_clean_round(self):
        # 上一手出牌者已離線，剩下的人無法再對他進行判定，因此重發牌並清除上一手。
        self.start(3)
        self.play()
        self.game.disconnect("p1")
        self.assertEqual(self.game.rounds, 2)
        self.assertIsNone(self.game.public_state()["last_play"])
        self.assertTrue(all(len(self.game.players[p].hand) == 5 for p in ("p2", "p3")))
        self.reject("no_last_play", "p2", "challenge", **self.ids())

    def test_current_leaver_keeps_other_players_challenge(self):
        # 輪到第二位時他離線，第三位接手後仍能質疑第一位剛出的牌。
        self.start(3)
        self.play()
        self.ok("p2", "leave")
        self.assertEqual(self.game.active_player_id, "p3")
        self.assertEqual(self.game.rounds, 1)
        result = self.ok("p3", "challenge", **self.ids())
        self.assertEqual(event(result, "reveal")["played_by"], "p1")

    def test_safe_player_leaving_is_eliminated(self):
        # 下莊只讓玩家暫停本輪行動。主動離開或斷線仍算退出本場。
        self.start(3)
        for count in (3, 1, 1, 2, 1):
            self.play(count)
        self.assertFalse(self.game.players["p1"].hand)
        self.game.disconnect("p1")
        self.assertFalse(self.game.players["p1"].alive)
        self.assertEqual(self.game.active_player_id, "p3")
        self.assertEqual(self.game.public_state()["last_play"]["player_id"], "p2")

    def test_other_leaver_creates_duel_and_expires_old_action(self):
        # 即使目前輪到的人沒變，另一位離線也可能把局面改為最終對決，舊請求必須失效。
        self.start(3)
        for count in (3, 1, 1, 2):
            self.play(count)
        stale = self.ids()
        self.game.disconnect("p3")
        self.reject("stale_turn", "p2", "play", card_ids=["K-1"], **stale)
        self.reject("wrong_phase", "p2", "play", card_ids=["K-1"], **self.ids())
        self.ok("p2", "give_up", **self.ids())

    def test_only_holder_leaves_no_penalty_for_empty_players(self):
        # 只剩一人持牌而他突然離線時，其他空手玩家都不能再受罰。
        self.start(3)
        for count in (3, 3, 1, 2, 2):
            self.play(count)
        self.game.disconnect("p3")
        self.assertEqual(self.game.rounds, 2)
        self.assertEqual(self.game.active_player_id, "p1")
        self.assertTrue(all(p.risk_stage == 0 for p in self.game.players.values()))

    def test_disconnect_never_causes_self_challenge(self):
        # 若輪轉後唯一持牌者就是上一手出牌者，重發牌以避免質疑自己。
        self.start(3)
        for count in (3, 1, 1, 2, 1):
            self.play(count)
        self.game.disconnect("p3")
        self.assertEqual(self.game.rounds, 2)
        self.assertIsNone(self.game.public_state()["last_play"])

    def test_empty_room_can_be_reused(self):
        # 所有人離開後回到空大廳。下一位加入者接任房主並拿到新的玩家 ID。
        self.start()
        self.game.disconnect("p2")
        self.game.disconnect("p1")
        self.assertEqual(self.game.phase, "LOBBY")
        self.assertEqual(self.game.players, {})
        new_host = self.join("新房主")
        self.assertTrue(self.game.players[new_host].is_host)
        self.assertNotIn(new_host, {"p1", "p2"})

    def test_restart_resets_progress_but_not_ids(self):
        # 新場次清掉單場資料及風險進度，保留遞增的輪次編號和行動編號。
        self.start(limit=1)
        self.play()
        old = self.ids()
        self.ok("p2", "challenge", **old)
        self.reject("not_host", "p2", "return_lobby")
        lobby = event(self.ok("p1", "return_lobby"), "state")
        self.assertIsNone(lobby["round_id"])
        for pid in ("p1", "p2"):
            p = self.game.players[pid]
            self.assertEqual((p.alive, p.ready, p.risk_stage, p.hand), (True, False, 0, []))
            self.assertEqual((p.plays, p.challenges, p.challenges_won), (0, 0, 0))
            self.ok(pid, "ready", ready=True)
        self.ok("p1", "start")
        self.assertGreater(self.game.round_id, old["round_id"])
        self.assertGreater(self.game.turn_id, old["turn_id"])
        self.reject("stale_turn", "p1", "play", card_ids=["A-1"], **old)
        self.assertEqual(self.game.rounds, 1)

    # 規則問答與 JSON 戰績存取
    def test_queries_are_private_read_only_and_within_frame_limit(self):
        # 用 rule_id 查單題、用 None 查全部。確認整份回覆可放入 A 允許的單筆訊息大小。
        self.reject("unknown_rule", None, "rule_query", rule_id="不存在")
        result = self.send(None, "rule_query", rule_id=None)
        reply = result["reply"]
        self.assertEqual(reply["type"], "rule_result")
        self.assertLessEqual(len(json.dumps(reply, ensure_ascii=False).encode()), MAX_FRAME_BYTES)
        self.assertEqual(result["public_messages"], [])
        self.assertEqual(result["private_messages"], {})
        for item in reply["payload"]["items"]:
            self.assertEqual(set(item), {"id", "question", "answer"})
            self.assertTrue(all(type(s) is str and s for s in item.values()))
            one = self.send(None, "rule_query", rule_id=item["id"])
            self.assertEqual(one["reply"]["payload"]["items"], [item])
        self.assertEqual(self.game.state_version, 0)

    def test_no_early_stats_and_one_row_per_participant(self):
        # 先查進行中的第一場，再玩完兩場。結算訊息只列當場，查詢則累計已結束的兩場。
        self.start(limit=1)
        self.play(3)
        before = self.game.state_version
        first = self.send("p1", "stats_query")
        self.assertEqual(first["reply"]["payload"]["player"]["plays"], 0)
        self.assertEqual(self.game.state_version, before)
        self.assertEqual(first["public_messages"], [])
        self.ok("p2", "challenge", **self.ids())
        self.ok("p1", "return_lobby")
        for pid in ("p1", "p2"):
            self.ok(pid, "ready", ready=True)
        self.ok("p1", "start")
        self.play(2)
        result = self.ok("p2", "challenge", **self.ids())
        self.assertEqual(event(result, "game_over")["players"][0]["games_played"], 1)
        query = self.send("p1", "stats_query")["reply"]
        self.assertEqual(query["type"], "stats_result")
        self.assertEqual(query["payload"], {
            "games_total": 2, "rounds_total": 2,
            "player": {"player_id": "p1", "games_played": 2, "wins": 2,
                       "plays": 2, "challenges": 0, "challenges_won": 0},
        })
        second = self.send("p2", "stats_query")["reply"]["payload"]["player"]
        self.assertEqual(second["challenges"], 2)
        self.assertEqual(second["challenges_won"], 0)
        self.assertEqual(rates(second), {"win_rate": 0.0, "challenge_rate": 0.0})
        self.assertIsNone(rates(query["payload"]["player"])["challenge_rate"])

    def test_winning_challenge_and_multiple_rounds_counted_once(self):
        # 同一場發兩輪、兩次都抓謊成功。總場次應只加一，質疑成功次數則加二。
        self.start(limit=2)
        for _ in range(2):
            if self.game.active_player_id == "p1":
                self.play()
            self.ok("p2", "play", card_ids=["K-1"], **self.ids())
            self.ok("p1", "challenge", **self.ids())
        query = self.send("p1", "stats_query")["reply"]["payload"]
        self.assertEqual((query["games_total"], query["rounds_total"]), (1, 2))
        self.assertEqual(query["player"]["challenges_won"], 2)
        self.assertEqual(rates(query["player"]), {"win_rate": 1.0, "challenge_rate": 1.0})

    def test_save_reload_and_no_id_reuse(self):
        # 在暫存資料夾模擬關閉後重新啟動，驗證成績留存、同名分開及玩家 ID 不重用。
        with TemporaryDirectory() as folder:
            path = Path(folder) / "stats.json"
            self.game = Game(stats_path=path)
            a, b = self.join("同名"), self.join("同名")
            for pid in (a, b):
                self.ok(pid, "ready", ready=True)
            self.ok(a, "start")
            self.ok(b, "leave")
            self.assertTrue(path.is_file())
            saved = path.read_text(encoding="utf-8")
            for text in ("同名", "threshold", "rank", "card_id"):
                self.assertNotIn(text, saved)
            self.assertEqual(Statistics(path).query(a)["player"]["wins"], 1)
            self.assertEqual(Statistics(path).query(b)["player"]["wins"], 0)
            self.game = Game(stats_path=path)
            new = self.join("同名")
            self.assertNotIn(new, {a, b})
            self.assertEqual(self.game._stats.query(new)["player"]["games_played"], 0)
            self.assertEqual(self.game._stats.games_total, 1)

    def test_bad_file_is_preserved(self):
        # 提供損壞的 JSON 後再結算一場，檢查舊檔仍在，且本次成績暫時存於記憶體。
        with TemporaryDirectory() as folder:
            path = Path(folder) / "stats.json"
            path.write_text("bad json", encoding="utf-8")
            with self.assertLogs("server.statistics", level="WARNING"):
                stats = Statistics(path)
            stats.record(1, [Player("p1", "甲").match_stats("p1")])
            self.assertEqual(stats.games_total, 1)
            self.assertEqual(path.read_text(encoding="utf-8"), "bad json")


if __name__ == "__main__":
    unittest.main()

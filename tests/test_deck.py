"""B-01 牌組單元測試。使用固定亂數重現牌序，不需 TCP 或圖形介面。"""

import random
import unittest
from collections import Counter

from common.constants import TARGET_RANKS
from server.deck import deal, is_honest, new_deck, ordered_deck


# 執行方式：在專案根目錄輸入 python -m unittest -v tests.test_deck。
# 測試把規則書中的數量直接寫成預期值，避免共用常數寫錯時測試也跟著通過。
class DeckTests(unittest.TestCase):
    def test_exact_composition_and_ids(self):
        # 分開檢查總張數、各牌型數量和 ID。只驗證 20 張會漏掉重複發出同一張牌的情況。
        deck = new_deck()
        self.assertEqual(len(deck), 20)
        self.assertEqual(Counter(c["rank"] for c in deck), {"A": 6, "K": 6, "Q": 6, "JOKER": 2})
        self.assertEqual(len({c["card_id"] for c in deck}), 20)

    def test_reproducible_shuffle(self):
        # 固定種子讓同一副牌可以重現。兩個不同種子的結果也分開比對。
        first = new_deck(random.Random(123))
        self.assertEqual(first, new_deck(random.Random(123)))
        self.assertNotEqual(first, ordered_deck())
        self.assertNotEqual(first, new_deck(random.Random(321)))

    def test_each_round_uses_fresh_cards(self):
        # 故意改第一副牌的一張。如果兩輪共用同一份卡牌資料，第二副也會被改到。
        first, second = ordered_deck(), ordered_deck()
        first[0]["card_id"] = "changed"
        self.assertNotEqual(first, second)

    def test_two_to_four_players_and_reserve(self):
        # 每人五張，所以剩牌數應為 20 減去人數乘以 5。subTest 可顯示出錯的是哪種人數。
        for n, left in [(2, 10), (3, 5), (4, 0)]:
            with self.subTest(n=n):
                cards = new_deck()
                hands, reserve = deal(cards, n)
                self.assertEqual([len(h) for h in hands], [5] * n)
                self.assertEqual(len(reserve), left)
                # 把所有人的手牌接回一份清單，再接上剩牌，確認沒有漏牌或重複發牌。
                self.assertEqual(sum(hands, []) + reserve, cards)
                self.assertEqual(len({c["card_id"] for c in sum(hands, []) + reserve}), 20)

    def test_fixed_deck_is_not_modified(self):
        # 提供固定順序的牌組。改動玩家拿到的牌或剩牌，都不該影響輸入資料。
        deck = ordered_deck()
        hands, reserve = deal(deck, 2)
        self.assertEqual(hands[0], deck[:5])
        hands[0][0]["rank"] = "Q"
        reserve.clear()
        self.assertEqual(deck, ordered_deck())

    def test_invalid_player_count(self):
        # 不只測人數上下限，也測布林值和浮點數，確保函式只收整數。
        for n in (0, 1, 5, True, 2.0):
            with self.assertRaises(ValueError):
                deal(ordered_deck(), n)

    def test_wrong_composition_and_duplicate_id(self):
        # 依序驗證缺牌、總張數正確但比例錯誤，以及兩張牌意外使用相同 ID。
        broken = ordered_deck()
        broken[2]["rank"] = "JOKER"
        duplicate = ordered_deck()
        duplicate[1]["card_id"] = duplicate[0]["card_id"]
        for cards in (ordered_deck()[:-1], broken, duplicate):
            with self.assertRaises(ValueError):
                deal(cards, 2)

    def test_jokers_match_any_target(self):
        # 兩張 Joker 都能替代指定牌。迴圈會依序檢查 A、K、Q 三種情境。
        deck = ordered_deck()
        jokers = [c for c in deck if c["rank"] == "JOKER"]
        for target in TARGET_RANKS:
            right = next(c for c in deck if c["rank"] == target)
            self.assertTrue(is_honest(jokers, target))
            self.assertTrue(is_honest([right, *jokers], target))

    def test_one_wrong_rank_is_a_lie(self):
        # 固定牌序的第 0、6、末張分別為 A、K、Joker。指定 A 時，只要有 K 就算說謊。
        deck = ordered_deck()
        self.assertFalse(is_honest([deck[0], deck[6], deck[-1]], "A"))
        self.assertFalse(is_honest([], "A"))


if __name__ == "__main__":
    unittest.main()

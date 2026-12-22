"""B-01 牌組與真假判定。只依賴共用規格，測試可傳入固定順序的牌組。"""

from collections import Counter
from collections.abc import Sequence
from random import Random, SystemRandom

# 人數、每人張數與牌型數量由共同規格決定，避免不同模組各寫一份。
from common.constants import (
    CARDS_PER_PLAYER, DECK_COUNTS, MAX_PLAYERS, MIN_PLAYERS, TargetRank,
)
from common.protocol import Card


def ordered_deck() -> list[Card]:
    """每輪產生全新的牌。Card ID 只要求輪內唯一，操作另核對 round_id。"""
    # 外層依序讀取牌型和數量，內層從 1 開始編號。
    # 例如同樣是 A，A-1 和 A-2 可以分開選取，也可以一起打出。
    return [
        Card(card_id=f"{rank}-{index}", rank=rank)
        for rank, count in DECK_COUNTS
        for index in range(1, count + 1)
    ]


def new_deck(rng: Random | None = None) -> list[Card]:
    # 先建立新牌組，避免上輪已經發出的牌影響新一輪。
    cards = ordered_deck()
    # 測試時可傳入有固定種子的亂數物件。一般開局預設用系統亂數。
    # shuffle 直接調換清單內的順序，因此下方回傳的是 cards。
    (rng if rng is not None else SystemRandom()).shuffle(cards)
    return cards


def deal(cards: Sequence[Card], player_count: int) -> tuple[list[list[Card]], list[Card]]:
    """按座位順序每人取五張，回傳手牌與剩牌，原始測試牌組不受影響。"""
    # 人數必須是整數。Python 的 True 也能當成數字使用，這裡只接受 int。
    if type(player_count) is not int or not MIN_PLAYERS <= player_count <= MAX_PLAYERS:
        raise ValueError("發牌人數超出規格")
    # Counter 統計各牌型的張數。即使總數仍有 20 張，多一張 A、少一張 K 也不合格。
    if Counter(card["rank"] for card in cards) != Counter(dict(DECK_COUNTS)):
        raise ValueError("牌型或張數與共用規格不符")
    ids = [card["card_id"] for card in cards]
    # set 會去掉重複值。比對去重前後的長度，就能找出重複使用的 Card ID。
    if not all(isinstance(cid, str) and cid for cid in ids) or len(ids) != len(set(ids)):
        raise ValueError("每張牌必須有唯一且非空的字串 ID")
    # 只保留卡牌的兩個正式欄位，避免測試資料夾帶其他資訊。
    deck = [Card(card_id=c["card_id"], rank=c["rank"]) for c in cards]
    # 以 3 人為例，stop 為 15。切片依序取第 0～4、5～9、10～14 張（索引從 0 開始）。
    stop = player_count * CARDS_PER_PLAYER
    hands = [deck[i:i + CARDS_PER_PLAYER] for i in range(0, stop, CARDS_PER_PLAYER)]
    # 索引從 stop 開始的牌留在伺服器，不會出現在任何人的手牌中。
    return hands, deck[stop:]


def is_honest(cards: Sequence[Card], target: TargetRank) -> bool:
    """只檢查被質疑的上一手。只要混入一張不符的普通牌就算說謊。"""
    # 例如本輪指定 K，K 加 Joker 算誠實，K 加 Q 就算說謊。
    # all 對空清單也會回傳 True，因此先用 bool 排除空手。
    return bool(cards) and all(card["rank"] in (target, "JOKER") for card in cards)

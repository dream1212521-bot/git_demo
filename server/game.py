"""組員 B 的單桌核心。A 以 TCPServer(game=Game()) 注入並依序呼叫。

公開介面為 handle(player_id, request) 與 disconnect(player_id)。
所有回傳值都是當下的快照。本模組不持有連線，不啟動執行緒，也不呼叫 GUI。
每間房使用一個 Game。房號和連線由 A 管理，房主可直接開始，其他真人須準備。

測試指令（專案根目錄）
    python -m unittest -v tests.test_deck tests.test_game

交接重點
    一輪只剩一名在線、存活且仍持牌的玩家時，該玩家不可跟牌。
    在 PLAYER_TURN 可從 players、last_play 與 active_player_id 判斷最終對決。
    核心接受 give_up 搭配 round_id、turn_id，放棄時更新狀態，不翻牌。
    放棄質疑用 give_up，不能用 leave 代替，離開會直接淘汰。
    房主用 add_bot、remove_bot 和空 payload 增減電腦，A 需開放這兩種請求。
    只有質疑會推送 reveal，使用原輪次 ID 和結算後的新版本號。
"""

# 閱讀順序：從 Game.handle 看請求如何進入，再看 _dispatch 分派操作。
# 出牌走 _play，質疑走 _resolve，狀態改變後由 _publish 組好回傳資料。
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from random import Random, SystemRandom

# 常數與訊息欄位由全組共用。這裡只用資料型別，不建立 TCP 連線。
from common.constants import (
    MAX_NAME_LENGTH, MAX_PLAY_CARDS, MAX_PLAYERS, MIN_PLAY_CARDS, MIN_PLAYERS,
    RISK_STAGES, TARGET_RANKS, Phase, TargetRank,
)
from common.protocol import Card, GameResult, LastPlay, Message, PublicState
from .deck import deal, is_honest, new_deck
from .player import Player
from .statistics import DEFAULT_PATH, Statistics

# 從這支程式所在位置往上找到專案根目錄。即使切換目前工作目錄，也能找到規則檔。
# 規則問答供玩家閱讀。實際出牌和判定由下方程式執行，改問答文字不會更改玩法。
RULES_FILE = Path(__file__).resolve().parents[1] / "data" / "rules.json"


# frozen 避免意外改寫上一手的欄位，repr=False 避免物件摘要顯示蓋牌。
@dataclass(frozen=True, repr=False)
class _Play:
    """上一手的真實內容由核心保管，只能在成功執行質疑時翻開。"""
    player_id: str
    cards: tuple[Card, ...]


# 規則檢查不通過時，送出供程式判斷的錯誤代碼，以及畫面可以直接顯示的說明。
class _Rejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _message(kind: str, payload: dict, request_id: int | None = None) -> Message:
    # 直接回覆沿用原本的 request_id。伺服器主動發出的事件則使用 None。
    return Message(type=kind, request_id=request_id, payload=payload)


def _reply_only(reply: Message) -> GameResult:
    # 查詢規則、查詢統計或操作失敗都只需要回覆發問者，不用廣播全桌。
    return GameResult(reply=reply, public_messages=[], private_messages={})


def decide_bot_action(hand: Sequence[Card], target: TargetRank, last_count: int,
                      duel: bool, rng: Random) -> list[str] | None:
    """回傳要出的 Card ID，None 表示質疑。呼叫前必須確認電腦仍有手牌。"""
    # 參考展示版的人機策略。最終對決不能再跟牌，電腦固定選擇抓謊。
    if duel:
        return None
    matching = [c["card_id"] for c in hand if c["rank"] in (target, "JOKER")]
    # 沒有上一手就只能出牌。有上一手時，張數與自己手上的真牌會影響質疑意願。
    if last_count:
        chance = 0.25
        if last_count >= 3 or len(matching) >= 3:
            chance = 0.65
        elif last_count == 2:
            chance = 0.38
        if rng.random() < chance:
            return None

    # 多半優先出真牌；有時從整手牌選取，保留說謊機會。抽樣不重複。
    choices = matching if matching and rng.random() < 0.72 else [c["card_id"] for c in hand]
    count = min(len(choices), MAX_PLAY_CARDS, rng.choice((1, 1, 2)))
    return rng.sample(choices, count)


class Game:
    """一個實例對應一個房間。測試可指定亂數、發牌順序及暫存戰績的位置。"""

    def __init__(self, *, rng: Random | None = None,
                 deck_factory: Callable[[Random], Sequence[Card]] = new_deck,
                 stats_path: str | Path | None = DEFAULT_PATH, auto_bots: bool = True):
        # 正常開局使用系統亂數。測試時可以換成固定亂數及牌序，重現同一個局面。
        self._rng = rng if rng is not None else SystemRandom()
        self._deck_factory = deck_factory
        self._stats = Statistics.for_room(stats_path)
        self.auto_bots = auto_bots
        # B-10：建立房間時讀取一次規則問答，之後查詢不用反覆開檔。
        # items 是問答清單。每題的 id 用來查找，question 和 answer 給用戶端顯示。
        rules = json.loads(RULES_FILE.read_text(encoding="utf-8"))
        self._rules = {item["id"]: item for item in rules["items"]}
        # 若兩題使用相同 ID，字典只會保留其中一題，因此要比較筆數。
        if len(self._rules) != len(rules["items"]):
            raise ValueError("規則 ID 重複")

        self.players: dict[str, Player] = {}  # 保持入座順序，與玩家 ID 數值無關
        self.phase: Phase = "LOBBY"
        # state_version 讓畫面配對公開狀態與手牌。round_id 識別哪一輪，turn_id 識別哪一次行動。
        self.state_version = 0
        self.round_id = 0
        self.turn_id = 0
        self.rounds = 0  # 單場輪數。前面三個編號在同一個 Game 內不重用。
        self.active_player_id: str | None = None
        self.target_rank: TargetRank | None = None
        # 這兩份資料只留在核心。_last 保存待質疑的真牌，_remaining 保存本輪未發出的牌。
        self._last: _Play | None = None
        self._remaining: list[Card] = []

    # 請求入口與大廳管理（B-03、B-04）
    def handle(self, player_id: str | None, request: Message) -> GameResult:
        """A 已驗證封套與請求編號。規則檢查失敗只回 error，不推送、不改狀態。"""
        # player_id 由 A 根據連線提供。核心不採用玩家在請求內容裡自行填寫的身分。
        rid = request["request_id"]
        try:
            result = self._dispatch(player_id, request["type"], request["payload"], rid)
        except _Rejected as exc:
            return _reply_only(_message("error", {"code": exc.code, "message": str(exc)}, rid))

        return self._advance_bots(result)

    def disconnect(self, player_id: str) -> GameResult | None:
        """與 leave 共用清理流程。重複通知、已離線或已移除的玩家不再次結算。"""
        player = self.players.get(player_id)
        if player is None or player.is_bot or not player.connected:
            return None
        # 斷線通知沒有可以接收回覆的連線，因此傳入 None。其他在線玩家仍會收到新狀態。
        return self._advance_bots(self._leave(player, None))

    def _dispatch(self, pid: str | None, kind: str, data: Mapping[str, object],
                  rid: int | None) -> GameResult:
        # 玩家可先看規則再決定是否加入，所以在檢查座位之前處理 rule_query。
        # 例如 rule_id 為 "duel" 時取出最終對決的問答，JSON 的 null 讀入後則是 None，代表全部。
        if kind == "rule_query":
            key = data.get("rule_id")
            if key is None:
                items = list(self._rules.values())
            elif isinstance(key, str) and key in self._rules:
                items = [self._rules[key]]
            else:
                raise _Rejected("unknown_rule", "找不到這項規則")
            # 複製每題再回覆，以免呼叫端更動回傳值時連帶修改下一次查詢的內容。
            return _reply_only(_message("rule_result", {"items": [i.copy() for i in items]}, rid))

        if kind == "join":
            if pid is not None:
                raise _Rejected("already_joined", "已經加入大廳")
            self._require_phase("LOBBY")
            if len(self.players) >= MAX_PLAYERS:
                raise _Rejected("room_full", "大廳已滿")
            name = data.get("name")
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_NAME_LENGTH:
                raise _Rejected("invalid_message", "暱稱長度不符")
            # 只有通過所有加入條件才分配新 ID。桌上還沒有人時，第一位玩家自動成為房主。
            pid = self._stats.allocate_id()
            self.players[pid] = Player(pid, name.strip(), is_host=not self.players)
            return self._publish(_message("ack", {"player_id": pid}, rid))

        # 其餘請求都必須來自已加入且仍連線的玩家。離線者可能仍暫存在座位表等候結算。
        player = self.players.get(pid) if pid is not None else None
        if player is None or player.is_bot or not player.connected:
            raise _Rejected("not_joined", "請先加入大廳")
        ack = _message("ack", {}, rid)
        if kind == "stats_query":
            return _reply_only(_message("stats_result", self._stats.query(player.player_id), rid))
        if kind == "leave":
            return self._leave(player, ack)
        if kind in ("add_bot", "remove_bot"):
            self._require_phase("LOBBY")
            if not player.is_host:
                raise _Rejected("not_host", "只有房主可以調整電腦玩家")
            if data:
                raise _Rejected("invalid_message", "電腦操作不需要額外欄位")
            if kind == "add_bot":
                self._add_bot()
            else:
                self._remove_bot()
        elif kind == "ready":
            self._require_phase("LOBBY")
            ready = data.get("ready")
            if type(ready) is not bool:
                raise _Rejected("invalid_message", "準備狀態必須是布林值")
            # 重複按下相同的準備狀態時只回覆成功，避免產生多餘的狀態版本。
            if player.ready == ready:
                return _reply_only(ack)
            player.ready = ready
        elif kind in ("start", "return_lobby"):
            # 只有在大廳能開始遊戲，只有在整場結束後能返回大廳。兩者都需要房主資格。
            self._require_phase("LOBBY" if kind == "start" else "GAME_OVER")
            if not player.is_host:
                raise _Rejected("not_host", "只有房主能執行這項操作")
            if kind == "start":
                self._start()
            else:
                self._reset_lobby()
        elif kind in ("play", "challenge", "give_up"):
            # 先確認這位玩家現在有行動權，再分別處理出牌、質疑或放棄。
            self._require_turn(player, data)
            if kind == "play":
                self._play(player, data.get("card_ids"))
            else:
                return self._resolve(player, ack, give_up=kind == "give_up")
        else:
            raise _Rejected("unknown_type", "未知操作")
        return self._publish(ack)


    # B-03：房主可在大廳調整席位。由 _dispatch 統一檢查權限和發布狀態。
    def _add_bot(self) -> None:
        if len(self.players) >= MAX_PLAYERS:
            raise _Rejected("room_full", "真人與電腦合計最多四位")
        # 即使真人已取名 AI_1，也能選到下一個未使用的名稱。判定身分只看 is_bot。
        names = {p.name for p in self.players.values()}
        number = 1
        while f"AI_{number}" in names:
            number += 1
        pid = self._stats.allocate_id()
        self.players[pid] = Player(pid, f"AI_{number}", is_bot=True, ready=True)

    def _remove_bot(self) -> None:
        # C 的大廳只有一顆移除按鈕，依加入順序從最後一台電腦開始移除。
        for pid in reversed(self.players):
            if self.players[pid].is_bot:
                del self.players[pid]
                return
        raise _Rejected("no_bot", "目前沒有電腦玩家")

    # B-05：每次只執行一位電腦的行動。傳回的三個值可供 A 安排延遲事件。
    def pending_bot_turn(self) -> tuple[str, int, int] | None:
        if self.phase != "PLAYER_TURN" or self.active_player_id is None:
            return None
        p = self.players[self.active_player_id]
        if p.is_bot and p.alive and p.connected and p.hand:
            return p.player_id, self.round_id, self.turn_id
        return None

    def execute_bot_turn(self, bot_id: str, round_id: int, turn_id: int) -> GameResult | None:
        """僅供伺服器內部呼叫。過期或重複的事件直接忽略，不得從客戶端指定電腦身分。"""
        if (type(round_id) is not int or type(turn_id) is not int or
                self.pending_bot_turn() != (bot_id, round_id, turn_id)):
            return None
        bot = self.players[bot_id]
        self._require_turn(bot, {"round_id": round_id, "turn_id": turn_id})
        assert self.target_rank is not None
        # 只交給決策函式自己的手牌與公開資訊，不交出上一手真牌或隱藏風險。
        last_count = len(self._last.cards) if self._last else 0
        ids = decide_bot_action(bot.hand, self.target_rank, last_count, self._duel(), self._rng)
        if ids is None:
            return self._resolve(bot, None, give_up=False)
        self._play(bot, ids)
        return self._publish(None)  # 電腦沒有發出網路請求，因此沒有私人 ack。

    def _advance_bots(self, result: GameResult) -> GameResult:
        """將連續電腦回合併入原請求的回傳值，交給 A 依版本順序發送。"""
        # 若 A 選擇自行排程，建立 Game(auto_bots=False) 後再逐步呼叫 execute_bot_turn。
        # 預設自動輪轉，沒有 sleep、額外執行緒或 TCP 相依。
        if not self.auto_bots or not result["public_messages"]:
            return result
        while (turn := self.pending_bot_turn()) is not None:
            step = self.execute_bot_turn(*turn)
            if step is None:
                break
            # 保留每手的 state 和同版本 hand。原本的 ack 只回一次。
            result["public_messages"].extend(step["public_messages"])
            for pid, messages in step["private_messages"].items():
                result["private_messages"].setdefault(pid, []).extend(messages)
        return result

    def _require_phase(self, expected: Phase) -> None:
        if self.phase != expected:
            raise _Rejected("wrong_phase", "目前階段無法執行這項操作")

    def _require_turn(self, player: Player, data: Mapping[str, object]) -> None:
        self._require_phase("PLAYER_TURN")
        # 即使同一個人又輪到出牌，先前傳來的舊請求也不能重複執行。
        # 特別檢查型別，避免 Python 將 True 或 1.0 當成整數編號 1。
        for key, current in (("round_id", self.round_id), ("turn_id", self.turn_id)):
            value = data.get(key)
            if type(value) is not int or value != current:
                raise _Rejected("stale_turn", "行動已過期，請等待最新狀態")
        if player.player_id != self.active_player_id or not player.alive or not player.hand:
            raise _Rejected("not_your_turn", "目前沒有行動權")

    def _reset_lobby(self) -> None:
        # 只重設單場資料，保留版本、輪次與行動編號，避免新場次誤收上一場的操作。
        self.phase = "LOBBY"
        self.active_player_id = None
        self.target_rank = None
        self._last = None
        self._remaining.clear()
        self.rounds = 0
        for player in self.players.values():
            player.reset()

    # 開局與每輪交棒（B-05）
    def _start(self) -> None:
        if len(self.players) < MIN_PLAYERS:
            raise _Rejected("not_enough_players", "玩家人數不足")
        # 房主按下「開始」即代表準備完成，電腦自動準備。其他真人仍可取消準備。
        if any(not p.ready for p in self.players.values() if not p.is_host and not p.is_bot):
            raise _Rejected("not_ready", "請等待其他真人玩家準備完成")
        # 整場開始才替每人抽出獨立的隱藏門檻。之後換輪只發牌，保留每人的風險進度。
        for player in self.players.values():
            player.reset(self._rng.randint(1, RISK_STAGES))
        self.rounds = 0
        # 首輪隨機選擇起始玩家。後續各輪由 _resolve 根據受罰者的位置決定。
        self._new_round(self._rng.choice(list(self.players.values())))

    def _new_round(self, starter: Player) -> None:
        self.phase = "ROUND_START"
        # 下莊者手上雖然沒有牌，只要仍存活且連線，新一輪就會重新拿牌。
        alive = [p for p in self.players.values() if p.alive and p.connected]
        hands, self._remaining = deal(self._deck_factory(self._rng), len(alive))
        # zip 把每位玩家與分好的五張手牌依序配對。最後剩下的牌只留在 _remaining。
        for player, hand in zip(alive, hands):
            player.hand = hand
        self.target_rank = self._rng.choice(TARGET_RANKS)
        self.round_id += 1
        self.rounds += 1
        # 換輪後不能再質疑上一輪的牌，第一位玩家必須先出牌。
        self._last = None
        self._turn(starter)

    def _turn(self, player: Player) -> None:
        # 每交棒一次就換一個 turn_id，讓前一次行動的編號立即失效。
        self.active_player_id = player.player_id
        self.turn_id += 1
        self.phase = "PLAYER_TURN"

    def _next(self, after: Player, *, needs_cards: bool) -> Player | None:
        """由下一個座位繞一圈。選新輪首家時不看舊手牌數。"""
        seats = list(self.players.values())
        start = seats.index(after) + 1
        # 把座位表的後半接回前半。例如甲、乙、丙、丁，從丙之後會依序找丁、甲、乙、丙。
        # 本輪交棒須跳過空手者。找下一輪首家時則允許選到本輪已下莊的人。
        return next((p for p in seats[start:] + seats[:start]
                     if p.connected and p.alive and (p.hand or not needs_cards)), None)

    def _duel(self) -> bool:
        # 正常行動階段若只剩一位持牌者，上一手必為另一人剛打完的手牌。
        # 持牌人數決定能否跟牌。仍存活的人數才決定有沒有贏家，兩者不可混用。
        return sum(bool(p.hand) for p in self.players.values() if p.alive) == 1

    # 蓋牌與質疑（B-06、B-07）
    def _play(self, player: Player, ids: object) -> None:
        if self._duel():
            raise _Rejected("wrong_phase", "最終對決只能質疑或放棄質疑")
        # 先將自己的手牌做成 ID 對照表，再一次檢查張數、歸屬和重複 ID。
        # 全部合格後才移除手牌，避免一組牌選錯一張，其他張卻已被扣掉。
        owned = {card["card_id"]: card for card in player.hand}
        if (not isinstance(ids, list) or not MIN_PLAY_CARDS <= len(ids) <= MAX_PLAY_CARDS
                or any(not isinstance(cid, str) or cid not in owned for cid in ids)
                or len(set(ids)) != len(ids)):
            raise _Rejected("invalid_cards", "請選擇一至三張不重複的自有手牌")
        # 不檢查牌面是否誠實。下一位玩家選擇跟牌，就放棄對更早一手的質疑。
        # 保存此手真牌，供下一位玩家質疑。公開狀態只會列出出牌者與張數。
        self._last = _Play(player.player_id, tuple(owned[cid] for cid in ids))
        player.hand = [c for c in player.hand if c["card_id"] not in ids]
        # 一次打三張仍算一次出牌。若剛好打完，下一位仍可質疑這最後一手。
        player.plays += 1
        following = self._next(player, needs_cards=True)
        assert following is not None and following is not player
        self._turn(following)

    def _resolve(self, caller: Player, ack: Message | None, *, give_up: bool) -> GameResult:
        last = self._last
        # 沒有上一手、上一手是自己，或不在最終對決卻想放棄，都要在判定前退回。
        if last is None or last.player_id == caller.player_id:
            raise _Rejected("no_last_play", "目前沒有可質疑的上一手")
        if give_up and not self._duel():
            raise _Rejected("wrong_phase", "只有最終對決能放棄質疑")

        self.phase = "RESOLUTION"
        previous = self.players[last.player_id]
        assert self.target_rank is not None
        # 放棄時不驗牌、不計入質疑次數、不送 reveal。
        success = not give_up and not is_honest(last.cards, self.target_rank)
        # 質疑成功代表抓到謊言，由上一手出牌者受罰。質疑失敗或放棄則由當前玩家受罰。
        loser = previous if success else caller
        eliminated = loser.apply_risk()
        reveal = None
        if not give_up:
            caller.challenges += 1
            caller.challenges_won += int(success)
            # 記下被質疑那一輪的編號與目標牌型。即使同時發出新一輪的手牌，畫面仍能正確翻牌。
            reveal = {
                "round_id": self.round_id, "target_rank": self.target_rank,
                "challenger_id": caller.player_id, "played_by": previous.player_id,
                "cards": [c.copy() for c in last.cards], "challenge_succeeded": success,
                "penalty_player_id": loser.player_id, "risk_stage": loser.risk_stage,
                "eliminated": eliminated,
            }

        # 先保存上一輪的翻牌結果，再決定下一輪。勝負優先於重發牌。
        if self._alive_count() <= 1:
            return self._finish(ack, reveal)
        # 受罰者仍存活就先出。若已淘汰，由其下一個存活座位開始，不看舊手牌張數。
        starter = self._next(loser, needs_cards=False) if eliminated else loser
        assert starter is not None
        self._new_round(starter)
        return self._publish(ack, reveal=reveal)

    # 離線、觀戰與勝負結算（B-08）
    def _alive_count(self) -> int:
        # 已安全下莊的玩家仍存活，因此這裡不檢查手牌數量。
        return sum(p.alive and p.connected for p in self.players.values())

    def _leave(self, player: Player, reply: Message | None) -> GameResult:
        """主動離開、斷線和傳送失敗只走這條路。空手或觀戰也能離開。"""
        player.connected = False
        player.alive = False
        player.hand.clear()
        if player.is_host:
            player.is_host = False
            # 房主離開後，由最早加入且仍連線的玩家接任。已淘汰的觀戰者仍能操作結算畫面。
            successor = next((p for p in self.players.values() if p.connected and not p.is_bot), None)
            if successor is not None:
                successor.is_host = True

        # 最後一位真人離開就停止人機輪轉，交回空大廳給 A 回收。
        # 對局中仍照離線規則計入戰績；若剩多台電腦，沒有唯一贏家。
        if not any(p.connected and not p.is_bot for p in self.players.values()):
            if self.phase == "PLAYER_TURN":
                return self._finish(reply)
            self.players.clear()
            self._reset_lobby()
            return self._publish(reply)

        if self.phase in ("LOBBY", "GAME_OVER"):
            # 大廳還沒開始計分，結算畫面則已寫完戰績。這兩個階段可以直接移除座位。
            del self.players[player.player_id]
            if not self.players:
                self._reset_lobby()
            return self._publish(reply)

        # 對局中離線的座位保留到結算，統計才不會遺漏中途退出者。
        if self._alive_count() <= 1:
            return self._finish(reply)

        assert self.active_player_id is not None
        current = self.players[self.active_player_id]
        # 需要分辨離開的是上一手出牌者、目前行動者，還是其他玩家，才能決定是否繼續本輪。
        last_left = self._last is not None and self._last.player_id == player.player_id
        candidate = self._next(player, needs_cards=True) if current is player else current
        # 上一手已離線、沒人有牌，或僅能質疑自己時，依草案免罰重發。
        no_target = (self._last is None or
                     (candidate is not None and self._last.player_id == candidate.player_id))
        if last_left or candidate is None or (self._duel() and no_target):
            # 本版的斷線補充規則：無法繼續時免罰重發，從離開者之後的第一位存活玩家開始。
            starter = self._next(player, needs_cards=False)
            assert starter is not None
            self._new_round(starter)
        elif current is player or self._duel():
            # 即使目前行動者沒換人，若離線使局面變成最終對決，原本的跟牌請求也必須失效。
            self._turn(candidate)
        return self._publish(reply)

    def _finish(self, reply: Message | None, reveal: dict | None = None) -> GameResult:
        survivors = [p.player_id for p in self.players.values() if p.alive]
        winner = survivors[0] if len(survivors) == 1 else None
        # 先列出全部參賽者的單場成績，再清除離線座位。這樣中途離開的玩家也有參賽紀錄。
        rows = [p.match_stats(winner) for p in self.players.values()]
        self._stats.record(self.rounds, rows)
        result = {"winner_id": winner, "rounds": self.rounds, "players": rows}
        # 進入 GAME_OVER 後不再允許對局操作。此時離線不會改寫已經決定的勝負。
        self.phase = "GAME_OVER"
        self.active_player_id = None
        self._last = None
        self._remaining.clear()
        self.players = {pid: p for pid, p in self.players.items() if p.connected}
        if not any(not p.is_bot for p in self.players.values()):
            self.players.clear()
        for player in self.players.values():
            player.hand.clear()
        if not self.players:
            self._reset_lobby()
        return self._publish(reply, reveal=reveal, result=result)

    # 組裝交給 A 的快照與訊息（B-04）
    def public_state(self) -> PublicState:
        """輸出白名單欄位。絕不使用整個玩家物件或整手真牌產生公開快照。"""
        last = self._last
        return PublicState(
            state_version=self.state_version, phase=self.phase,
            round_id=None if self.phase == "LOBBY" else self.round_id,
            turn_id=None if self.phase == "LOBBY" else self.turn_id,
            target_rank=self.target_rank, active_player_id=self.active_player_id,
            # 只公開出牌者與張數，真實的 cards 在發生質疑時才由 reveal 送出。
            last_play=LastPlay(player_id=last.player_id, card_count=len(last.cards)) if last else None,
            players=[p.public() for p in self.players.values()],
        )

    def _publish(self, reply: Message | None, *, reveal: dict | None = None,
                 result: dict | None = None) -> GameResult:
        """每次成功變更只增加一版。A 依版本將每份私人手牌放到對應 state 後面。"""
        self.state_version += 1
        version = self.state_version
        public = []
        # 若有質疑，先讓畫面拿到翻牌內容，再更新公開狀態。結算事件使用同一個版本號。
        if reveal is not None:
            public.append(_message("reveal", {"state_version": version, **reveal}))
        public.append(_message("state", self.public_state()))
        if result is not None:
            public.append(_message("game_over", {"state_version": version, **result}))
        # 每位收件者各有自己的 hand，即使是空手也要傳空清單。
        # A 依玩家 ID 取出對應的手牌，在同版本 state 之後送出，最後才送 game_over。
        private = {
            pid: [_message("hand", player.private(version))]
            for pid, player in self.players.items() if player.connected and not player.is_bot
        }
        return GameResult(reply=reply, public_messages=public, private_messages=private)

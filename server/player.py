"""B-02 玩家資料。公開欄位、私人手牌與伺服器保留的判定資料分開處理。"""

from dataclasses import dataclass, field

from common.constants import RISK_STAGES
from common.protocol import Card, PrivateHand, PublicPlayer


# dataclass 依下面的欄位建立初始化方法。每個 Player 物件代表一個座位上的玩家。
@dataclass
class Player:
    # 玩家 ID 由伺服器分配，用來辨識操作和戰績。暱稱只供顯示，允許重名。
    player_id: str
    name: str
    is_host: bool = False
    ready: bool = False
    # 連線與存活分開記錄。玩家被淘汰後仍可連線觀戰，但沒有行動權。
    connected: bool = True
    alive: bool = True
    # default_factory 讓每位玩家擁有獨立的手牌清單。repr=False 避免列印物件時顯示手牌。
    hand: list[Card] = field(default_factory=list, repr=False)
    # 公開的 risk_stage 記錄已受罰次數。下方的 _threshold 則是伺服器保留的淘汰門檻。
    risk_stage: int = 0
    # 每場只抽一次，重新發牌時保留。不得送給用戶端或寫入日誌。
    _threshold: int = field(default=0, repr=False)
    # 這三個數字只記本場。一次合法出牌即使打了三張，plays 仍只加一。
    plays: int = 0
    challenges: int = 0
    challenges_won: int = 0

    # 只有核心可建立電腦。電腦占一個有效座位，沒有 TCP 連線，也不能當房主。
    is_bot: bool = False

    def reset(self, threshold: int = 0) -> None:
        """回大廳或整場重開時使用。新一輪只換手牌。"""
        # 開始新場時，保留身分和房主資格。仍連線的玩家即使上場被淘汰也能重新參加。
        self.ready = self.is_bot  # 再玩一局時電腦自動準備，真人重新選擇。
        self.alive = self.connected
        self.hand.clear()
        self.risk_stage = 0
        # 回大廳時預設為 0，開局時 Game._start 才傳入 1 到 6 的隨機值。
        self._threshold = threshold
        self.plays = self.challenges = self.challenges_won = 0

    def apply_risk(self) -> bool:
        """已存活到第 k 次時，條件淘汰機率為 1 / (7 - k)。"""
        # 尚未開局或已被淘汰時，不能再次累加風險。
        if not self.alive or not 1 <= self._threshold <= RISK_STAGES:
            raise RuntimeError("目前玩家無法進行風險判定")
        # 例子：門檻為 3 時，前兩次受罰都會存活，第三次才淘汰。換輪不重新抽門檻。
        self.risk_stage += 1
        if self.risk_stage >= self._threshold:
            self.alive = False
            self.hand.clear()
        # 回傳 True 表示這次被淘汰，讓 Game 決定是否結束遊戲或順延起始座位。
        return not self.alive

    def public(self) -> PublicPlayer:
        # 只列出能讓全桌知道的欄位。其他人能知道還剩幾張，卻看不到各張牌的內容。
        row = PublicPlayer(
            player_id=self.player_id, name=self.name, is_host=self.is_host,
            ready=self.ready, connected=self.connected, alive=self.alive,
            card_count=len(self.hand), risk_stage=self.risk_stage,
        )

        # A 的舊版協定逐一比對欄位。多傳一個欄位會讓整桌快照被捨棄。
        # A 在共用 PublicPlayer 宣告 is_bot: bool 後，所有座位自動附上此欄位。
        if "is_bot" in PublicPlayer.__required_keys__:
            row["is_bot"] = self.is_bot
        return row

    # Game._publish 會依玩家 ID 分開傳送私人手牌，版本號用來配對同一次的公開狀態。
    def private(self, version: int) -> PrivateHand:
        # 建立獨立副本，避免送出的舊快照隨後續出牌而改變。
        return PrivateHand(state_version=version, cards=[c.copy() for c in self.hand])

    def match_stats(self, winner_id: str | None) -> dict:
        # 結算時每位參賽者都有一筆資料。勝者的 wins 為 1，其餘為 0，離線者也列入參賽人數。
        return {
            "player_id": self.player_id, "games_played": 1,
            "wins": int(self.player_id == winner_id), "plays": self.plays,
            "challenges": self.challenges, "challenges_won": self.challenges_won,
        }

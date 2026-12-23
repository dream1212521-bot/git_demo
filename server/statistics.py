"""B-09 每場只在結算時累計一次，統計查詢不會提前透露本輪資訊。

現有 join 沒有帳號。留在大廳重開可累計個人成績，重新加入會拿到新 ID。
不以暱稱認人，也不在檔案中保存暱稱、手牌或淘汰門檻。
"""

import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from weakref import WeakValueDictionary

# 這是執行後才產生的本機戰績檔，不必上傳。規則問答另由 game.py 讀取 data/rules.json。
DEFAULT_PATH = Path(__file__).resolve().parents[1] / "logs" / "game_stats.json"
# 固定累計的五個欄位。勝率由勝場除以場次求得，不另外儲存可能過期的百分比。
COUNTERS = ("games_played", "wins", "plays", "challenges", "challenges_won")
logger = logging.getLogger(__name__)


def _empty() -> dict[str, int]:
    # 新的玩家還沒有任何已結算的場次，每個計數器從 0 開始。
    return dict.fromkeys(COUNTERS, 0)


def rates(row: dict) -> dict[str, float | None]:
    """本機分析用。線上只送計數，畫面可自行換算成百分比，無樣本時顯示破折號。"""
    # 例如參加 4 場贏 1 場，得到 0.25。尚未參賽時用 None 區分沒有資料和勝率為零。
    return {
        "win_rate": row["wins"] / row["games_played"] if row["games_played"] else None,
        "challenge_rate": (row["challenges_won"] / row["challenges"]
                           if row["challenges"] else None),
    }


class Statistics:
    """同一個 Server 行程內，共用相同戰績檔的房間也共用 ID 與統計。"""

    # 各房只共用戰績，牌桌與手牌仍各自獨立。最後一房釋放後可從檔案重讀。
    _rooms = WeakValueDictionary()
    _rooms_lock = Lock()

    @classmethod
    def for_room(cls, path: str | Path | None):
        if path is None:
            return cls(None)  # 單元測試每桌各用一份記憶體，不寫硬碟。
        key = Path(path).resolve()
        with cls._rooms_lock:
            stats = cls._rooms.get(key)
            if stats is None:
                stats = cls(key)
                cls._rooms[key] = stats
            return stats

    def __init__(self, path: str | Path | None = DEFAULT_PATH):
        self._lock = Lock()
        self.path = Path(path) if path is not None else None
        # 全桌的總場次與總輪數各記一次。個人戰績則依玩家 ID 分開存放。
        self.games_total = 0
        self.rounds_total = 0
        self._players: dict[str, dict[str, int]] = {}
        # 首次執行沒有檔案時直接使用上面的空白統計，等第一場結束再存檔。
        if self.path is not None and self.path.exists():
            self._load()
        self._next_id = self.first_unused_id()

    def allocate_id(self) -> str:
        # 兩間房可能同時進人。取號及遞增要一起完成，不能各自從 p1 開始。
        with self._lock:
            pid = f"p{self._next_id}"
            self._next_id += 1
            return pid

    def _load(self) -> None:
        try:
            assert self.path is not None
            # 先將 JSON 文字解析成 Python 字典。所有欄位驗證完成後才會取代記憶體中的統計。
            data = json.loads(self.path.read_text(encoding="utf-8"))
            rows = data["players"]
            totals = [data["games_total"], data["rounds_total"]]
            if not isinstance(rows, dict):
                raise ValueError
            # 例如 p12 是合法 ID。逐筆核對玩家 ID 和五個統計欄位，避免把不相容的舊檔混進來。
            for pid, row in rows.items():
                if not (pid.startswith("p") and pid[1:].isascii() and pid[1:].isdigit()
                        and pid == f"p{int(pid[1:])}"
                        and isinstance(row, dict) and set(row) == set(COUNTERS)):
                    raise ValueError
                totals.extend(row.values())
            # 總計和個人計數都必須是非負整數，布林值也不能當作次數。
            if any(type(n) is not int or n < 0 for n in totals):
                raise ValueError
        except (KeyError, ValueError, TypeError, OSError):
            # 保留異常原檔，避免在下一場以空白成績覆寫。
            logger.warning("無法讀取統計檔，本次只在記憶體中記錄成績")
            self.path = None
            return
        self.games_total, self.rounds_total = totals[:2]
        self._players = rows

    def first_unused_id(self) -> int:
        # 若檔案已有 p1、p3，下一個 ID 從 p4 開始。空檔的預設最大值是 0。
        return 1 + max((int(pid[1:]) for pid in self._players), default=0)

    def record(self, rounds: int, players: list[dict]) -> None:
        # 每場只結算一次。鎖住更新和寫檔，避免兩間房同時結算時互相覆蓋。
        with self._lock:
            self._record_locked(rounds, players)

    def _record_locked(self, rounds: int, players: list[dict]) -> None:
        # 四人玩完一場共三輪，總場次只加 1、總輪數加 3。這兩行必須放在玩家迴圈外。
        self.games_total += 1
        self.rounds_total += rounds
        for row in players:
            # 第一次看到這位玩家才建立空白紀錄。留在大廳再開局時，會接續累計舊紀錄。
            entry = self._players.setdefault(row["player_id"], _empty())
            for key in COUNTERS:
                entry[key] += row[key]
        if self.path is not None:
            self._save()

    def query(self, player_id: str) -> dict:
        # 真人與電腦各用自己的 ID，查詢時只送出累計總數與本人紀錄。
        with self._lock:
            return {
                "games_total": self.games_total, "rounds_total": self.rounds_total,
                "player": {"player_id": player_id, **self._players.get(player_id, _empty())},
            }

    def _save(self) -> None:
        """同目錄暫存後原子替換，寫入失敗也不打斷勝負公告。"""
        path = self.path
        if path is None:
            return
        temp = None
        try:
            path.parent.mkdir(exist_ok=True, parents=True)
            # 先寫到同一個目錄的暫存檔。若寫到一半失敗，先前完整的戰績檔仍然保留。
            with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                    delete=False) as stream:
                temp = Path(stream.name)
                json.dump({"games_total": self.games_total, "rounds_total": self.rounds_total,
                           "players": self._players}, stream, ensure_ascii=False, indent=2)
            # 離開 with 區塊後檔案已關閉，這時才以完整內容替換舊檔。
            os.replace(temp, path)
        except OSError:
            logger.warning("統計檔寫入失敗，本場成績仍保留於記憶體中")
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    logger.warning("無法清除統計暫存檔")

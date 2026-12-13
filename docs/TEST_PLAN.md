# 測試計畫

## 共同前置檢查

從專案根目錄在 VS Code 的 PowerShell 終端機執行。

```powershell
python --version
python -m compileall -q server client common tests
python -m unittest discover -s tests -v
```

目前共同基準預期是 `Ran 0 tests`。Python 3.13 未找到測試時可能回傳結束碼 5，請接著執行下方的前置檢查。各分支測試加入後，記錄實際執行數、失敗項目與結果。

再執行以下檢查。成功時應顯示 `Shared preflight OK (3 JSON examples)`。

```powershell
@'
import json
from pathlib import Path

import client
import common
import server
import tests
from common.constants import DECK_COUNTS, DEFAULT_PORT, MAX_FRAME_BYTES
from common.protocol import Card, LastPlay, Message, PrivateHand, PublicPlayer, PublicState

# 確認套件從目前專案匯入，避免誤用其他同名套件。
for package in (client, common, server, tests):
    assert Path(package.__file__).resolve() == Path(
        package.__name__, "__init__.py"
    ).resolve()

assert DEFAULT_PORT == 1060
assert dict(DECK_COUNTS) == {"A": 6, "K": 6, "Q": 6, "JOKER": 2}

# 從協定文件讀取實際範例，核對封套、公開欄位和私人手牌。
doc = Path("docs/PROTOCOL.md").read_text(encoding="utf-8-sig")
fence = chr(96) * 3
lines = doc.split(fence + "jsonl", 1)[1].split(fence, 1)[0].strip().splitlines()
messages = [json.loads(line) for line in lines]

assert [message["type"] for message in messages] == ["state", "hand", "play"]
assert all(len(line.encode("utf-8")) <= MAX_FRAME_BYTES for line in lines)
assert all(message.keys() == Message.__required_keys__ for message in messages)

state, hand, play = [message["payload"] for message in messages]
assert state.keys() == PublicState.__required_keys__
assert hand.keys() == PrivateHand.__required_keys__
assert state["last_play"].keys() == LastPlay.__required_keys__
assert all(player.keys() == PublicPlayer.__required_keys__ for player in state["players"])
assert all(card.keys() == Card.__required_keys__ for card in hand["cards"])
active_player = next(
    player for player in state["players"]
    if player["player_id"] == state["active_player_id"]
)
assert active_player["card_count"] == len(hand["cards"])
assert state["state_version"] == hand["state_version"]
assert (state["round_id"], state["turn_id"]) == (play["round_id"], play["turn_id"])
assert set(play["card_ids"]) <= {card["card_id"] for card in hand["cards"]}

# 用 ASCII 輸出，避免不同 PowerShell 版本的主控台編碼影響結果。
print("Shared preflight OK (3 JSON examples)")
'@ | python -
```

這項檢查涵蓋匯入、常數與文件範例。確認 GUI 依賴時另執行 `DEVELOPMENT.md` 的 Pygame 安裝與匯入檢查。

## 模組及整合驗收

| 執行階段 | 優先驗證 | 通過條件 |
| --- | --- | --- |
| A 網路單元 | 中文 UTF-8 拆在兩次讀取間、同次讀取多筆、16,384 位元組邊界、無效 JSON、超限、EOF 殘段 | 訊息依序還原。錯誤符合協定。超限清理連線。其他連線可繼續。 |
| A 串流與身分 | 重複請求、錯誤欄位、兩個 Client、公私訊息 | 同一操作最多套用一次。拒絕無效請求。每個連線只收到自己的手牌。 |
| B 遊戲核心 | 20 張牌與 2～4 人發牌、牌 ID 不重複、非當前玩家、過期回合、非法牌 ID、Joker、空手質疑、淘汰與勝負 | 使用固定輸入重現結果。非法操作前後狀態一致。質疑及勝負符合確認後規格。 |
| C 介面 | 模擬大廳、回合、翻牌、結算、舊版快照、斷線 | 畫面依 Server 結果更新。等待網路時仍可操作視窗。未輪到或版本未對齊時停用遊戲操作。 |
| 三人整合 | 先在同機以兩個 Client 完成一局，再在兩台電腦以可信任區域網路測試。補測四人局、房主離開及空房回到大廳。 | 能加入、準備、開局、出牌、質疑、結算與再開局。公開狀態一致。翻牌前手牌與出牌內容維持應有權限。 |

測試檔完成後，可依分支執行 `python -m unittest tests.test_protocol tests.test_network -v` 或 `python -m unittest tests.test_deck tests.test_game -v`。整合測試開始前先確認各測試檔已合入。

每次記錄日期、分支、提交、Python 版本、測試指令、實際測試數與結果。連線與 GUI 個案另外記錄玩家人數及環境。
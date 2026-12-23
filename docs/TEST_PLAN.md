# 測試計畫

## 共同前置檢查

從專案根目錄在 VS Code 的 PowerShell 終端機執行。

```powershell
python --version
python -m compileall -q server client common tests
python -m unittest discover -s tests -v
```

最初的共同前置基準預期是 `Ran 0 tests`。Python 3.13 未找到測試時可能回傳結束碼 5，請接著執行下方的前置檢查。各分支測試加入後，記錄實際執行數、失敗項目與結果。A 網路交付基準的預期結果見本頁的 [A 網路模組驗收與四人 Demo](#a-網路模組驗收與四人-demo)。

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
| B 遊戲核心 | 20 張牌與 2～4 人發牌、牌 ID 不重複、非當前玩家、過期回合、非法牌 ID、Joker、安全下莊、最終對決、淘汰與勝負 | 使用固定輸入重現結果。非法操作前後狀態一致。驗證質疑成功、質疑失敗及放棄三條路徑。 |
| C 介面 | 模擬大廳、回合、翻牌、結算、舊版快照、斷線 | 畫面依 Server 結果更新。等待網路時仍可操作視窗。未輪到或版本未對齊時停用遊戲操作。 |
| 三人整合 | 先在同機以兩個 Client 完成一局，再在兩台電腦以可信任區域網路測試。補測四人局、房主離開及空房回到大廳。 | 能加入、準備、開局、出牌、質疑、結算與再開局。公開狀態一致。翻牌前手牌與出牌內容維持應有權限。 |

測試檔完成後，可依分支執行 `python -m unittest tests.test_protocol tests.test_network -v` 或 `python -m unittest tests.test_deck tests.test_game -v`。整合測試開始前先確認各測試檔已合入。

每次記錄日期、分支、提交、Python 版本、測試指令、實際測試數與結果。連線與 GUI 個案另外記錄玩家人數及環境。

第八階段 A 分支執行 `python -m unittest discover -s tests -v --durations 5`，預期 `Ran 46 tests`、`OK`。新增五項仍走真實 TCP，驗證 `give_up` 的核心分派、欄位及正整數限制、請求去重、核心錯誤回覆與同版本公私快照。正式核心的最終對決、免翻牌、重新發牌與結算另記錄。

## 第十一階段　電腦玩家通訊驗收

在 `feature/network` 執行 `python -m unittest tests.test_network_bots -v`，預期 7 項通過。完整探索預期 73 項通過，另重跑 `python -m tests.network_multiprocess`。Bot 測試使用替身透過真實 TCP 驗證請求、拒絕回覆、欄位驗證、同房同版本配對、真人收件、空房回收及停機。正式人機對局與 GUI 另行驗收。

手動測試用 `python -m tests.test_network_bots --serve-demo` 作為 Server，另用 `python -m tests.network_demo client --host 127.0.0.1 --port 1060 --json` 開啟 Client。房主入房後輸入 `send add_bot {}` 或 `send remove_bot {}`，核對同號回覆及新版 `state.players[].is_bot`。使用另一真人連線測 `not_host`，並驗證另一房無推送。這個入口使用測試替身。

## A 網路模組驗收與四人 Demo

基準為 `feature/network@99f6cb0`。以下命令在專案根目錄執行。實際執行結果見 [A 網路模組交付紀錄](PROGRESS.md#a-網路模組交付紀錄)。

### 本機回歸與多程序驗收

```powershell
git status --short --branch
git rev-parse --short HEAD
python --version
python -m compileall -q server client common tests
python -m unittest discover -s tests -v --durations 8
python -m tests.network_multiprocess
```

- 自動化測試預期 `Ran 41 tests`、`OK`。慢速 Client 測試須觸發真實 Socket `TimeoutError`，並驗證正常 Client 收到離線更新且仍能查詢。重跑時可用下方單項指令保留耗時。
- 多程序驗收會列出一個 Server 與四個 Client 的不同 PID。另開第五個 Client 驗證滿房，再驗證正常離開、強制終止一個 Client 程序、重連、同版本公私訊息、格式錯誤隔離與同埠重啟。預期出現 `四人狀態與私人手牌通過，版本 13` 及 `單機多程序 TCP 驗收 OK`。

```powershell
python -m unittest tests.test_network_acceptance.NetworkAcceptanceTests.test_nonreading_client_times_out_and_healthy_client_continues -v --durations 0
ipconfig
$localIp = Read-Host "輸入本機網卡的實際 IPv4"
python -m tests.network_multiprocess --ipv4 $localIp
```

加上 `--ipv4` 後會先跑 `127.0.0.1`，再跑同機網卡 IPv4，預期各有一行 `單機多程序 TCP 驗收 OK`。測試程式先由作業系統分配測試埠，再驗證同埠重啟。此結果記為單機網卡驗收。跨實體電腦須用另一台裝置連入 Server 的 IPv4，另記錄兩台設備的實際結果。[Microsoft `ipconfig` 文件](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/ipconfig)

### 報告主流程

使用 `127.0.0.1`，按以下順序在專案根目錄的 VS Code 終端機操作。Demo 套用 `tests/network_demo.py` 的 `DemoGame`，發牌內容與狀態由測試情境提供。`ready` 可驗證請求、ACK 及新快照，展示快照仍使用固定的準備值。`start` 產生固定測試手牌，`rule` 回傳空規則清單。真正的準備條件、牌權及規則清單待正式 Game 整合。

1. 第一個終端機啟動 Server。等待 `伺服器開始監聽 127.0.0.1:1060`。

   ```powershell
   python -m tests.network_demo server --host 127.0.0.1 --port 1060
   ```

2. 另開四個終端機，各執行一次下列命令。每個視窗應顯示自己的 PID 與 `connected`。

   ```powershell
   python -m tests.network_demo client --host 127.0.0.1 --port 1060
   ```

3. 依 A、B、C、D 的順序在各 Client 的輸入列鍵入 `join A`、`join B`、`join C`、`join D`。每次等到該 Client 收到 `ack` 再操作下一個終端機。全新 Server 上應分別取得 `p1`、`p2`、`p3`、`p4`。四個視窗最後應看到相同的 `state v4 LOBBY` 和各自的空 `hand`。
4. 四個 Client 各輸入一次 `ready`，確認各自收到 ACK。最後在 A 輸入 `start`。從全新 Server 依上述順序執行時，四個 Client 都應顯示 `state v9 PLAYER_TURN`，各自的 `hand.state_version` 都是 `9`，且只出現自己的 `p1-card`、`p2-card`、`p3-card` 或 `p4-card`。
5. 任一 Client 輸入 `rule`，該 Client 應收到同號的 `rule_result`，其中 `items` 為空清單。再選一個 Client 輸入 `leave`，確認先見到 `ack` 再見到 `disconnected`，其餘 Client 看到更新的公開狀態和各自手牌。
6. 在 Server 終端機按 `Ctrl+C`。仍連線的 Client 應收到 `disconnected`，Server 應輸出 `伺服器已停止`。各 Client 輸入 `quit` 關閉終端機內的展示程式。

若要展示滿房和重新加入，另開一輪，在四人都加入且仍位於大廳時開啟第五個 Client。第五個輸入 `join E`，預期取得 `error`，`code` 為 `room_full`。讓一名玩家輸入 `leave`，同一個第五 Client 再送一次 `join E` 就能補位。若要讓原玩家重連，先釋出一個名額，再讓其輸入 `reconnect`，等到 `connected` 後重新 `join`。新連線的 `request_id` 從 `1` 開始，Server 重新分配玩家 ID。異常終止程序及同埠重啟可用多程序驗收指令展示。

### 備用展示

- 正式報告優先用宿舍演練通過的 `127.0.0.1`。若會場 Wi‑Fi 或網卡位址變動，仍沿用這組同機指令。
- 終端機太多時，用一個終端機執行 `python -m tests.network_multiprocess`，展示 PID、四人快照及最終通過結果。
- 事前在 Windows 保存完整驗收輸出與短錄影。若現場 Demo 無法完成，改播預演並明確標為預錄。若整合版 Game／GUI 尚未通過預演，使用命令列版本展示 A 的網路功能。

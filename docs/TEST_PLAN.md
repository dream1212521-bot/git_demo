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

## 第十二階段正式 A＋B 驗收

在專案根目錄執行。原有 A 的 73 項網路與協定回歸使用測試替身，B 的 55 項是核心與牌組測試。新增的 7 項以正式 `Game` 搭配 `TCPServer`、獨立的 `ClientNetwork` 執行回環 TCP。`Random` 種子從 `20261223` 依核心建立順序遞增，包含預設房。每個測試使用自己的暫存戰績檔，由作業系統分配監聽埠。

### Windows PowerShell 自動驗收

```powershell
Set-Location 'C:\code\git_demo'
$py = 'C:\code\venv\Scripts\python.exe'

git status --short --branch
& $py --version
& $py -X utf8 -m compileall -q server client common tests
if ($LASTEXITCODE -ne 0) { throw 'Python 編譯檢查失敗' }

& $py -X utf8 -m unittest tests.test_protocol tests.test_network tests.test_network_acceptance tests.test_network_bots tests.test_network_dispatch tests.test_network_room_lifecycle tests.test_network_rooms -v
if ($LASTEXITCODE -ne 0) { throw 'A 網路回歸失敗' }

& $py -X utf8 -m unittest tests.test_deck tests.test_game -v
if ($LASTEXITCODE -ne 0) { throw 'B 核心回歸失敗' }

& $py -X utf8 -m unittest tests.test_ab_integration -v --durations 0
if ($LASTEXITCODE -ne 0) { throw '正式 Game TCP 驗收失敗' }

& $py -X utf8 -m unittest discover -s tests -v --durations 8
if ($LASTEXITCODE -ne 0) { throw '全套驗收失敗' }

& $py -X utf8 -m tests.network_multiprocess
if ($LASTEXITCODE -ne 0) { throw '四個獨立 Client 程序的 Demo 驗收失敗' }
```

依序預期 73、55、7、135 項通過，最後顯示 `單機多程序 TCP 驗收 OK`。最後一條使用 A 的 Demo 測試核心。實測記錄見 [第十二階段進度](PROGRESS.md#第十二階段正式-ab-整合)。

| 正式 TCP 測試 | 驗證內容 |
| --- | --- |
| `test_two_humans_complete_match_and_restart` | 兩位真人完整對局，拒絕未準備及非房主開局，確認質疑成功與失敗、翻牌版本、完整結算、私人戰績及再開局。 |
| `test_three_humans_prepare_and_sync` | 三位真人準備、開局、公私快照同步及 15 張不重複手牌。 |
| `test_four_humans_fill_room_and_sync` | 四位真人準備、開局、20 張不重複手牌，拒絕超過四席及對局中加入。 |
| `test_invalid_moves_and_give_up_do_not_reveal_cards` | 拒絕無上一手的質疑、越權、過期、空清單、他人手牌、重複牌與超張數。最終對決拒絕跟牌，放棄時結算且沒有翻牌。 |
| `test_bots_auto_play_full_match_with_versioned_private_hand` | 一位真人與兩位 Bot 完整對局，驗證增減、Bot 準備、連續版本、真人私牌、戰績、回大廳與回收。 |
| `test_two_live_rooms_isolate_events_and_share_persisted_totals` | 兩個同時進行的編號房各自結算，驗證玩家、手牌與事件隔離、共用總計、私人戰績及暫存檔內容，兩房清空後均回收。 |
| `test_host_transfer_disconnect_redeal_and_finish` | 房主主動離開交接，上一手出牌者斷線後免罰重發，再斷線後結算，離線者列入統計且空房可回收。 |

### 正式 Game 手動演練

伺服器終端機在專案根目錄執行。以下每次演練使用獨立戰績檔。

```powershell
Set-Location 'C:\code\git_demo'
$py = 'C:\code\venv\Scripts\python.exe'
$stats = Join-Path $env:TEMP ("git_demo_phase12_" + [guid]::NewGuid().ToString() + ".json")
& $py -X utf8 -m server.server --host 127.0.0.1 --port 1060 --stats-path $stats
```

再開兩個 PowerShell 終端機，各自執行下列命令。收到 `connected` 後再輸入遊戲指令。`--json` 可顯示完整回合及手牌欄位。

```powershell
Set-Location 'C:\code\git_demo'
& 'C:\code\venv\Scripts\python.exe' -X utf8 -m tests.network_demo client --host 127.0.0.1 --port 1060 --json
```

1. 房主輸入 `send join {"name":"甲","room_id":""}`，從 `ack.payload.room_id` 取得房號。另一視窗輸入 `send join {"name":"乙","room_id":"0000"}`，將 `0000` 換成實際房號，保留前導零。兩邊確認收到相同大廳 `state`，各自的 `hand.cards` 為空。
2. 房主先送 `start`，應回 `not_ready`。乙送 `start`，應回 `not_host`。乙輸入 `ready` 後由甲輸入 `start`。從 `state.active_player_id` 和各自的加入 ACK 判斷輪到誰，並比對 `state` 與 `hand` 版本。
3. 當前玩家輸入 `send play {"round_id":1,"turn_id":1,"card_ids":["A-1"]}`。每次都用最新 `state` 的實際輪次與行動 ID，並從自己的 `hand.cards` 複製 1～3 個實際牌 ID。先用 `["不存在的牌"]` 驗證 `invalid_cards`，再合法出牌。兩邊此時只應看到 `last_play` 的玩家 ID 和張數。
4. 下一位依最新快照輸入 `send challenge {"round_id":1,"turn_id":2}`。確認指定的牌只在 `reveal.cards` 亮出，兩邊依序收到同版本的 `reveal → state → hand`，結算時再收到 `game_over`。可逐輪重複出一張牌及質疑，直到 `GAME_OVER`。
5. 要單獨演練放棄，開一場兩人局。首位打三張，下一位跟一張，首位再打完兩張，留下唯一持牌者。該玩家依最新輪次與行動編號輸入 `send give_up {"round_id":1,"turn_id":4}`。預期收到 ACK 與同版本的 `state → hand`。依風險判定，可能重發或結算。這個操作不送 `reveal`。
6. 兩邊各輸入 `send stats_query {}` 查個人戰績，甲輸入 `send return_lobby {}`，乙再次 `ready`，甲再次 `start`。兩人確認輪次及行動編號向前遞增。各房用完可輸入 `leave`，收到 ACK 及斷線後輸入 `quit`。
7. 人機演練另開編號房。房主輸入 `send add_bot {}` 後直接 `start`。核對人機 `is_bot` 與 `ready`，由真人依最新可操作版本出牌或質疑，直到結算。單次真人請求可能連續收到數個公私快照版本。
8. 多房演練再開另一個終端機以空房號建房。確認前一房行動只更新前一房。可在第一房的 `quit` 或關閉視窗觸發對局中斷線，並由另一 Client 觀察房主轉移或結算。最後一位真人離開後，用新連線試加入舊房號，預期 `room_not_found`。

最後在 Server 終端機按 `Ctrl+C`，需要檢視暫存戰績時，在同一終端機執行 `Get-Content $stats -Encoding utf8`。正式展示如需使用預設本機戰績檔，啟動時省略 `--stats-path $stats`。

## 第十三階段正式 GUI 驗收

原有 135 項沿用第十二階段測試。新增 7 項由 Pygame GUI 綁定 A 的 `ClientNetwork`，以回環 TCP 連上 B 的正式 Game，另新增 3 項字型相容性回歸測試，共計 10 項 GUI 測試。測試使用固定種子、系統分配的埠與每項獨立的暫存戰績檔。無頭測試會實際繪製 Pygame 畫面，並加速翻牌動畫時鐘。另以實際 Linux 視窗驗收兩個獨立 GUI 程序。第十三階段 Windows 與跨電腦結果請分開記錄。

### Windows PowerShell 驗收指令

```powershell
Set-Location 'C:\code\git_demo'
$py = 'C:\code\venv\Scripts\python.exe'
& $py --version
& $py -c "import pygame; assert pygame.version.ver == '2.6.1'; print(pygame.version.ver)"
if ($LASTEXITCODE -ne 0) { throw '請先以 requirements.txt 安裝 Pygame 2.6.1' }

& $py -X utf8 -m compileall -q server client common tests
if ($LASTEXITCODE -ne 0) { throw '編譯失敗' }

$oldVideo = $env:SDL_VIDEODRIVER
$oldAudio = $env:SDL_AUDIODRIVER
try {
    $env:SDL_VIDEODRIVER = 'dummy'
    $env:SDL_AUDIODRIVER = 'dummy'
    & $py -X utf8 -m unittest tests.test_gui_integration -v --durations 0
    if ($LASTEXITCODE -ne 0) { throw 'GUI 無頭驗收失敗' }
    & $py -X utf8 -m unittest discover -s tests -v --durations 8
    if ($LASTEXITCODE -ne 0) { throw '完整 unittest 失敗' }
}
finally {
    $env:SDL_VIDEODRIVER = $oldVideo
    $env:SDL_AUDIODRIVER = $oldAudio
}

& $py -X utf8 -m tests.network_multiprocess
if ($LASTEXITCODE -ne 0) { throw '四 Client 多程序 TCP 驗收失敗' }
git diff --check
git diff --cached --check
git status --short --branch
```

預期 GUI 套件 `Ran 10 tests`、完整套件 `Ran 145 tests`，兩次均為 `OK` 且沒有跳過。多程序測試預期顯示四個 Client 的 PID 及 `單機多程序 TCP 驗收 OK`，該項使用第十二階段的 A 網路 Demo。

| 新增測試 | 驗收範圍 |
| --- | --- |
| `test_lobby_form_rules_ready_bots_room_isolation_and_rejoin` | 暱稱、非預設埠、房號與前導零、錯誤房號的同號回覆、準備及取消、Bot 增減、規則問答、不同房、房主轉移及重新加入。 |
| `test_four_gui_humans_start_and_receive_twenty_distinct_cards` | 四位真人加入、準備及開局。同房公開狀態相同，四人各有五張不同的牌。 |
| `test_two_gui_humans_finish_show_stats_and_restart` | 兩位真人操作 GUI 完成對局，越權出牌顯示錯誤，覆蓋牌面、翻牌、結算、本人戰績、返回大廳及重新開局。 |
| `test_final_duel_give_up_updates_risk_without_reveal` | 最終對決切換操作，放棄質疑只從公開快照更新風險和結算，畫面不翻牌。 |
| `test_bot_batch_applies_every_version_and_settlement` | 真人與兩位 Bot 整局，逐一比較收到及呈現的公私快照、翻牌、Bot 回合及結算。 |
| `test_disconnect_processed_while_reveal_animation_is_still_active` | 尚在播放翻牌時關閉 Server，GUI 即時回到主選單並清除待播推送、動作與版本。 |
| `test_ack_cannot_unlock_old_or_unpaired_snapshot` | 在 GUI 收件邊界控制時間，驗證錯號 ACK、ACK 之前的舊版本及缺私人快照皆無法解鎖。 |

### 正式 Server 與 GUI 手動驗收

正式 Server 使用暫存戰績檔演練。正式展示需要預設戰績時可省略 `--stats-path $stats`。

```powershell
Set-Location 'C:\code\git_demo'
$py = 'C:\code\venv\Scripts\python.exe'
$stats = Join-Path $env:TEMP ("git_demo_phase13_" + [guid]::NewGuid().ToString() + ".json")
& $py -X utf8 -m server.server --host 127.0.0.1 --port 1060 --stats-path $stats
```

另外開 2～4 個 PowerShell 視窗，每個各執行一次。

```powershell
Set-Location 'C:\code\git_demo'
& 'C:\code\venv\Scripts\python.exe' -X utf8 -m client.client 127.0.0.1 1060
```

| 操作 | 預期結果與截圖重點 |
| --- | --- |
| 兩個視窗輸入不同暱稱。甲建立房間，乙輸入甲畫面顯示的四碼房號加入。 | 擷取兩個大廳及編號，核對相同房號、不同「你」標記、同一位房主及正確 IP 和埠。可先輸入未使用房號驗證拒絕，在原視窗重試。 |
| 乙準備、取消、再次準備。甲分別新增及移除 Bot。 | 乙的準備狀態同步，甲的開局按鈕隨之切換。Bot 座位有標記，滿四位後不能再加，房主無須按準備。擷取準備完成的大廳。 |
| 甲開局。動作玩家選 1～3 張牌出牌，下一位質疑。 | 並排擷取兩位玩家的不同手牌、相同輪次和桌況。上一手只顯示牌背及張數，質疑後擷取翻牌內容、受罰玩家與風險。 |
| 另開兩人局演練放棄。首位出三張，次位跟一張，首位再出完兩張。次位點「放棄質疑」。 | 跟牌按鈕切換為放棄質疑，其餘牌面維持覆蓋。擷取更新的風險和新輪，或淘汰與結算。 |
| 每輪出牌後質疑直到結算。查「我的戰績」，由房主帶回大廳。非房主再次準備後開局。 | 擷取贏家、各玩家的單場計數及本人的累計戰績。重開後手牌、風險與畫面輪次重設。 |
| 房主單獨建房，加入兩位 Bot 並開始。真人出牌，Bot 自動行動。 | 連續出牌、質疑與翻牌依序呈現，最後顯示正確結算。期間仍能按退出房間或關閉視窗，擷取數個連續狀態。 |
| 兩個編號房並行。各房出牌或回大廳，讓其中一房的房主主動離房或關閉視窗。重開 Client 並試舊房號。 | 另一房的桌況不變。確認房主交接、離線淘汰或結算，最後一位真人離開後原編號房回收。Server 停止時，仍連線的視窗回主選單並顯示原因。 |

每次記錄 Python、Pygame、房號、人數、測試結果與異常發生的步驟。自動化畫面與實際視窗截圖分別標示。

## 第十四階段跨實體電腦 LAN 驗收計畫

1. 準備至少兩台同一可信任區域網路下的實體電腦。A 作為 Server，B 作為遠端 GUI Client。記下各設備、Python、Pygame、實際 A 的 IPv4 與測試埠。執行 `ipconfig` 確認網卡位址。 [Windows ipconfig](https://learn.microsoft.com/zh-tw/windows-server/administration/windows-commands/ipconfig)
2. A 在專案根目錄執行下列指令。B 使用 A 的區網 IPv4 與同一埠連線。成功建立 TCP 後，兩台可各開一個 GUI，均填寫 A 的區網 IPv4。 [PowerShell Test-NetConnection](https://learn.microsoft.com/powershell/module/nettcpip/test-netconnection)

   ```powershell
   # A 的 Server 終端機
   Set-Location 'C:\code\git_demo'
   $py = 'C:\code\venv\Scripts\python.exe'
   $stats = Join-Path $env:TEMP ("git_demo_phase14_" + [guid]::NewGuid().ToString() + ".json")
   & $py -X utf8 -m server.server --host 0.0.0.0 --port 1060 --stats-path $stats
   ```

   ```powershell
   # B 的 GUI 終端機，A 的另一個終端機也可同樣啟動 GUI
   Set-Location 'C:\code\git_demo'
   $serverIp = Read-Host '輸入 A 電腦的區網 IPv4'
   Test-NetConnection -ComputerName $serverIp -Port 1060
   & 'C:\code\venv\Scripts\python.exe' -X utf8 -m client.client $serverIp 1060
   ```

3. 第一輪以兩台電腦的真人完成一局。第二輪補到 3～4 席並混用 Bot，驗證所有 Client 的公私快照與結算。另開第二房，驗證兩房並行與戰績查詢。
4. 依序演練關閉遠端 Client、暫時中斷遠端網路、重連與 Server 重啟。記下照常運作的房間、房主交接、離線淘汰、舊房號回收及 UI 訊息。
5. 每個案例記錄設備、時間、房號、可重現步驟、預期與實際結果。連線若失敗，記錄 TCP 探測及 Server 監聽資訊，再判斷網路是否允許裝置間連線。以取得兩台電腦的結果及截圖作為第十四階段驗收完成條件。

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

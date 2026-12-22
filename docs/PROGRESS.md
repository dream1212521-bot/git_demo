# 開發進度與跨電腦交接

## 第十一階段　電腦玩家網路通訊

- 遠端基準為 A `74f0694`、B `fccd8d0`、C `66e8549`、`main` `6024b99`。A 驗證 `add_bot`、`remove_bot` 的空 payload 與真人連線綁定，並將規則交給同房 Game。新增公開 `is_bot` 布林欄位，保留舊版快照相容性。
- 雲端 Linux、Python 3.13.5。修改前 66 項通過（19.371 秒），新增 7 項通過（4.393 秒），完整 73 項通過（24.241 秒）。編譯檢查及 `git diff --check` 通過。四人單機多程序 TCP 通過（2.940 秒）。
- 獨立 Server 與三個 CLI 透過 TCP 驗證兩房、Bot 座位增減、拒絕回覆、公私版本、最後真人離開及停機，耗時 2.340 秒，使用測試替身。另以暫存 B 原始碼搭配 A 共用型別跑 B 自身測試，55 項通過（0.103 秒），未接 TCP。
- 正式整合已決定先採 B 的 `auto_bots=True` 同步推進，A 的延遲排程另訂。第十一階段 Windows 複驗、正式 Game 與 GUI 整合，以及跨實體電腦 LAN 仍待驗收。
- Windows 本機完整 73 項自動化測試全數通過，耗時 36.916 秒。
- 單機四 Client 多程序 TCP 驗收通過，確認公開狀態與私人手牌分派正常。
- 使用一個 Server 與三個獨立 CLI Client 完成人機增減、操作權限、四人上限、多房間隔離、版本同步、私人手牌及含人機房間回收驗收。
- 本階段使用測試替身驗證網路通訊功能，正式 Game、GUI 整合及跨實體電腦 LAN 仍待驗收。

## 第十階段　多房間隔離與生命週期

- 遠端開發基準為 A `2b60a72`。B `ebb5556` 已將四個核心檔案由 `serve/` 移至 `server/`。C 仍為 `66e8549`，`main` 仍為 `6024b99`。本階段使用替身核心驗收。
- 編號房最後一位真人解除綁定後回收房間。房號可循環重用，與房間實例分開識別。保留原有的房間分派，發布前檢查來源實例仍在冊。房號滿時回 `room_limit`。共用預設房繼續服務舊版 Client。
- 雲端 Linux、Python 3.13.5。修改前 57 項通過（15.699 秒），新增 9 項通過（3.741 秒），完整 66 項通過（20.199 秒）。編譯檢查與四人單機多程序 TCP 驗收通過，四人驗收耗時 2.682 秒。
- 雲端一個 Server 與四個獨立 CLI 實測通過（1.983 秒），涵蓋兩房同版公私事件、質疑與結算分流、放棄質疑、空房回收及停機。
- 使用者回報 Windows 本機 66 項測試、四人單機多程序 TCP 均通過，多房隔離、私牌隔離與空房回收亦通過手動驗收。第十階段已推送至 `74f0694`。正式 Game 多房串接、正式 GUI、跨實體電腦 LAN 仍待驗收。

## 第九階段　四位數房號與入房

- A 分支基準為 `8c7c077`。界定空字串建房、ASCII 四位字串加入指定房間，以及省略房號進共用預設房。房號與玩家 ID 由同一遊戲執行緒管理。測試使用替身核心。
- 已唯讀核對 B `6333d73`、C `66e8549`、`main` `6024b99`，並檢查 C 的 Drive 展示版。展示版已有房號畫面與電腦玩家，但是使用平面 JSON、`welcome` 及另一套核心，和 GitHub 的 A／B 介面仍須聯調。[C 的展示版](https://drive.google.com/drive/folders/1szbcMucI7ehPrjoAEqp1d8SIpO0sKsjN)
- Windows、Python 3.13.6 在第八階段的 46 項測試通過（23.072 秒），四人單機多程序 TCP 通過。本次雲端 Linux、Python 3.13.5 的原版 46 項通過（11.474 秒），新增 11 項通過（4.309 秒），完整 57 項通過（最後一輪 16.001 秒），編譯檢查通過。
- 雲端獨立 CLI 實測 `0000` 建房、查無房號後重試加入、`0001` 建房及 Server 關閉通過（0.963 秒）。既有四人單機多程序 TCP 驗收也通過（3.008 秒）。本機重跑可使用 `python -m unittest tests.test_network_rooms -v`、`python -m unittest discover -s tests -v` 和 `python -m tests.network_multiprocess`。
- 使用者回報 Windows、Python 3.13.6 的 57 項測試全數通過（27.781 秒），四人單機多程序 TCP 通過，`git diff --check` 無錯誤。手動驗收中 A 建立 `0000` 並取得 `p1`，B 加入 `9999` 收到 `room_not_found` 後重試加入 `0000` 取得 `p2`，C 建立 `0001` 並取得 `p1`。A 重複建房收到 `already_joined`。第九階段已推送至 `2b60a72`。

## 第八階段　放棄質疑與新版規則

- 基準為 A `e5c7edb`。唯讀核對 B `6333d73`、C `66e8549` 與 `main` `6024b99`。A 開放 `give_up` 並沿用既有欄位驗證、回覆和公私訊息分派。
- 雲端 Linux、Python 3.13.5。原版 41 項通過（10.213 秒），修改後 46 項通過（11.641 秒），慢速 Client 個案 3.212 秒。編譯檢查通過。`127.0.0.1` 與 `172.26.91.237` 各完成一輪單機多程序 TCP 驗收。
- B 分支獨立執行缺少共用套件。暫存匯出將其 `serve/` 模組放在 A 的 `server/` 後，B 核心 44 項通過（0.026 秒）。另以正式 Game 跑 3 項暫存 TCP 測試，全數通過（1.865 秒），涵蓋放棄後不翻牌的重發與結算，以及上一手出牌者斷線後免罰重發。
- 第九階段採用 B 現行的免罰重發規則。Windows 46 項複驗已通過（23.072 秒）。B 的路徑修正已推送至 `ebb5556`，正式 A＋B 多房串接、GUI 整合及跨實體電腦 LAN 仍待驗收。

## A 網路模組交付紀錄

2026-12-18 更新。A 的交付分支為 `feature/network`，程式基準為 `99f6cb0`。宿舍端回報本機與遠端提交差異為 `0 0`、工作區乾淨。GitHub 分支提交已核對。A 的網路模組可交付 B、C 開始串接。[交付基準](https://github.com/dream1212521-bot/git_demo/commit/99f6cb083f17e904ea31e6f51073453efb92bef9)

### 第一至第六階段 Windows 實測

下表為組員 A 的本機回報。階段提交是對應功能的 GitHub 基準，學校的第五階段失敗另列為 WIP 測試紀錄。

| 階段 | 提交 | 環境 | 實際結果 |
| --- | --- | --- | --- |
| 一、JSON 通訊協定 | [`33af9af`](https://github.com/dream1212521-bot/git_demo/commit/33af9af) | 宿舍 Windows、Python 3.13.6 | 單獨測試與完整探索各 14 項通過，各耗時 0.004 秒。 |
| 二、TCP 基礎收發 | [`cd9c2ac`](https://github.com/dream1212521-bot/git_demo/commit/cd9c2ac) | 學校 Windows、Python 3.13.7 | 10 項網路測試通過，124.702 秒。完整 24 項通過，124.521 秒。兩個 Client 收到各自的 `rule_result`，Server 正常停止。 |
| 三、玩家身分與遊戲請求分派 | [`68a49b2`](https://github.com/dream1212521-bot/git_demo/commit/68a49b2) | 學校 Windows、Python 3.13.7 | 完整 29 項通過，14.138 秒。 |
| 四、公私訊息分派 | [`449ebb9`](https://github.com/dream1212521-bot/git_demo/commit/449ebb9) | 學校 Windows、Python 3.13.7 | 完整 35 項通過，16.354 秒。 |
| 五、網路穩定性驗收 | [`44c69fb`](https://github.com/dream1212521-bot/git_demo/commit/44c69fb) | 宿舍 Windows、Python 3.13.6 | 編譯檢查通過。完整 41 項通過，21.777 秒。慢速 Client 單項耗時 3.525 秒，連跑 10 次均通過。 |
| 六、單機多程序 TCP | [`99f6cb0`](https://github.com/dream1212521-bot/git_demo/commit/99f6cb0) | 宿舍 Windows、Python 3.13.6，`C:\code\git_demo` | 原有 41 項通過，慢速 Client 連跑 10 次通過。`127.0.0.1` 與本機網卡 `10.5.6.21` 均通過單機多程序驗收。四個獨立 Client 展示了身分綁定、準備與開始請求、同版本公私訊息、離開、重連、規則查詢及 Server 停止通知。 |

第五階段的學校 WIP 版在 Windows、Python 3.13.7 跑了 41 項，耗時 28.369 秒，有 1 項 `_queue.Empty`。失敗的慢速 Client 測試等候離線快照逾時。其後八批寫入版在學校也曾失敗，完整輸出與根因未確認。宿舍結果證實該環境可通過，根因仍待學校端證據。

### 第七階段雲端複驗

2026-12-18，以 `99f6cb0` 的乾淨匯出內容，在雲端 Linux、Python 3.13.5 執行。

- `python3.13 -m compileall -q server client common tests` 通過。
- `python3.13 -m unittest discover -s tests -b --durations 5` 共 41 項通過，耗時 10.035 秒。慢速 Client 個案耗時 3.218 秒。
- `python3.13 -m tests.network_multiprocess --ipv4 172.26.91.244` 在同一台雲端電腦對 `127.0.0.1` 和網卡 IPv4 各跑一輪，兩輪皆印出 `單機多程序 TCP 驗收 OK`。

### 範圍與待驗收

- Windows 與雲端的非 loopback 都是同一台主機上的 Server 與 Client 程序。跨實體電腦 LAN 未驗收。
- 第六階段使用 `tests/network_demo.py` 的 `DemoGame`。它沿用 `ScriptedGame` 的固定快照、測試牌與空規則清單，並補上滿房等測試回覆。準備、開始與查詢結果證明 TCP 請求及事件流可用。正式遊戲規則及畫面操作待 Game 和 GUI 整合驗收。
- 協定使用明文 TCP，適用可信任的區域網路。Server 使用單一寫入執行緒，慢速收件者可能延後其他人的寫入，單次 `sendall()` 的 Socket 逾時為 3 秒。測試確認逾時後正常 Client 可繼續收發。

### 交付確認

- [x] 網路程式基準及第一至第六階段結果已記錄。
- [x] B 的 Game 與 C 的 GUI 介面、責任邊界和驗收項目已整理。[交接指南](DEVELOPMENT.md#a-網路模組交接)
- [x] 單機四人 TCP 驗收、Demo 與備用操作已整理。[測試計畫](TEST_PLAN.md#a-網路模組驗收與四人-demo)
- [ ] 以正式 Game 驗證遊戲規則、`GameResult` 與公私訊息，再以正式 GUI 驗證連線、畫面更新及重連。
- [ ] 在兩台實體電腦間另做 LAN 驗收，有新紀錄時補上學校慢速 Client 個案的根因。

## 共同前置歷史紀錄

2026-12-13 更新。A 負責網路通訊及伺服器，使用 `feature/network`。

### 宿舍電腦回報

- 專案位於 `C:\code\git_demo`。本次開始時分支為 `main`、最新提交為 `7c311cd`，與本機的 `origin/main` 差異為 `0 0`，工作區乾淨。
- Python 3.13.6 已通過 `common/constants.py` 與 `common/protocol.py` 語法檢查。常數檢查曾輸出 `1060 20`。12 月 10 日的六個共用檔案已同步。

### 已查證與本次交付

- GitHub 的 `main` 在查閱時指向 `7c311cd`。三個功能分支各有自己的提交，同步時保留分支歷史並合併 `origin/main`。[GitHub 提交](https://github.com/dream1212521-bot/git_demo/commit/7c311cd6d4269fbcac45e33542710cd3fdf08deb) · [GitHub 分支](https://github.com/dream1212521-bot/git_demo/branches)
- 規格、協定與型別的牌組、玩家數、出牌張數、回合 ID、公開快照與私人手牌已核對。空房重置、空手牌、斷線、快照順序與統計範圍待全組確認，見 `DEVELOPMENT.md`。
- 提供 `DEVELOPMENT.md`、`TEST_PLAN.md`、`requirements.txt`、四個套件初始化檔與本進度更新，供組員手動貼上。
- 雲端 Linux Python 3.13.5 已通過編譯、套件匯入、共用常數及三筆 JSON 範例的對照檢查。`unittest` 探索到 0 個測試，結束碼為 5。
- 雲端已安裝 Pygame 2.6.1 並以 SDL 虛擬顯示建立測試畫面，也成功下載 Windows x64 CPython 3.13 wheel。宿舍 Windows 上新增檔案的檢查與 GUI 安裝結果待組員補記。TCP 和整局遊戲測試待各模組完成。

### 接續順序

1. 在宿舍 VS Code 手動貼上本次檔案，完成 `TEST_PLAN.md` 的共同前置檢查。
2. 全組確認 `DEVELOPMENT.md` 列出的規則與介面問題。若要調整共用介面，先更新對應規格，再把新基準交給各分支。
3. 手動提交並推送共同基準。各負責人將 `origin/main` 合併到自己的 feature 分支，驗證後推送。
4. A 轉到「01｜TCP 網路通訊開發」對話。接續時提供 `feature/network` 的實際提交與檢查結果。

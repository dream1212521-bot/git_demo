# 開發進度與跨電腦交接

## 最終版本整合與驗收

- 2026/12/23，完成 `main` 與 `integration/final` 的正式合併準備。
- 保留 A、B、C 各組員的開發及提交歷史。
- GUI 合併衝突採用已完成 Windows 驗收的正式整合版本，保留字型相容性修正。
- 合併候選版本完整 145 項自動化測試全數通過，耗時 56.837 秒。
- 四 Client 單機多程序 TCP 驗收通過。
- 本機回環位址與實體網卡 IPv4 的四 Client 多程序 TCP 測試皆通過。
- 正式 GUI 真人對局、人機對局、私人手牌隔離、多房間及房間生命週期均已完成 Windows 手動驗收。
- 跨實體電腦 LAN 驗收留待 2026/12/24 教室現場進行。

## 第十三階段正式 ABC GUI 整合

### 已查證的來源與檔案

| 項目 | 2026/12/23 查核結果 |
| --- | --- |
| A `feature/network` | [`a77a982`](https://github.com/dream1212521-bot/git_demo/commit/a77a98250a1c7e01c8412666e8a2c3d5c3d48fe2) 已合入當時的 `main`。第十二階段的 A 網路來源仍是 [`15dcf83`](https://github.com/dream1212521-bot/git_demo/commit/15dcf830fc6007fd2f3daf946440511b14752ae3)。 |
| B `feature/game` | [`fccd8d0`](https://github.com/dream1212521-bot/git_demo/commit/fccd8d0cb7891fa7928bd614159867f44919e230)，原樣匯入已記在 [`3022487`](https://github.com/dream1212521-bot/git_demo/commit/3022487ce66f7f76e2ac610f2289a4ed03ca6f4d)。 |
| C `feature/gui` | [`a5deb8d`](https://github.com/dream1212521-bot/git_demo/commit/a5deb8d755e0a353206494d05536b65b821d4e7a)，兩個 GUI 檔首次加入於 [`36738ac`](https://github.com/dream1212521-bot/git_demo/commit/36738ac23c418d479251eba5577ce986d08f4dfe)，第十三階段從最新檔案樹匯入。 |
| `main` | 最新為 [`d06e935`](https://github.com/dream1212521-bot/git_demo/commit/d06e935309faddb73ba08ab05b140f030be939d0)，包含原先回報的 [`8192e72`](https://github.com/dream1212521-bot/git_demo/commit/8192e727ba5ba26812f12fb7dc7b8b17d6f77739)。 |
| `integration/final` | [`6f9681f`](https://github.com/dream1212521-bot/git_demo/commit/6f9681f0782ffa88d899851d6bedc768d3a18171)，本階段固定基準。 |

最新 `main` 與整合基準的檔案樹相差 11 檔。兩個 GUI 檔與 C 最新來源的 Git blob 相同。`example.py` 差異為歷史測試註解，其餘差異為第十二階段的正式 Server、整合測試及六份文件。整合工作樹選擇性匯入 C 的兩檔，正式 Server、網路層、遊戲核心及原有 135 項測試沿用基準。C 最新提交的 Git 作者為 `Nokto10`，兩份原樣檔案與整合版分開交付。

| 檔案 | 第十三階段變更 |
| --- | --- |
| `client/client.py` | 由 C 匯入。接收同號回覆、按序保留 Bot 批次與公私快照、處理動畫中的控制回覆、移除房主自動準備、顯示放棄後的風險、核對連線端點。 |
| `client/ui.py` | 由 C 匯入。依正式條件啟用開局、使用實際 IP 與埠、同步輸入狀態、呈現最終對決及結算。沿用 C 版面與素材缺省畫法。 |
| `tests/test_gui_integration.py` | 新增 7 項 Pygame 測試。 |
| `README.md`、`docs/PROTOCOL.md`、`docs/DEVELOPMENT.md`、`docs/PROJECT_SPEC.md`、`docs/TEST_PLAN.md`、`docs/PROGRESS.md` | 更新正式用法、版本與畫面規格、實測範圍及 LAN 計畫。 |

### 雲端實測

環境為 Linux x86-64、Python 3.12.14、Pygame 2.6.1、SDL 2.28.4。正式自動化與視窗演練皆指定暫存戰績檔。

| 檢查 | 實際結果 | 耗時 |
| --- | --- | --- |
| Python 編譯與 Git 差異檢查 | 通過 | — |
| 原有第十二階段回歸 | 135/135 通過 | 31.592 秒 |
| Pygame 無頭整合 | 7/7 通過 | 8.023 秒 |
| 完整 unittest | 142/142 通過，沒有跳過 | 40.173 秒 |
| A 的 Demo 單機多程序 TCP | 一輪通過，含四個獨立 Client 程序 | 2.659 秒 |
| 實際 Linux X11 視窗 | 一個正式 Server、兩個獨立 Pygame 程序完成操作抽驗 | — |

實際視窗確認兩位真人建房與入房、非房主準備、房主開局、各自手牌、蓋牌、質疑翻牌、風險、對局中離房結算、本人戰績、返回大廳，以及一位真人與一位 Bot 開局後的 Bot 自動質疑。完整真人局、四真人同步、人機完整對局、放棄質疑與多版本逐項檢查由無頭測試驗收。Windows 本機 GUI 驗收已完成，跨實體電腦 LAN 仍待第十四階段驗收。[GUI 操作及驗收步驟](TEST_PLAN.md#第十三階段正式-gui-驗收) · [第十四階段 LAN 計畫](TEST_PLAN.md#第十四階段跨實體電腦-lan-驗收計畫)

### Windows 字型相容性修正

- Windows Python 3.13.6、Pygame 2.6.1 初次執行完整 142 項測試時，7 項 GUI 測試因 Pygame 系統字型搜尋發生 TypeError 而失敗。
- 修正 `client/ui.py` 的字型載入機制，Windows 優先直接載入可用中文字型，並加入跨平台字型備援，不修改 Windows 登錄檔或 Pygame 套件。
- 新增 3 項字型相容性回歸測試，原有 142 項測試完整保留。
- 雲端修正後完整 145 項測試全數通過，耗時 38.887 秒。

### Windows 本機驗收結果

- 2026/12/23，Windows、Python 3.13.6、Pygame 2.6.1。
- 完整 145 項自動化測試全數通過，耗時 56.080 秒。
- 四 Client 單機多程序 TCP 驗收通過。
- 正式 GUI 繁體中文、中文暱稱及遊戲畫面顯示正常。
- 真人完整對局、人機混合對局、準備與開局、出牌、質疑、翻牌、結算、戰績及再次開局均通過手動驗收。
- 離房、斷線、房主轉移、含 Bot 房間回收及多房間隔離驗收通過。
- 第十三階段 A＋B＋C 正式 GUI 整合及 Windows 本機驗收完成。跨實體電腦 LAN 留待第十四階段驗收。

## 第十二階段正式 A＋B 整合

### 已查證的分支與來源

2026/12/23 查核 GitHub 分支及共同規格。雲端獨立工作樹使用本機 `integration/final`，以 A 的完整專案為基準。

| 分支 | 查核結果 |
| --- | --- |
| A `feature/network` | [`15dcf83`](https://github.com/dream1212521-bot/git_demo/commit/15dcf830fc6007fd2f3daf946440511b14752ae3)，完整專案及共同規格。 |
| B `feature/game` | [`fccd8d0`](https://github.com/dream1212521-bot/git_demo/commit/fccd8d0cb7891fa7928bd614159867f44919e230)，八個檔案，包含此次匯入的七檔與 B 的 `example.py`。從 A 比對到 B 的檔案樹會列出 37 個刪除項目。 |
| C `feature/gui` | [`36738ac`](https://github.com/dream1212521-bot/git_demo/commit/36738ac23c418d479251eba5577ce986d08f4dfe)，包含 `client/client.py`、`client/ui.py` 及 `example.py`。 |
| `main` | [`6024b99`](https://github.com/dream1212521-bot/git_demo/commit/6024b998d0bd88c46ab74953bea7e1599bd393b4)，歷史中可見核心檔案曾加入及刪除。 |

A、B 的共同祖先為 [`58fcf5f`](https://github.com/dream1212521-bot/git_demo/commit/58fcf5f8fea009f74358cf1fa689643f46b4395c)。下列七檔全數從 B 的 [`fccd8d0` 檔案樹](https://github.com/dream1212521-bot/git_demo/tree/fccd8d0cb7891fa7928bd614159867f44919e230) 原樣匯入。Git 記錄中的作者為 `Nokto10`。

| 匯入檔案 | B 分支上該路徑的最後提交 |
| --- | --- |
| `server/game.py`、`server/player.py`、`server/statistics.py` | [`0e48161`](https://github.com/dream1212521-bot/git_demo/commit/0e48161075156c6472afd04ec289d170a0bfac53) |
| `server/deck.py` | [`ebb5556`](https://github.com/dream1212521-bot/git_demo/commit/ebb5556d5733c615b5f243e6938d08f2a1f1a097)，由 `serve/` 移到 `server/`。 |
| `data/rules.json` | [`0cbf1fe`](https://github.com/dream1212521-bot/git_demo/commit/0cbf1fe77829b3f5c303e7d8d6a0f6d33cf3a84a) |
| `tests/test_deck.py` | [`6333d73`](https://github.com/dream1212521-bot/git_demo/commit/6333d7366e599732d05b7a009a9b4cda03e7f8de) |
| `tests/test_game.py` | [`fccd8d0`](https://github.com/dream1212521-bot/git_demo/commit/fccd8d0cb7891fa7928bd614159867f44919e230) |

整合變更集中在 `server/server.py` 的正式 CLI 及 `--demo`、`--stats-path`，新增 `tests/test_ab_integration.py`，並更新 README 與 DEVELOPMENT、PROTOCOL、TEST_PLAN、PROJECT_SPEC、PROGRESS。正式入口使用 `game_factory=Game`，每房獨立核心，預設 `auto_bots=True`。程式式注入及 A 的各個 Demo 入口照常運作。

### 雲端驗收結果

環境為 Linux x86-64、Python 3.12.14。新增整合測試以固定種子、暫存戰績檔與真實 TCP 回環執行。原有回歸與新增測試分開執行，也做一次完整探索。

| 測試項目 | 數量與結果 | 耗時 |
| --- | --- | --- |
| 匯入七檔後的原有套件基準 | 128/128 通過 | 24.000 秒 |
| A 通訊協定與網路回歸 | 73/73 通過 | 23.958 秒 |
| B 牌組與遊戲核心 | 55/55 通過 | 0.106 秒 |
| 正式 Game 與真實 TCP 整合 | 7/7 通過 | 7.750 秒 |
| 完整測試探索 | 135/135 通過 | 32.134 秒 |
| A 的 Demo 單機多程序 TCP | 1 輪通過，含四個獨立 Client 程序 | 2.252 秒 |
| CLI 入口實跑 | 2 種模式通過。正式入口另以兩個獨立 Client 程序演練建房、開局、出牌、翻牌、戰績及離開。 | 合計 1.742 秒 |

CLI 入口實跑沿用正式模式的系統亂數並指定暫存戰績檔。正式完整對局與多房驗證以固定種子的 7 項測試為準。手動 CLI 與自動化指令見 [測試計畫](TEST_PLAN.md#第十二階段正式-ab-驗收)。Windows 本機複驗已通過，GUI 及跨實體電腦 LAN 仍待驗收。

### Windows 本機驗收結果

- Windows 本機 Python 3.13.6 完整 135 項自動化測試全數通過，耗時 45.685 秒，四 Client 單機多程序 TCP 驗收通過。
- 正式 Game 經 TCP 完成雙人開局、發牌、出牌、質疑、翻牌、淘汰、結算、返回大廳及再開局驗收。
- 正式人機加入、自動準備、自動質疑、重新發牌、公私快照版本配對與私人手牌隔離均通過手動驗收。
- 本階段完成 A＋B 正式遊戲核心整合，正式 GUI 及跨實體電腦 LAN 仍待驗收。

## 第十一階段　電腦玩家網路通訊

- 遠端基準為 A `74f0694`、B `fccd8d0`、C `66e8549`、`main` `6024b99`。A 驗證 `add_bot`、`remove_bot` 的空 payload 與真人連線綁定，並將規則交給同房 Game。新增公開 `is_bot` 布林欄位，保留舊版快照相容性。
- 雲端 Linux、Python 3.13.5。修改前 66 項通過（19.371 秒），新增 7 項通過（4.393 秒），完整 73 項通過（24.241 秒）。編譯檢查及 `git diff --check` 通過。四人單機多程序 TCP 通過（2.940 秒）。
- 獨立 Server 與三個 CLI 透過 TCP 驗證兩房、Bot 座位增減、拒絕回覆、公私版本、最後真人離開及停機，耗時 2.340 秒，使用測試替身。另以暫存 B 原始碼搭配 A 共用型別跑 B 自身測試，55 項通過（0.103 秒），未接 TCP。
- 正式整合已決定先採 B 的 `auto_bots=True` 同步推進，A 的延遲排程另訂。開局規則已確認採用 B 現行設計：房主不需手動準備，其餘真人玩家須完成準備，人機玩家自動準備。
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

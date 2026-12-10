# Liar's Bar — TCP Edition

基於 TCP/IP 之多人連線欺騙策略卡牌遊戲

本專案是「TCP/IP 與網路程式設計」課程的三人期末專題，預計於 2026 年 12 月 24 日展示。遊戲以 Liar's Deck 經典卡牌模式為設計參考，目標是在本機或可信任的區域網路中，讓 2～4 位玩家透過自製的 2D 介面進行出牌、宣稱與質疑。

## 開發狀態

目前處於共同基礎架構階段。後續依序建立專題規格、通訊協定與模組介面，再開發網路、遊戲核心與 GUI，最後整合測試。

## 技術方向

- 使用 Python 3 與 TCP Socket，採用 Client-Server 架構。
- 由 Server 管理遊戲狀態、驗證玩家操作並判定結果。Client 負責顯示畫面與送出操作。
- 應用層訊息使用 UTF-8 JSON，每筆訊息以換行符號分隔。預設 TCP 埠為 `1060`。
- 網路與遊戲核心優先使用 Python 標準函式庫。GUI 預計採用 Pygame，待確認 Python 版本後再安裝。
- 自動化測試預計使用 `unittest`，Server 日誌預計使用 `logging`。

## 專案目錄

| 目錄 | 用途 |
| --- | --- |
| `server/` | Server 入口、遊戲回合、牌組、玩家資料與統計。 |
| `client/` | Client 入口、網路連線與 2D 介面。 |
| `common/` | Server 與 Client 共用的常數及通訊編解碼。 |
| `assets/cards/` | 卡牌圖像。 |
| `assets/backgrounds/` | 背景圖像。 |
| `assets/avatars/` | 玩家頭像。 |
| `assets/sounds/` | 遊戲音效。 |
| `data/` | 版本控制中的遊戲資料，例如規則問答所用的 `rules.json`。 |
| `logs/` | 本機產生的執行日誌。 |
| `tests/` | 通訊協定、網路、牌組及遊戲邏輯測試。 |
| `docs/` | 專題規格、通訊協定、開發流程與測試計畫。 |

## Git 分支

| 分支 | 負責範圍 |
| --- | --- |
| `main` | 共用目錄、開發規範、通訊協定文件與經測試的整合版本。 |
| `feature/network` | TCP 連線、訊息編解碼、公開廣播、私人傳送與斷線處理。 |
| `feature/game` | 牌組、回合、出牌、質疑、淘汰、勝負與統計。 |
| `feature/gui` | 連線首頁、大廳、遊戲桌面、結算畫面與素材。 |

三個功能分支使用同一份通訊協定與模組介面。開發時從 Repository 根目錄執行 Python 模組，個別模組的啟動方式會隨實作補上。

git_demo/
├── server/
│   ├── __init__.py
│   ├── server.py
│   ├── game.py
│   ├── deck.py
│   ├── player.py
│   └── statistics.py
├── client/
│   ├── __init__.py
│   ├── client.py
│   ├── network.py
│   └── ui.py
├── common/
│   ├── __init__.py
│   ├── protocol.py
│   └── constants.py
├── assets/
│   ├── cards/
│   ├── backgrounds/
│   ├── avatars/
│   └── sounds/
├── data/
│   └── rules.json
├── logs/
├── tests/
│   ├── __init__.py
│   ├── test_deck.py
│   ├── test_game.py
│   ├── test_protocol.py
│   └── test_network.py
├── docs/
│   ├── PROJECT_SPEC.md
│   ├── PROTOCOL.md
│   ├── DEVELOPMENT.md
│   ├── TEST_PLAN.md
│   └── PROGRESS.md
├── AGENTS.md
├── Readme.docx
├── README.md
├── requirements.txt
├── .gitignore
└── example.py

我們三人預計按照以下方式分工：

A：網路通訊（feature/network）
負責 TCP Server、Client 網路連線、多執行緒、JSON 通訊協定、玩家連線管理、訊息廣播及斷線處理。

主要檔案：

server/server.py

client/network.py

common/protocol.py

B：遊戲核心（feature/game）
負責牌組、洗牌、發牌、玩家資料、回合順序、出牌、質疑、真假判定、淘汰、勝負及遊戲統計。

主要檔案：

server/game.py

server/deck.py

server/player.py

server/statistics.py

C：圖形介面（feature/gui）
負責 Pygame 遊戲視窗、登入畫面、遊戲大廳、卡牌顯示及選取、出牌與質疑按鈕、翻牌畫面及遊戲結算。

主要檔案：

client/client.py

client/ui.py

assets/

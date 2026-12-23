# AGENTS.md

## 合作方式

- 本專案為三人 Python TCP 卡牌專題。沿用 README 的目錄與分工，從儲存庫根目錄執行 Python 模組。
- 中文文件、註解及對話使用繁體中文。程式識別字及協定欄位使用英文。
- 使用 VS Code 手動貼上與儲存。每次交付完整檔案、相對路徑、用途、貼上方式及檢查指令。
- Codex 僅以唯讀方式查閱遠端。分支切換、提交、推送及 Pull Request 由組員自行操作。
- 遊戲規格以 `docs/PROJECT_SPEC.md` 為準，線上 JSON 與跨模組介面以 `docs/PROTOCOL.md` 為準，進度與交接記在 `docs/PROGRESS.md`。尚未確認的條文標示為草案，以全組確認的版本為整合基準。
- 修改共用欄位、函式簽章或規則前，先與受影響組員確認。進度記錄區分已執行的檢查與待驗證事項。

## 分支與檔案責任

| 分支 | 負責範圍 |
| --- | --- |
| `main` | 共用規格、共用目錄與經測試的整合版本 |
| `feature/network`（A） | `server/server.py`、`client/network.py`、`common/protocol.py`、`tests/test_protocol.py`、`tests/test_network.py` |
| `feature/game`（B） | `server/game.py`、`server/deck.py`、`server/player.py`、`server/statistics.py`、`data/rules.json`、`tests/test_game.py`、`tests/test_deck.py` |
| `feature/gui`（C） | `client/client.py`、`client/ui.py`、`assets/` |

`common/constants.py`、`docs/`、`AGENTS.md` 與 README 由全組共同維護。遊戲核心可單獨測試，Server 依序呼叫核心並傳送結果，GUI 依 Server 狀態顯示畫面與送出操作。

## 實作與檢查

- 網路與遊戲核心優先使用 Python 標準函式庫。GUI 沿用 README 所列的 Pygame 方向。
- 僅向對應玩家傳送私人手牌。未翻開的出牌內容與隱藏淘汰資料留在 Server。一般日誌記錄事件與錯誤，不記錄私人手牌、隱藏資料或憑證。
- 從專案根目錄以 `git status --short --branch` 檢查分支及工作區。測試檔到位後，依分工執行 `python -m unittest discover -s tests -v`，並記錄實際結果。
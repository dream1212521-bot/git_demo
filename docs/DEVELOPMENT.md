# 開發流程

## 分工與整合基準

| 分支 | 負責範圍 |
| --- | --- |
| `main` | 共用規格、共用模組與已通過檢查的整合版本 |
| `feature/network`（A） | TCP、JSON 編解碼、連線身分、請求分派與公開／私人訊息 |
| `feature/game`（B） | 牌組、玩家與回合、質疑、淘汰、勝負、規則問答與統計 |
| `feature/gui`（C） | 連線表單、大廳、遊戲桌面、結算畫面與介面素材 |

從專案根目錄執行 Python。三人依 `PROJECT_SPEC.md` 和 `PROTOCOL.md` 開發。A 與 B 以 `GameResult` 對接，A 與 C 以 `NetworkEvent` 對接。B 可用指定牌組和可控制的亂數測試。C 可用協定中的 `state` 與自己玩家的 `hand` 先做畫面。

## 三人共同確認

下表是尚待確認的提案。確認後更新對應的規格或協定，再同步各分支。

| 議題 | 先確認的行為 |
| --- | --- |
| 大廳、斷線、再開局 | 確認房主轉移、全員含房主須準備、斷線視為退出、上一手出牌者斷線時開新輪。提案為只要最後一條已加入的連線離開，就清空房間並回到可加入的 `LOBBY`，避免停在無人能操作的 `GAME_OVER`。 |
| 行動與判定 | 確認首位輪替、空手牌只可質疑、六階段隱藏淘汰門檻與重置時機。輪到空手玩家時，C 停用出牌，B 依規格驗證所有操作。 |
| 快照和畫面切換 | 確認 `ROUND_START` 和 `RESOLUTION` 是否只在核心使用。A 依序送 `reveal → state → hand → game_over` 中適用的訊息。C 等到同版本的 `state` 與 `hand` 才開放操作，且能在收到新輪快照後繼續顯示翻牌結果。 |
| 請求、錯誤和介面 | 確認連線內請求編號的消耗時點、可恢復的格式錯誤、超限關閉、EOF 記錄、`leave` 的回覆與關閉順序，以及 `GameResult`、`NetworkEvent` 的簽章。`FrameIssue` 供解碼器回報，A 依代碼填入線上 `error.message`。 |
| 規則問答與統計 | `RuleItem`、`PlayerStats` 目前以文件定義。B、C 確認欄位、統計範圍及展示所需資料，A 確認單筆回覆大小。 |

## 開發環境

網路與遊戲核心使用 Python 標準函式庫。GUI 用 `requirements.txt` 安裝列明的 Pygame 版本。需要做 GUI 的人可在專案根目錄執行以下指令，並直接用虛擬環境中的 Python。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -c "import pygame; print(pygame.version.ver)"
```

Pygame 2.6.1 有 CPython 3.13 的 Windows x86 與 x64 wheel。實際安裝結果依各電腦上的 Python 架構確認。[PyPI 下載檔案](https://pypi.org/project/pygame/2.6.1/#files)

## 每次開工與交接

1. 確認專案根目錄與工作區，手動執行 `git fetch origin`，再切換到自己負責的分支。
2. 共同基準推送至 `main` 後，各分支負責人先同步自己的遠端分支，再合併 `origin/main`。執行 `TEST_PLAN.md` 的檢查後，手動推送自己的分支。
3. 日常開發留在各功能分支。跨模組的相容性變更先與相關組員確認。功能具備測試結果後再提出 Pull Request 給組員審查。
4. 接續時更新 `PROGRESS.md`，記錄目前分支、提交、完成的檢查與下一個未完成項目。
# 開發進度與跨電腦交接

2026-12-10 更新。由 A 負責網路通訊與伺服器，使用 `feature/network`。

## 已查證的遠端狀態

- GitHub `main` 指向 `9e08b92`，相較學校紀錄的 `baf7f3a` 多 3 筆提交，變更集中在 README 的分工說明。[GitHub 比對](https://github.com/dream1212521-bot/git_demo/compare/baf7f3a...9e08b92)
- `feature/network`、`feature/game`、`feature/gui` 均存在。[GitHub 分支](https://github.com/dream1212521-bot/git_demo/branches)

## 學校電腦紀錄

以下由組員回報，時間點為本次開發開始前。

| 項目 | 回報內容 |
| --- | --- |
| 專案路徑 | `C:\Users\User\git_demo` |
| Git 與 Python | `2.56.1.windows.2`、`3.13.7` |
| 分支與提交 | `main`、`baf7f3a` |
| 工作區與差異 | 乾淨，當時與本機的 `origin/main` 追蹤參照比較為 `0 0` |

## 本次交付

- `AGENTS.md` 整理分工、手動開發方式與檢查規範。
- `docs/PROJECT_SPEC.md` 整理既有玩法及待全組確認的邊界規則。
- `docs/PROTOCOL.md` 定義 v0.1 JSON 欄位、範例與跨模組簽章。
- `common/constants.py`、`common/protocol.py` 提供共用常數及型別。
- 雲端 Python 3.12.14 已通過兩個 Python 檔案的語法檢查、型別欄位與常數一致性檢查，以及三筆 JSON 範例的解析與欄位檢查。學校／宿舍貼上狀態、Python 3.13.7、TCP 連線及整局遊戲尚待實機驗證。
- 草案由組員在 VS Code 手動貼上。共同規格及介面仍待全組確認。

## 宿舍接續

1. 用 VS Code 開啟宿舍電腦上的專案根目錄。下列命令檢查目前分支、修改與提交，並更新比較用的遠端追蹤參照。學校與宿舍的路徑可不同。

   ```powershell
   git status --short --branch
   git log -1 --oneline
   git fetch origin
   git log -1 --oneline origin/main
   git log -1 --oneline origin/feature/network
   ```

2. 若草案只儲存在學校，從 Codex 對話將完整檔案貼到宿舍的相同相對路徑。比對宿舍的工作區變更，再決定是否切換分支。貼完用下列指令確認檔案存在、Python 語法及 Git 變更。

   ```powershell
   Get-Item AGENTS.md, docs/PROJECT_SPEC.md, docs/PROTOCOL.md, common/constants.py, common/protocol.py, docs/PROGRESS.md
   python -m py_compile common/constants.py common/protocol.py
   git status --short --branch
   ```

3. B 先做牌組、出牌及質疑測試，C 用協定中的 `state`／`hand` 範例製作畫面。三人確認回合、斷線規則和通訊介面後，A 在 `feature/network` 實作編解碼和接收緩衝，再驗證拆包、合包、超限及私人手牌隔離。
4. 接續時記錄實際分支、提交、已貼檔案、檢查結果與下一個未完成項目。
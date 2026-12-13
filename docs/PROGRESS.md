# 開發進度與跨電腦交接

2026-12-13 更新。A 負責網路通訊及伺服器，使用 `feature/network`。

## 宿舍電腦回報

- 專案位於 `C:\code\git_demo`。本次開始時分支為 `main`、最新提交為 `7c311cd`，與本機的 `origin/main` 差異為 `0 0`，工作區乾淨。
- Python 3.13.6 已通過 `common/constants.py` 與 `common/protocol.py` 語法檢查。常數檢查曾輸出 `1060 20`。12 月 10 日的六個共用檔案已同步。

## 已查證與本次交付

- GitHub 的 `main` 在查閱時指向 `7c311cd`。三個功能分支各有自己的提交，同步時保留分支歷史並合併 `origin/main`。[GitHub 提交](https://github.com/dream1212521-bot/git_demo/commit/7c311cd6d4269fbcac45e33542710cd3fdf08deb) · [GitHub 分支](https://github.com/dream1212521-bot/git_demo/branches)
- 規格、協定與型別的牌組、玩家數、出牌張數、回合 ID、公開快照與私人手牌已核對。空房重置、空手牌、斷線、快照順序與統計範圍待全組確認，見 `DEVELOPMENT.md`。
- 提供 `DEVELOPMENT.md`、`TEST_PLAN.md`、`requirements.txt`、四個套件初始化檔與本進度更新，供組員手動貼上。
- 雲端 Linux Python 3.13.5 已通過編譯、套件匯入、共用常數及三筆 JSON 範例的對照檢查。`unittest` 探索到 0 個測試，結束碼為 5。
- 雲端已安裝 Pygame 2.6.1 並以 SDL 虛擬顯示建立測試畫面，也成功下載 Windows x64 CPython 3.13 wheel。宿舍 Windows 上新增檔案的檢查與 GUI 安裝結果待組員補記。TCP 和整局遊戲測試待各模組完成。

## 接續順序

1. 在宿舍 VS Code 手動貼上本次檔案，完成 `TEST_PLAN.md` 的共同前置檢查。
2. 全組確認 `DEVELOPMENT.md` 列出的規則與介面問題。若要調整共用介面，先更新對應規格，再把新基準交給各分支。
3. 手動提交並推送共同基準。各負責人將 `origin/main` 合併到自己的 feature 分支，驗證後推送。
4. A 轉到「01｜TCP 網路通訊開發」對話。接續時提供 `feature/network` 的實際提交與檢查結果。
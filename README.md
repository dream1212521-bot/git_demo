# Liar's Bar — TCP Edition

**課程：** TCP/IP 與網路程式設計  
**期末專題展示：** 2026/12/24  
**作者：** 陳東宇（11403095A）、林威廷（11403102A）、吳鈞林（11403146A）

## 一、專題簡介

本專題以欺騙型卡牌遊戲為設計題材，使用 Python 建立採用 TCP/IP 的多人連線遊戲，目標為支援 2～4 位玩家，透過自製 2D 圖形介面進行出牌、宣稱、質疑及勝負判定。

系統採用 Client–Server 架構，由伺服器統一管理遊戲狀態與玩家操作，客戶端負責傳送指令及呈現結果。本專題著重 TCP 雙向通訊、多執行緒處理、訊息同步與資料分流。

## 二、功能特色

- TCP 多人連線、四位數編號房、JSON 訊息收發及房間回收。
- 房主開局、2～4 位真人或人機、發牌、出牌、質疑、放棄質疑、結算與再開局。
- 公開狀態廣播、私人手牌分流、翻牌與版本同步。
- 規則問答及已結算戰績查詢。

正式 Server 支援 Pygame 圖形介面與命令列 Client。GUI 提供房間、私人手牌、翻牌、風險與戰績畫面。

## 三、系統架構

### 3.1 系統架構圖

```mermaid
flowchart LR
    subgraph C["Client（2～4 個）"]
        UI["2D GUI<br/>玩家操作與畫面呈現"]
        CN["ClientNetwork<br/>網路連線與訊息收發"]
        UI <-->|操作與畫面更新| CN
    end

    subgraph S["Server"]
        SN["TCPServer<br/>連線管理與訊息分派"]
        GM["Game<br/>遊戲規則與狀態管理"]
        SN <-->|請求與遊戲結果| GM
    end

    CN <-->|TCP / UTF-8 JSON| SN
```

Server 透過接收執行緒及佇列處理各玩家的請求，並由單一遊戲處理流程依序執行操作，以避免同時修改遊戲狀態。GUI 透過網路事件接收伺服器回覆，不直接決定遊戲結果。

### 3.2 組員分工

| 組員 | 負責項目 | Git 分支 |
| --- | --- | --- |
| 陳東宇 | TCP 通訊、連線管理、訊息分派與網路測試 | `feature/network` |
| 林威廷 | 牌組、遊戲規則、回合與勝負判定 | `feature/game` |
| 吳鈞林 | 圖形介面、玩家操作與畫面更新 | `feature/gui` |

## 四、協定設計

### 4.1 訊息格式

使用 TCP 傳輸 UTF-8 JSON，預設埠號為 `1060`。由於 TCP 為位元組串流，每筆 JSON 以換行字元（LF）分隔，避免接收時無法判斷訊息邊界。JSON 本體上限為 16,384 位元組。

| 欄位 | 說明 |
| --- | --- |
| `type` | 訊息類型，例如 `join`、`ready`、`play` 或 `state`。 |
| `request_id` | 請求編號；Server 以相同編號回覆，主動推送使用 `null`。 |
| `payload` | 請求參數或回傳資料。 |

### 4.2 通訊範例

以玩家加入房間為例。

**Client 傳送：**

```json
{
    "type": "join",
    "request_id": 1,
    "payload": {
        "name": "A"
    }
}
```

**Server 回覆：**

```json
{
    "type": "ack",
    "request_id": 1,
    "payload": {
        "player_id": "p1"
    }
}
```

Server 另以 `state` 向已加入玩家廣播公開狀態，並以 `hand` 單獨傳送各玩家的手牌。兩種快照使用相同的 `state_version` 進行配對。

## 五、安裝與執行

### 5.1 系統需求

- Python 3.12 以上。第十三階段在 Linux、Python 3.12.14 驗收 A＋B＋C。
- 網路模組使用 Python 標準函式庫，無須額外安裝套件。
- GUI 依專案 `requirements.txt` 採用 Pygame 2.6.1。

### 5.2 安裝方式

下載或複製專案至本機，在 VS Code 終端機進入專案根目錄，執行以下指令安裝 GUI 相依套件：

```powershell
python -m pip install -r requirements.txt
```

### 5.3 執行方式

先從專案根目錄啟動正式 Server。

```powershell
python -m server.server --host 127.0.0.1 --port 1060
```

另開一個或多個終端機，分別啟動 GUI Client。第一位玩家建立房間，其餘玩家輸入四位房號加入，完成準備後由房主開始。房主也可加入 Bot。

```powershell
python -m client.client 127.0.0.1 1060
```

手動步驟見 [正式 GUI 驗收](docs/TEST_PLAN.md#第十三階段正式-gui-驗收)。

## 六、測試結果

2026/12/23 完成雲端 Linux（Python 3.12.14、Pygame 2.6.1）與 Windows 本機（Python 3.13.6、Pygame 2.6.1）驗收。

| 測試項目 | 結果 |
| --- | --- |
| 原有 A＋B 自動化測試 | 135/135 通過 |
| GUI 整合及字型相容性驗收 | 10/10 通過 |
| 完整測試套件 | 145/145 通過 |
| Linux 實際 GUI 視窗 | 兩個獨立程序完成建房、入房、開局、出牌、翻牌、離房結算及人機質疑抽驗 |
| Windows 本機完整自動化測試 | 145/145 通過 |
| Windows 正式 GUI 手動驗收 | 通過 |
| 單機實體網卡 IPv4 TCP 驗收 | 通過 |
| 最終合併回歸測試 | 145/145 通過，耗時 56.837 秒 |
| 第十四階段跨實體電腦 LAN | 待教室現場驗收 |

各項耗時與範圍見 [驗收紀錄](docs/PROGRESS.md#第十三階段正式-abc-gui-整合)。

## 七、未來改進方向

- 進行跨實體電腦區域網路測試與異常情境複驗。
- 改善慢速連線處理，並評估加入加密傳輸及更完善的連線復原機制。

## 八、參考資料

1. Rhodes, B. & Goerzen, J. (2014). *Foundations of Python Network Programming* (3rd ed.). Apress.  
   https://doi.org/10.1007/978-1-4302-5855-1

2. [Python 官方文件 — Socket](https://docs.python.org/3.13/library/socket.html)

3. [Python 官方文件 — Threading](https://docs.python.org/3.13/library/threading.html)

4. [Python 官方文件 — Queue](https://docs.python.org/3.13/library/queue.html)

5. [Python 官方文件 — JSON](https://docs.python.org/3.13/library/json.html)

### 專案技術文件

| 文件 | 說明 |
| --- | --- |
| [PROJECT_SPEC.md](docs/PROJECT_SPEC.md) | 專題規格 |
| [PROTOCOL.md](docs/PROTOCOL.md) | 通訊協定 |
| [DEVELOPMENT.md](docs/DEVELOPMENT.md) | 開發規範與模組交接 |
| [TEST_PLAN.md](docs/TEST_PLAN.md) | 測試計畫 |
| [PROGRESS.md](docs/PROGRESS.md) | 開發進度與驗收紀錄 |

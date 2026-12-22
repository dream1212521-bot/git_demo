# Liar's Bar — TCP Edition

**課程：** TCP/IP 與網路程式設計  
**期末專題展示：** 2026/12/24  
**作者：** 陳東宇（學號待填）、林威廷（學號待填）、吳鈞林（學號待填）

## 一、專題簡介

本專題以欺騙型卡牌遊戲為設計題材，使用 Python 建立採用 TCP/IP 的多人連線遊戲，目標為支援 2～4 位玩家，透過自製 2D 圖形介面進行出牌、宣稱、質疑及勝負判定。

系統採用 Client–Server 架構，由伺服器統一管理遊戲狀態與玩家操作，客戶端負責傳送指令及呈現結果。本專題著重 TCP 雙向通訊、多執行緒處理、訊息同步與資料分流。

## 二、功能特色

### 已完成獨立驗收的網路功能

- TCP 多人連線、玩家身分管理與 JSON 訊息收發。
- 公開遊戲狀態廣播、私人手牌分流及版本同步。
- 錯誤訊息處理、玩家離線、重新連線及伺服器重啟。
- 支援轉交放棄質疑請求 `give_up`。新版遊戲流程由正式核心判定，整合驗收另行記錄。
- 支援電腦玩家增減請求及公開座位辨識，已用測試替身完成網路驗收。正式人機對局待整合。

### 待正式整合驗收的遊戲功能

- 牌組管理、發牌、出牌、質疑與勝負判定。
- 2D 圖形介面、遊戲大廳、手牌操作及結算畫面。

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

- Python 3.13（網路模組已於 Windows、Python 3.13.6 驗收）。
- 網路模組使用 Python 標準函式庫，無須額外安裝套件。
- GUI 依專案 `requirements.txt` 採用 Pygame 2.6.1。

### 5.2 安裝方式

下載或複製專案至本機，在 VS Code 終端機進入專案根目錄，執行以下指令安裝 GUI 相依套件：

```powershell
python -m pip install -r requirements.txt
```

### 5.3 執行方式

目前可執行 `feature/network` 分支的網路展示工具。

**啟動 Server：**

```powershell
python -m tests.network_demo server --host 127.0.0.1 --port 1060
```

**啟動 Client：**

```powershell
python -m tests.network_demo client --host 127.0.0.1 --port 1060
```

另開 2～4 個終端機啟動 Client，各自輸入不同的玩家名稱，例如 `join A`、`join B`，再分別輸入 `ready`，最後由第一位玩家輸入 `start`，即可觀察公開狀態與私人手牌分流。

目前使用測試替身 DemoGame，正式遊戲及 GUI 的啟動方式待整合驗收後補充。

## 六、測試結果

- **測試日期：** 2026/12/18
- **測試環境：** Windows、Python 3.13.6
- **網路程式基準：** `99f6cb0`

| 測試項目 | 實際結果 |
| --- | --- |
| 通訊協定及網路自動化測試 | 41/41 項通過 |
| 慢速 Client 重複測試 | 連續 10 次通過 |
| 單機多程序 TCP（Loopback 及網卡 IPv4） | 兩輪均通過 |
| 四人手動網路展示 | 連線、狀態同步、手牌分流、離開與重連通過 |
| 跨實體電腦 LAN 測試 | 尚待驗收 |
| 正式 Game 與 GUI 整合 | 尚待驗收 |

上述結果僅代表網路模組與測試替身的驗收成果；學校電腦曾出現慢速 Client 測試逾時，確切原因尚未確認。完整遊戲功能及跨電腦連線仍須另行驗證。

### 測試截圖

<!-- 待加入 41 項自動化測試結果、四人 TCP 連線展示截圖及正式遊戲畫面。 -->

## 七、未來改進方向

- 完成 Network、Game 與 GUI 整合，驗證完整多人遊戲流程。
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

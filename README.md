# Liar's Bar — TCP Edition

**課程：** TCP/IP 與網路程式設計  
**期末專題展示：** 2026/12/24  
**作者：** 陳東宇（學號待填）、林威廷（學號待填）、吳鈞林（學號待填）

## 一、專題簡介

本專題以欺騙型卡牌遊戲為設計題材，使用 Python 建立採用 TCP/IP 的多人連線遊戲，目標為支援 2～4 位玩家，透過自製 2D 圖形介面進行出牌、宣稱、質疑及勝負判定。

系統採用 Client–Server 架構，由伺服器統一管理遊戲狀態與玩家操作，客戶端負責傳送指令及呈現結果。本專題著重 TCP 雙向通訊、多執行緒處理、訊息同步與資料分流。

## 二、功能特色

- TCP 多人連線、四位數編號房、JSON 訊息收發及房間回收。
- 房主開局、2～4 位真人或人機、發牌、出牌、質疑、放棄質疑、結算與再開局。
- 公開狀態廣播、私人手牌分流、翻牌與版本同步。
- 規則問答及已結算戰績查詢。

正式 Game 已可透過命令列連線遊玩。2D 圖形介面安排於第十三階段接入。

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

- Python 3.12 以上。第十二階段在 Linux、Python 3.12.14 驗收 A＋B。
- 網路模組使用 Python 標準函式庫，無須額外安裝套件。
- GUI 依專案 `requirements.txt` 採用 Pygame 2.6.1。

### 5.2 安裝方式

下載或複製專案至本機，在 VS Code 終端機進入專案根目錄，執行以下指令安裝 GUI 相依套件：

```powershell
python -m pip install -r requirements.txt
```

### 5.3 執行方式

正式 Server 與命令列 Client 分別從專案根目錄啟動。

```powershell
python -m server.server --host 127.0.0.1 --port 1060
python -m tests.network_demo client --host 127.0.0.1 --port 1060 --json
```

另開 2～4 個 Client 終端機。建房、加入、準備及完整對局的指令見 [正式手動演練](docs/TEST_PLAN.md#正式-game-手動演練)。

## 六、測試結果

2026/12/23 於雲端 Linux、Python 3.12.14 驗收。

| 測試項目 | 結果 |
| --- | --- |
| 原有 A 網路／協定測試與 B 牌組／核心測試 | 128/128 通過 |
| 正式 Game 多 Client TCP 整合測試 | 7/7 通過 |
| 全套測試 | 135/135 通過 |
| GUI 與跨實體電腦 LAN | 待驗收 |

各項耗時與範圍見 [驗收紀錄](docs/PROGRESS.md#第十二階段正式-ab-整合)。

## 七、未來改進方向

- 將 GUI 接入已驗收的 A＋B，再驗證完整的畫面操作。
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

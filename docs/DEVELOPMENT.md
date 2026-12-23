# 開發流程

## 分工與整合基準

| 分支 | 負責範圍 |
| --- | --- |
| `main` | 共用規格、共用模組與已通過檢查的整合版本 |
| `feature/network`（A） | TCP、JSON 編解碼、連線身分、請求分派與公開／私人訊息 |
| `feature/game`（B） | 牌組、玩家與回合、質疑、淘汰、勝負、規則問答與統計 |
| `feature/gui`（C） | 連線表單、大廳、遊戲桌面、結算畫面與介面素材 |
| `integration/final` | 第十二階段以 A 為基準，選擇性匯入 B 的正式 Game |

從專案根目錄執行 Python。三人依 `PROJECT_SPEC.md` 和 `PROTOCOL.md` 開發。A 與 B 以 `GameResult` 對接，A 與 C 以 `NetworkEvent` 對接。B 可用指定牌組和可控制的亂數測試。C 可用協定中的 `state` 與自己玩家的 `hand` 先做畫面。

## 共同規格與交接

各分支共用下列行為，詳細欄位見 `PROTOCOL.md`。

| 議題 | 行為與驗收重點 |
| --- | --- |
| 大廳、斷線、再開局 | 房主可直接開局，其餘真人須準備，人機自動準備。對局中斷線會淘汰，無法續局時免罰重發。最後一位真人離開時回收編號房，保留共用預設房。 |
| 行動與判定 | 依新版規則驗證安全下莊、最終對決、風險累計與淘汰。 |
| 快照和畫面切換 | `ROUND_START` 和 `RESOLUTION` 為核心過渡階段，正式推送穩定快照。A 依序送 `reveal → state → hand → game_over` 中適用的訊息。C 等到同版本的 `state` 與 `hand` 才開放操作，且能在收到新輪快照後繼續顯示翻牌結果。 |
| 請求、錯誤和介面 | 確認連線內請求編號的消耗時點、可恢復的格式錯誤、超限關閉、EOF 記錄、`leave` 的回覆與關閉順序，以及 `GameResult`、`NetworkEvent` 的簽章。`FrameIssue` 供解碼器回報，A 依代碼填入線上 `error.message`。 |
| 規則問答與統計 | `RuleItem`、`PlayerStats` 用協定欄位傳送。結算採本房本場戰績，查詢採共用總計及本人累計。 |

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

## A 網路模組交接

交付基準為 `feature/network@99f6cb0`。網路端使用 Python 標準函式庫。線上欄位、錯誤碼與事件順序依 [通訊協定 v0.1](PROTOCOL.md)。重跑指令、Demo 與實測紀錄分別見 [測試計畫](TEST_PLAN.md#a-網路模組驗收與四人-demo) 和 [開發進度](PROGRESS.md#a-網路模組交付紀錄)。

### 檔案與資料流

| 檔案 | 職責 |
| --- | --- |
| `common/constants.py`、`common/protocol.py` | 共用位址、埠、大小上限與資料型別。以 UTF-8 JSON 加 LF 分框，處理 TCP 拆包、合包及 EOF。 |
| `server/server.py` | TCP 監聽、玩家與連線綁定、驗證請求及編號、呼叫遊戲核心、送出回覆與公私訊息。 |
| `client/network.py` | 背景建立 TCP 連線、依序編號及收發，並透過 `events` 將狀態與訊息交給呼叫端。 |
| `tests/test_protocol.py`、`tests/test_network.py` | 編解碼與訊框、連線生命週期、錯誤、身分及去重。 |
| `tests/test_network_dispatch.py`、`tests/test_network_acceptance.py` | 公開狀態、私人手牌、順序、多人、滿房、重啟及慢速連線。 |
| `tests/network_demo.py`、`tests/network_multiprocess.py` | 手動展示工具，以及啟動一個 Server 和多個獨立 Client 程序的驗收工具。 |

1. Server 的監聽執行緒接受連線。每條連線的接收執行緒各用一個 `MessageDecoder`，把完整訊息、格式錯誤及斷線事件放進同一條佇列。
2. 單一遊戲執行緒取出事件，核對封套、欄位及請求編號，再以連線綁定的 `player_id` 呼叫 Game。格式驗證通過即記錄編號，即使其後核心回覆規則錯誤，同號重送也會被拒絕。
3. 遊戲執行緒是所有 Server Socket 的唯一寫入者。它先回覆發起者，再依版本分派適用的 `reveal`、`state`、該玩家的 `hand` 和 `game_over`。
4. Client 的 `send()` 編碼後排入待傳佇列，由背景執行緒送出及接收。收到的訊息與連線事件進入 `events`，GUI 主執行緒在每一幀取用。

### 串接 B 的 Game

`python -m server.server` 啟動正式 Game。正式入口將工廠傳給 TCPServer，預設房與每個編號房各自呼叫工廠。B 預設 `auto_bots=True`，單次請求可能產生多個版本。正式戰績預設寫入 `logs/game_stats.json`，CLI 演練可用 `--stats-path` 指定暫存檔。

以下的注入範例供單房測試使用。多房正式啟動使用 `TCPServer(host="127.0.0.1", port=1060, game_factory=Game)`。

```python
from collections.abc import Mapping

from common.protocol import Card, GameResult, Message, PublicState
from server.server import GameCore, TCPServer


def run_server(game: GameCore) -> None:
    # game 提供 handle 與 disconnect。此處使用同機 TCP 測試位址。
    server = TCPServer(host="127.0.0.1", port=1060, game=game)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def join_result(
    request: Message,
    player_id: str,
    state: PublicState,
    hands_by_player: Mapping[str, list[Card]],
) -> GameResult:
    # state 與 hands_by_player 由 B 在成功加入後產生。
    # hands_by_player 為 {玩家 ID: 該玩家的 Card 清單}，無手牌時使用空清單。
    version = state["state_version"]
    return GameResult(
        reply=Message(type="ack", request_id=request["request_id"],
                      payload={"player_id": player_id}),
        public_messages=[Message(type="state", request_id=None, payload=state)],
        private_messages={
            pid: [Message(type="hand", request_id=None,
                          payload={"state_version": version, "cards": cards})]
            for pid, cards in hands_by_player.items()
        },
    )
```

| 介面 | 交接要點 |
| --- | --- |
| `Game.handle(player_id, request) -> GameResult` | 未加入連線的 `player_id` 為 `None`。B 驗證房間名額、房主、準備、回合與牌權。成功 `join` 用 `ack.payload.player_id` 提供唯一身分，由 A 完成連線綁定。 |
| `Game.disconnect(player_id) -> GameResult \| None` | 實際斷線或寫入失敗時執行 B 的離線清理。已清理的玩家可回傳 `None`。有新狀態時用 `reply=None` 回傳推送。成功 `leave` 的離開規則在 `handle()` 執行，Server 會送 ACK 並關閉，這條路徑不會再呼叫核心的 `disconnect()`。 |
| `GameResult.reply` | 有來源的請求須回傳同 `request_id` 的 `ack`、`error`、`rule_result` 或 `stats_result`。核心回傳 `error` 時，Server 只送出該回覆。 |
| `GameResult.public_messages` | 供已加入的連線廣播，使用 `reveal`、`state`、`game_over`。公開快照採 `PublicState`，未翻牌的 `last_play` 只含出牌者 ID 和張數。 |
| `GameResult.private_messages` | 用真正的玩家 ID 分組，每人只放自己的 `hand`。推送一律使用 `request_id=None`。每份 `state` 都需在同一個結果裡為各收件玩家附上同版本 `hand`，空手也附空清單。版本配對缺漏時，Server 會略過該玩家的版本推送。 |

`serve_forever()` 包含啟動及關閉。程式式啟停可用 `start()` 取得實際監聽位址與埠，再由外層流程呼叫 `close()`。重新啟動時建立新的 `TCPServer` 實例。程式直接呼叫 `TCPServer()` 或 CLI 指定 `--demo` 時，使用原有內建連線替身。四人固定快照 Demo 仍由 `python -m tests.network_demo server` 啟動，見 [Demo 指南](TEST_PLAN.md#a-網路模組驗收與四人-demo)。

整合時先以命令列 Client 驗證加入、滿房、準備、開始、出牌、質疑、離開及斷線。比對請求與回覆編號、各人的版本序列、只對持有人送出的手牌，以及 `reveal` 之前的公開資訊。再確認真正的房主轉移、重開局和 Game 錯誤碼。房間、回合、牌權和勝負由 B 管理，A 管理連線身分、格式驗證、訊框與傳送。

第九階段先確認 B 已將 `serve/` 修正為 `server/`，並在同一暫存版本用正式核心驗證放棄後的重發與結算。由 B 判定是否允許 `give_up`，A 以連線身分轉交請求並分派回覆。既有 DemoGame 保留供網路展示。第十二階段正式複驗見 [測試計畫](TEST_PLAN.md#第十二階段正式-ab-驗收)。

### 串接 C 的 GUI

| API 或事件 | GUI 中的用途 |
| --- | --- |
| `connect(host, port)` | 啟動背景連線，預設埠為 `1060`。等待 `connected`、`connect_failed` 或 `disconnected`。 |
| `send(message_type, payload)` | 將訊框排入背景佇列並回傳 `request_id`，用它記錄待處理操作。未連線會拋出 `ConnectionError`，編碼失敗會拋出 `ValueError`。 |
| `close()` | 可重複呼叫，供取消連線及離開程式使用。玩家正常退出房間先送 `leave`，依序處理 ACK 與斷線。 |
| `connected`、`connect_failed`、`disconnected` | TCP 接通後送 `join`，收到同號 `join` ACK 才進大廳。連線失敗或斷線時可顯示 `detail`。重新連線前清除舊身分、待回覆請求及快照，等待新的 `connected` 後再送 `join`。 |
| `message` 的 `ack`、`error`、`rule_result` | 同號 ACK 結束待處理操作。錯誤依 `payload.code` 處理，顯示 `message`。`request_id=None` 表示無法對應單一請求。`rule_result.payload.items` 供規則畫面顯示。 |
| `message` 的 `state`、`hand` | 公開玩家列表和自己的手牌分開暫存。收到同版本的一對才用於遊戲畫面。依階段、`active_player_id` 和自己的 `player_id` 決定按鈕狀態。 |

GUI 主迴圈每幀呼叫 `poll_network()`，並用 `current_snapshot` 顯示已配對的快照。以下範例把連線狀態、規則結果和錯誤文字保留給畫面層使用。

```python
from queue import Empty

from client.network import ClientNetwork

network = ClientNetwork()
pending = {}
nickname = "小青"
player_id = None
state = hand = current_snapshot = None
rules = []
status = "disconnected"
detail = None


def reset_session():
    global player_id, state, hand, current_snapshot, rules
    pending.clear()
    player_id = state = hand = current_snapshot = None
    rules = []


def open_connection(host, port=1060):
    global status, detail
    network.close()
    reset_session()
    status, detail = "connecting", None
    network.connect(host, port)


def send_request(kind, payload):
    global detail
    try:
        number = network.send(kind, payload)
    except (ConnectionError, ValueError) as error:
        detail = str(error)
        return
    pending[number] = kind


def poll_network():
    global player_id, state, hand, current_snapshot, rules, status, detail
    for _ in range(64):
        try:
            event = network.events.get_nowait()
        except Empty:
            break
        if event["kind"] == "connected":
            status, detail = "joining", None
            send_request("join", {"name": nickname})
            continue
        if event["kind"] in {"connect_failed", "disconnected"}:
            reset_session()
            status, detail = event["kind"], event["detail"]
            continue

        message = event["message"]
        kind, payload = message["type"], message["payload"]
        if kind in {"ack", "error", "rule_result", "stats_result"}:
            request_kind = pending.pop(message["request_id"], None)
            if kind == "ack" and request_kind == "join":
                player_id, status = payload["player_id"], "joined"
            elif kind == "ack" and request_kind == "leave":
                status = "leaving"
            elif kind == "error":
                detail = payload["message"]
                if request_kind == "join":
                    status = "join_failed"
            elif kind == "rule_result":
                rules = payload["items"]
        elif kind == "state":
            if state is None or payload["state_version"] >= state["state_version"]:
                state = payload
        elif kind == "hand":
            if hand is None or payload["state_version"] >= hand["state_version"]:
                hand = payload

        if (status == "joined" and state is not None and hand is not None
                and state["state_version"] == hand["state_version"]):
            current_snapshot = (state, hand)
        else:
            current_snapshot = None
```

出牌請求使用目前 `state` 的 `round_id`、`turn_id` 及選中的 `card_ids`。質疑請求只帶 `round_id`、`turn_id`。兩種操作都應等到 `state` 與 `hand` 已配對且輪到自己，再依畫面狀態提供操作。`reveal` 及 `game_over` 可依各自版本交給畫面事件處理，`stats_result` 可交給統計視圖。等待期間保留 GUI 事件迴圈，重連後使用新的請求編號與玩家身分。TCP 尚未收到回覆時，GUI 無法判定 Server 是否已執行該請求，避免把舊請求自動重送到新連線。

GUI 整合至少驗證連線失敗、加入遭拒後再次加入、配對快照才可操作、正常離開、Server 斷線以及重新連線後舊事件已清空。

放棄質疑以 `send_request("give_up", {"round_id": state["round_id"], "turn_id": state["turn_id"]})` 傳送。C 使用已配對的 `PLAYER_TURN` 快照。輪到自己、自己是唯一仍連線且存活的持牌者，且有他人的 `last_play` 時，畫面提供質疑與放棄。B 驗證所有操作。`connected=true` 且 `alive=false` 表示可觀戰。用 `risk_stage` 更新風險格，並在新回合換成同版本手牌。

### 人機通訊交接

- B 的 `fccd8d0` 以既有的 `Game.handle()` 接收 `add_bot` 與 `remove_bot`。正式整合先使用 `TCPServer(game_factory=Game)` 與 B 預設的 `auto_bots=True`。一個請求可回多個狀態版本，A 依版本分派且只送一份直接回覆。若將來改成 `auto_bots=False`，再約定 `pending_bot_turn()`、`execute_bot_turn()`、延遲時間、房間實例、回合檢查及停機取消。
- C 在已加入的大廳以 `ClientNetwork.send("add_bot", {})` 或 `ClientNetwork.send("remove_bot", {})` 送出。按鈕可參考房主、階段及座位數。畫面以同號回覆和快照為準，從 `players` 讀取 `is_bot`，舊版缺欄位時可預設為 `False`。
### 第十三階段 GUI 接入

- GitHub 的 C 基準 `36738ac` 已有 `client/client.py` 及 `client/ui.py`。程式已呼叫 `ClientNetwork.send(kind, payload)`、處理同號 `ack` 並配對同版本快照。第十三階段以第十二階段已驗收的版本為基礎，選擇性匯入兩檔，再核對已授權且實際交付的素材。 [C 的提交](https://github.com/dream1212521-bot/git_demo/commit/36738ac23c418d479251eba5577ce986d08f4dfe)
- 檢查 `LobbyScreen.can_start()` 與 `_auto_ready()`。現有畫面依賴房主自動送 `ready`，開局按鈕仍要求所有座位 ready。依正式規格只檢查非房主真人的準備，並核對房主資格及 2～4 人限制。
- 用正式 Server 核對編號房 ACK、私牌配對、出牌與質疑按鈕、放棄質疑、翻牌動畫、Bot 批次版本、結算與重開、規則問答及個人戰績。確認等待回覆期間視窗可操作，重連會清除舊身分、快照與動畫。
- 依 Windows 的 `requirements.txt` 安裝 Pygame，再由專案根目錄執行 `python -m client.client`。用至少兩個 GUI 程序和 CLI 混合測試，再記錄 GUI 與跨實體電腦 LAN 的結果。

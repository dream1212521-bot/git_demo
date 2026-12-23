# JSON 通訊協定與模組介面

本文件記錄第十三階段正式 Server 與 Pygame Client 使用的介面。傳輸為 TCP、UTF-8 及每筆 JSON 以 LF 分隔，預設埠 1060，JSON 本體上限 16,384 位元組。

來源 [專案 README（9e08b92）](https://github.com/dream1212521-bot/git_demo/blob/9e08b9260f1cb0cfe9826096ae3a9396f36bcf2c/README.md)

## 傳輸與封套

- 每筆訊息是 UTF-8 JSON 物件，結尾為 LF（位元組 `0x0A`）。每筆 JSON 本體上限 16,384 位元組，LF 另計。封套使用標準 JSON 值。依位元組切出完整訊息後再解碼，處理跨次接收、合併接收及中文字被拆開的情況。
- 封套固定為 `type`（字串）、`request_id`（整數或 `null`）、`payload`（物件）。表內欄位皆必填，明列 `null` 者可為空。請求只含表列欄位。一般整數欄位不接受布林值。
- Client 的 `request_id` 從 1 開始，依同一連線的傳送順序嚴格遞增。A 為每條連線維護已接收的最大有效編號，重複或較小的編號回 `duplicate_request`，不再交給核心。重新建立 TCP 連線後可從 1 開始。
- Server 對每個可辨識請求回覆一則同號的 `ack`、`error`、`rule_result` 或 `stats_result`。主動推送以及無法辨識請求編號的協定錯誤使用 `null`。TCP 傳完與收到 `ack` 是不同階段，GUI 以 Server 的回覆及快照更新狀態。
- 每條連線的預設身分為未加入。Server 從連線查得 `player_id`。玩家本人身分不由 Client 封包指定。`join` 成功後才建立對應，`leave` 確認後關閉連線。

## Client → Server

| `type` | `payload` | 條件 |
| --- | --- | --- |
| `join` | `name: str`，可附 `room_id: str` | 未加入。暱稱去除首尾空白後 1～20 個字元。空房號建房，四位房號加入指定房間。省略房號進共用預設房。 |
| `ready` | `ready: bool` | 已加入且在大廳。 |
| `add_bot` | `{}` | 已加入。由 Game 驗證房主、大廳階段及可用座位。 |
| `remove_bot` | `{}` | 已加入。由 Game 驗證房主、大廳階段及可移除的 Bot。 |
| `start` | `{}` | 房主在大廳，玩家人數與準備狀態符合規格。 |
| `play` | `round_id: int, turn_id: int, card_ids: list[str]` | 當前玩家，1～3 個互異的自有牌 ID。 |
| `challenge` | `round_id: int, turn_id: int` | 當前玩家，且存在可質疑的上一手。 |
| `give_up` | `round_id: int, turn_id: int` | 兩欄位均為正整數。最終對決的當前持牌玩家可放棄質疑，由 Game 判定。 |
| `leave` | `{}` | 已加入。 |
| `return_lobby` | `{}` | 房主在結算畫面。再開局沿用 `ready` 與 `start`。 |
| `rule_query` | `rule_id: str 或 null` | 已連線即可查詢。 `null` 回傳全部規則項目，指定 ID 回傳對應項目。 |
| `stats_query` | `{}` | 已加入。回覆請求者自己的公開統計。 |

## Server → Client

下表使用 `common/protocol.py` 內的型別名稱。欄位 `rank` 使用 `A`、`K`、`Q`、`JOKER`。

| `type` | `payload` | 收件人 |
| --- | --- | --- |
| `ack` | `join` 回 `player_id: str`，有送 `room_id` 的 `join` 另回 `room_id: str`。其餘為 `{}` | 請求者 |
| `error` | `code: str, message: str`。文字供顯示，程式使用代碼 | 請求者或格式錯誤的連線 |
| `state` | `PublicState` | 同房已加入玩家 |
| `hand` | `PrivateHand` | 僅手牌所屬玩家 |
| `reveal` | `state_version: int, round_id: int, target_rank: str, challenger_id: str, played_by: str, cards: list[Card], challenge_succeeded: bool, penalty_player_id: str, risk_stage: int, eliminated: bool` | 同房已加入玩家，且僅在完成質疑判定後 |
| `game_over` | `state_version: int, winner_id: str 或 null, rounds: int, players: list[PlayerStats]` | 同房仍連線的已加入玩家 |
| `rule_result` | `items: list[RuleItem]`。每項含 `id`、`question`、`answer` 字串 | 請求者 |
| `stats_result` | `games_total: int, rounds_total: int, player: PlayerStats` | 請求者 |

`PlayerStats` 欄位為 `player_id: str`、`games_played`、`wins`、`plays`、`challenges`、`challenges_won`，後五項為非負整數。結算事件內是本房本場資料，包含中途離線的參賽者。正式 Server 行程中的各房共用同一份戰績檔與 ID 配發。`stats_result.games_total` 和 `rounds_total` 計入各房已結算場次與輪次，`player` 只含請求者本人已結算的累計值。同一連線再開局可累計，重連重新加入會取得新 ID。百分比由畫面從計數換算，分母為零時顯示「—」。首版規則選單需控制在單一訊框上限內。

## 建立與加入房間

- 房號是四個 ASCII 數字的字串，保留前導零。`room_id` 為空字串時建立編號房。伺服器從 `0000` 起循環搜尋到 `9999`，略過已登記房號，成功送出建房 ACK 才登記及移動搜尋起點。檢查一輪仍無可用房號時回 `room_limit`。
- 省略 `room_id` 的舊版請求進入共用預設房，成功回覆只有 `player_id`。預設房無公開房號。`ClientNetwork.send("join", {"name": "小林", "room_id": ""})` 用於建房，指定 `"0000"` 則加入該房。GUI 透過 `NetworkEvent` 取得同號 `ack`，保存 `payload.room_id` 和 `payload.player_id`。
- 格式錯誤回 `invalid_message`，未登記房號回 `room_not_found`，房號用完回 `room_limit`，核心工廠無法建立房間回 `room_unavailable`。房滿、開局及房主規則由核心判定，沿用 `room_full`、`wrong_phase` 等回覆。已入房連線再送 `join` 回 `already_joined`。格式驗證通過後即消耗請求編號，入房失敗重試須用新編號。
- Server 依連線查房，每房獨立保存核心及玩家對照。不同房間可使用相同的快照版本。正式 Game 在各房共用戰績檔時會統一分配玩家 ID，其他注入核心仍可能於不同房回傳相同 ID。核心仍接收只有 `name` 的 `join`。公開狀態與私人手牌按來源房間分派，加入前仍可查詢規則。
- 正式入口使用 `TCPServer(game_factory=Game)`，預設房及每個編號房各自建立核心。指定戰績檔時仍由工廠為各房建立 Game，並共用指定檔案。測試可繼續注入核心，單一 `game=` 只供共用預設房使用。

## 房間生命週期與事件歸屬

- 成功送出 `join` ACK 的編號房才接受其他連線加入。每個連線綁定一個房間實例與玩家 ID。不同房間可以有相同 `state_version`、`round_id` 及 `turn_id`。回收後以同一房號重新建房也會從新核心的版本開始。
- 成功 `leave` 由核心處理一次，A 解除身分綁定、回覆 ACK 並關閉連線。EOF、Socket 寫入失敗及停機清理則在解除綁定後，對原房核心呼叫一次 `disconnect()`。房主轉移、淘汰及勝負由核心判定。
- 最後一位真人解除綁定時移除編號房登記。既有離線清理由原房核心完成，清理結果只對仍在冊的來源房發布。共用預設房保留。重新加入已回收且尚未分配的房號回 `room_not_found`。
- 已回收的房號可循環重用，工廠須建立新的 `Game`。伺服器比對房間實例是否仍為登記中的同一個物件，再發布 `state`、`reveal`、`hand` 或 `game_over`。舊連線的事件及已失效房間的推送不會轉交給同號新房。
- 若未來啟用電腦玩家延遲排程，事件須攜帶房間實例識別、座位與回合資訊，並在執行前重新驗證。房間實例識別供伺服器使用，GUI 仍以 `join` ACK 取得的房號顯示。

## 電腦玩家通訊

- `add_bot`、`remove_bot` 只接受空物件 `payload`。A 只從 TCP 連線綁定取得來源房間與真人 ID。未加入回 `not_joined`，夾帶額外欄位回 `invalid_message`。核心接受時回同號 `ack`，拒絕時轉送同號 `error`。
- Game 負責房主與大廳權限及四人上限。B 的 `fccd8d0` 在無指定目標時移除最後加入的 Bot，沒有 Bot 時回 `no_bot`。可能的規則錯誤包括 `not_host`、`wrong_phase`、`room_full` 及 `no_bot`。
- 新版 `PublicPlayer.is_bot` 為布林值。A 可接受整份舊版快照皆省略 `is_bot`，或整份新版快照每個座位均帶布林 `is_bot`。混用兩種形狀、非布林值及白名單之外欄位會使該快照及同版本手牌略過。C 可用 `row.get("is_bot", False)` 顯示舊版資料。
- Bot 是核心座位。A 只向同房已綁定真人連線寫入，手牌依真人 ID 及版本配對。最後一位真人離開時回收編號房，即使核心仍有 Bot。
- 正式入口採 B 預設的 `Game(auto_bots=True)`。B 可在同一次 `GameResult` 附上連續自動回合的公私事件，A 依版本分派，原請求只回覆一次。第十二階段採核心同步推進。

## 快照與錯誤

- 公開快照在同房每次成功變更時遞增 `state_version`。回合與行動 ID 為正整數，新回合遞增 `round_id`，每次交棒或新輪首位行動遞增 `turn_id`，兩者在同一個房間實例內不重用。大廳的 `round_id`、`turn_id`、`target_rank`、`active_player_id`、`last_play` 為 `null`。結算時 `active_player_id` 為 `null`。沒有可質疑牌時 `last_play` 為 `null`。
- `ROUND_START` 與 `RESOLUTION` 是核心的過渡狀態。共用列舉保留兩者，預設只送穩定快照。 `last_play` 只含玩家 ID 與張數。 `risk_stage` 是已發生的次數，初始為 0，最多為 6。
- 同一收件者依序收到適用的回覆、`reveal`、`state`、自己的 `hand`、`game_over`。每次 `state` 都配同版本的 `hand`，大廳或無手牌時為空清單。 `reveal` 的 `round_id` 指被質疑的輪次，`state_version` 指判定後發出的快照版本。GUI 可先呈現翻牌事件，操作前使用同版本狀態與手牌。新連線應清除舊快照。
- A 回報 `invalid_json`（含無效 UTF-8）、`invalid_message`（錯誤型別或欄位）、`unknown_type`、`duplicate_request` 及 `message_too_large`。錯誤 JSON 與封套可略過該筆後繼續。超限視為致命錯誤，送錯誤後關閉，連線已失效時直接清理。EOF 時有未結尾資料，以不完整訊框記錄並關閉。
- B 回報 `already_joined`、`not_joined`、`room_full`、`wrong_phase`、`not_host`、`not_enough_players`、`not_ready`、`not_your_turn`、`stale_turn`、`invalid_cards`、`no_last_play` 或 `unknown_rule`。失敗的遊戲操作不改變狀態，也不推出新快照。同號或倒退的 `request_id` 由 A 拒絕。若用新請求編號送出過期回合或行動，B 回覆 `stale_turn`。
- `give_up` 成功回同號 `ack`，保留玩家連線，依核心結果送新 `state`、同版本私人 `hand` 及適用的 `game_over`。只有實際質疑才送 `reveal`。仍連線的觀戰者收到公開狀態及空手牌。離線座位可以保留在公開快照，但已關閉的連線不收推送。

### 正式 GUI 的版本處理

- GUI 將 `join` 的同號 ACK 用於保存 `player_id` 與房號，收到公私快照配對後才顯示大廳。送出的操作由 `request_id` 對應 ACK、錯誤或查詢結果。
- `reveal → state → hand → game_over` 依線上順序呈現。Bot 連續行動可能一次帶回多組事件，GUI 按版本播放翻牌並套用快照。遊戲操作 ACK 與其後的配對快照皆處理後，GUI 才能再次送出行動。同號 `error` 會解除該操作的等待。
- `give_up` 只會收到適用的快照與結算。GUI 以最終對決前後同一位玩家公開的風險遞增顯示放棄結果，牌面維持覆蓋。
- 動畫只影響呈現時點。離房、斷線與查詢回覆由 GUI 即時處理。新連線使用自己的房號、身分、版本與事件佇列。

### 出牌與畫面模擬資料

以下三行是三筆獨立封包。先用 `state` 和自己的 `hand` 建立畫面，再產生 `play`。

```jsonl
{"type":"state","request_id":null,"payload":{"state_version":7,"phase":"PLAYER_TURN","round_id":2,"turn_id":5,"target_rank":"K","active_player_id":"p1","last_play":{"player_id":"p2","card_count":1},"players":[{"player_id":"p1","name":"小青","is_host":true,"ready":true,"connected":true,"alive":true,"card_count":5,"risk_stage":0,"is_bot":false},{"player_id":"p2","name":"小林","is_host":false,"ready":true,"connected":true,"alive":true,"card_count":4,"risk_stage":1,"is_bot":false}]}}
{"type":"hand","request_id":null,"payload":{"state_version":7,"cards":[{"card_id":"c12","rank":"K"},{"card_id":"c02","rank":"A"},{"card_id":"c07","rank":"K"},{"card_id":"c18","rank":"Q"},{"card_id":"c20","rank":"JOKER"}]}}
{"type":"play","request_id":4,"payload":{"round_id":2,"turn_id":5,"card_ids":["c12"]}}
```

## Python 模組介面

下列簽章是給各分支實作的合約。`common/protocol.py` 提供資料型別及解碼器。正式 Game 與 Pygame Client 的編號房串接已在雲端驗收。

| 檔案 | 介面與責任 |
| --- | --- |
| `common/constants.py` | 共用預設主機、埠、長度、人數、牌型、牌組、階段與出牌限制。 |
| `common/protocol.py`（A） | `encode_message(message: Message) -> bytes`，輸出含 LF 的訊框。 `MessageDecoder.feed(chunk: bytes) -> list[Message \| FrameIssue]` 按接收順序回傳完整訊框或錯誤，並保留未完成的尾端。 `MessageDecoder.finish() -> FrameIssue \| None` 在 EOF 取出不完整訊框錯誤（`invalid_message`）。編碼時拒絕無效封套、無效 JSON 值或超長資料，拋出 `ValueError`。 |
| `server/game.py`（B） | `Game.handle(player_id: str \| None, request: Message) -> GameResult` 及 `Game.disconnect(player_id: str) -> GameResult \| None`。斷線函式可重複呼叫，已離開者回傳 `None`。核心從 A 取得已檢查的請求格式，自行驗證權限、回合及規則。 |
| `server/server.py`（A） | 接收執行緒把訊息及斷線交給同一條遊戲佇列。A 驗證格式、更新連線身分並分派 `GameResult`。 `reply` 送來源連線，`public_messages` 送同房已加入且連線的玩家，`private_messages` 依同房 Player ID 單獨送出。單一 Socket 的寫出需保持順序。 |
| `client/network.py`（A） | `ClientNetwork.connect(host: str, port: int = DEFAULT_PORT) -> None` 在背景連線。 `send(message_type: str, payload: Mapping[str, object]) -> int` 將請求排入背景傳送並回傳編號，未連線時拋出 `ConnectionError`。 `events: queue.Queue[NetworkEvent]`，`close() -> None` 可重複呼叫。 |
| `client/client.py`、`client/ui.py`（C） | GUI 主迴圈以 `get_nowait()` 取出 `NetworkEvent`。 `connected` 只表示 TCP 已連通，收到 `join` 的 `ack` 後才算加入大廳。 `message` 內為 Server 封包，其餘事件用來更新連線畫面，`detail` 提供文字原因或 `None`。 |

`GameResult` 的清單內放已篩選的 JSON 封包。Server 依事件次序送出，將私人手牌放在同版本公開 `state` 之後，並將 `game_over` 放在手牌更新之後。 `leave` 的回覆仍送給原連線，該玩家不再收公開或私人推送。

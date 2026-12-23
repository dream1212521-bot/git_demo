# -*- coding: utf-8 -*- # 設定檔案的編碼為 utf-8，這樣才不會出現中文亂碼
# 專題名稱：基於 TCP/IP 之多人連線欺騙策略卡牌遊戲 Liar's Bar
# 檔案功能：Client 入口。保存遊戲狀態、處理伺服器送來的封包、決定現在顯示哪個畫面，以及遊戲主迴圈
"""Client 入口與遊戲狀態：處理伺服器封包、切換畫面、主迴圈

執行方式（在 Repository 根目錄）：
    python -m client.client
    python -m client.client 192.168.1.105      ← 預先填好伺服器 IP
"""
from __future__ import annotations # 讓型別標註 (例如 list[str]) 在舊版 Python 也能使用

import argparse
import os # 匯入作業系統工具，用來組合路徑
import sys # 匯入系統工具，用來讀啟動參數、結束程式、修改模組搜尋路徑
import time # 匯入時間工具，用來記錄動畫開始的時間

# 在 VS Code 直接按 ▶ 執行這個檔案時，補上根目錄，才能 import common / client
if __package__ in (None, ""): # 如果不是用 python -m client.client 方式執行 (例如直接按 ▶)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) # 把專案根目錄加到搜尋路徑最前面

# 下面這幾行 import 要放在補上根目錄之後，否則直接按 ▶ 執行時會找不到 client / common
import pygame # 匯入 pygame 遊戲引擎，負責視窗、畫圖、滑鼠鍵盤事件

from collections import deque
from queue import Empty # 事件佇列空了的例外
import client.ui as ui_module # 讀取 REALISTIC_EFFECTS 設定 (槍與血特效開關)
from client.network import ClientNetwork # 組員 A 的網路模組
from client.ui import (FPS, HEIGHT, UI, WIDTH, LobbyScreen, MenuScreen, RulesScreen, TableScreen, # 畫面與繪圖工具
                       make_blood_overlay, make_seat_blood_marks, prepare_aimed_gun) # 血跡特效、槍口對準計算
from common.constants import DEFAULT_HOST, DEFAULT_PORT, MAX_PLAY_CARDS, RISK_STAGES # 預設 IP、預設埠號、每次最多出幾張

GAME_ACTIONS = ("play", "challenge", "give_up") # 牌桌上的行動 (送出後要等伺服器結果才能再按)
GAME_PUSHES = {"state", "hand", "reveal", "game_over"}
EVENTS_PER_FRAME = 64


class LiarsBarApp:
    # 初始化視窗與遊戲狀態 (程式一啟動就會執行)
    def __init__(self, default_host: str = "127.0.0.1", port: int = DEFAULT_PORT):
        pygame.init() # 啟動 pygame 的所有功能
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT)) # 建立遊戲視窗，大小 1100 x 760
        pygame.display.set_caption("Liar's Bar - 謊言酒吧 (多人連線 & 人機版)") # 設定視窗最上面的標題文字
        pygame.key.start_text_input() # 開啟文字輸入 (中文輸入法才能用)
        self.clock = pygame.time.Clock() # 建立時鐘，用來控制每秒畫幾次 (FPS)
        self.ui = UI() # 建立共用的字型、素材、按鈕等繪圖工具
        self.net = ClientNetwork() # 建立網路模組 (組員 A)
        self.default_port = port # 預設連線埠號 (沒在 IP 欄寫 :Port 時使用)

        # 遊戲狀態（由伺服器封包更新）
        self.screen_mode = "MENU" # 目前畫面：MENU=主選單、RULES=規則、LOBBY=大廳、TABLE=牌桌
        self.status_banner = "請輸入暱稱，選擇「建立房間」或「輸入房號加入」" # 畫面上的提示訊息
        self.rules_back_to = "MENU" # 規則畫面按返回時要回到哪個畫面
        self._clear_session() # 把連線與牌局資料設成初始值
        self.menu = MenuScreen(self, default_host) # 主選單畫面
        self.lobby = LobbyScreen(self) # 大廳畫面
        self.table = TableScreen(self) # 牌桌畫面
        self.rules = RulesScreen(self) # 規則畫面

    # 清空這次連線的所有資料 (不同房間的版本號可能相同，所以每次離開都要清掉)
    def _clear_session(self):
        self.connected = self.connecting = False # 連線狀態：已連上、連線中
        self.join_packet = None # 連上之後要送出的 join 封包
        self.server_endpoint = ""
        self.pending = {} # 已送出、還沒收到回覆的請求：{request_id: 種類} (避免把別的 ack 當成加入成功)
        self.people = {} # 這場見過的玩家資料 (有人離開後結算表仍查得到名字)
        self.version = -1 # 目前畫面使用的快照版本
        self.waiting_action = False # 等到動作 ACK 後的公私快照配對才恢復操作
        self.action_acked = False
        self.presentation = deque() # 依線上順序保留遊戲事件與動作 ACK
        self.reveal_version = -1
        self.snapshots = {} # 還沒配對完成的 state / hand：{版本: {"state": ..., "hand": ...}}
        self.resume_at = 0 # 暫停處理封包到這個時間 (人機連續行動時讓畫面看得清楚)
        self.round_base = None # 這場第一輪的 round_id (用來算「第幾輪」)
        self.want_ready = False # 按了「再玩一場」：回到大廳後自動按準備
        self.my_id = self.room_state = self.game_over_msg = None # 我的玩家 ID、目前房間狀態、結算標題
        self.game_summary = self.stats_data = self.roulette_anim = None # 結算表、累計戰績、開槍動畫
        self.room_id = self.my_name = self.last_liar_summary = "" # 房號、我的暱稱、上回抓謊結果
        self.my_hand, self.selected_ids = [], [] # 我的手牌、選中的 Card ID
        self.dead_blood_marks = {} # 淘汰玩家座位上的血跡位置

    # 回到主選單並顯示原因
    def reset_to_menu(self, reason):
        self.net.close() # 關閉連線 (可重複呼叫)
        while True: # 丟掉舊連線還留在佇列裡的事件，避免蓋掉提示
            try:
                self.net.events.get_nowait()
            except Empty:
                break
        self._clear_session() # 清空所有資料
        self.table.card_rects.clear()
        self.screen_mode = "MENU" # 切回主選單
        self.status_banner = reason # 顯示原因

    # 先建立 TCP 連線，等 connected 事件才送 join (房號保留前導零)
    def connect_and_send(self, pkt):
        if self.connecting or self.connected: # 已經在連線或已連上，避免重複加入
            return
        host, sep, value = self.menu.server_ip.strip().partition(":") # 拆開「IP:Port」
        port = self.default_port # 沒寫 Port 就用預設
        if sep: # 有寫 Port
            if not value.isascii() or not value.isdigit() or not 1 <= int(value) <= 65535: # 防呆：Port 必須是 1～65535
                self.status_banner = "請輸入 IP:Port，Port 範圍是 1～65535"
                return
            port = int(value)
        host = host.strip() or DEFAULT_HOST
        self.server_endpoint = f"{host}:{port}"
        self.join_packet = pkt # 記下要送的 join 封包
        self.connecting = True # 進入連線中
        self.status_banner = "連線中…"
        try:
            self.net.connect(host, port) # 交給組員 A 的模組在背景連線
        except (OSError, RuntimeError, ValueError) as exc: # 位址格式錯誤等
            self.reset_to_menu(f"連線失敗：{exc}")

    # 畫面傳入操作，組員 A 的模組負責編碼、編號及傳送
    def send(self, packet):
        payload = packet.copy() # 複製一份，不改到呼叫者的資料
        kind = payload.pop("type") # 取出請求種類，其餘是 payload
        if not self.connected or kind in self.pending.values(): # 沒連線，或同一種請求還在等回覆 (防止連點)
            return False
        try:
            rid = self.net.send(kind, payload) # 送出並取得請求編號
        except (OSError, ValueError) as exc: # ConnectionError 也是 OSError
            self.reset_to_menu(f"傳送失敗：{exc}")
            return False
        self.pending[rid] = kind # 記下這個編號是哪種請求
        if kind in GAME_ACTIONS:
            self.waiting_action = True # ack 之後也要等手牌與狀態配對，才能再次操作
        return True

    # 退出房間
    def leave_room(self):
        if self.connected:
            self.send({"type": "leave"}) # 伺服器回覆後才回主選單
        else:
            self.reset_to_menu("已退出房間")

    # 結算畫面按「再玩一場」：回到大廳後自動準備
    def play_again(self):
        if self.lobby.is_host():
            self.back_to_lobby()
        else: # 其他人：等房主回大廳，再依這次點擊送出準備
            self.want_ready = True
            self.status_banner = "已登記再玩一場，等待房主返回大廳"

    # 結算畫面按「返回房間大廳」(只有房主能送出)
    def back_to_lobby(self):
        if self.lobby.is_host() and self.game_over_msg:
            self.send({"type": "return_lobby"})

    # 打開規則畫面 (已連線時向伺服器查詢最新規則)
    def open_rules(self):
        if self.connecting: # 連線中不切換畫面
            return
        self.rules.open() # 捲回最上面
        self.rules_back_to = self.screen_mode # 記住從哪個畫面進來
        self.screen_mode = "RULES"
        if self.connected:
            self.send({"type": "rule_query", "rule_id": None}) # 查詢全部規則

    # 結束程式
    def quit_game(self):
        self.net.close() # 關閉連線
        pygame.quit() # 關閉 pygame
        sys.exit() # 結束程式

    # 點手牌：選取或取消選取 (最多 3 張)
    def toggle_card(self, card_id):
        if not self.table.is_my_turn() or self.room_state["must_challenge"]: # 不是我的回合、或最終對決只能質疑
            return
        if card_id in self.selected_ids: # 已選 → 取消
            self.selected_ids.remove(card_id)
        elif len(self.selected_ids) < MAX_PLAY_CARDS and any( # 還沒選滿，而且真的是我的牌
                c["card_id"] == card_id for c in self.my_hand):
            self.selected_ids.append(card_id)

    # 牌桌行動：只傳手牌 ID 和目前行動編號，牌型與結果都由伺服器驗證
    def _act(self, kind):
        if not self.table.is_my_turn(): # 不是我的回合
            return
        st = self.room_state
        pkt = dict(type=kind, round_id=st["round_id"], turn_id=st["turn_id"]) # 帶上回合與行動編號 (過期的操作伺服器會拒絕)
        if kind == "play": # 出牌
            if not self.selected_ids or st["must_challenge"]: # 沒選牌，或最終對決不能出牌
                return
            pkt["card_ids"] = list(self.selected_ids) # 選中的 Card ID
        elif not st["last_play"] or (kind == "give_up" and not st["must_challenge"]): # 沒有上一手不能質疑；不是最終對決不能放棄
            return
        self.send(pkt)

    def play_selected(self): # 按「出牌」
        self._act("play")

    def challenge(self): # 按「抓謊」
        self._act("challenge")

    def give_up(self): # 最終對決按「放棄質疑」
        self._act("give_up")

    # ---------------- 處理伺服器封包 ----------------
    def process_network_messages(self):
        # 每幀接收有限數量的網路事件。動畫期間仍能處理斷線、離房及查詢回覆。
        for _ in range(EVENTS_PER_FRAME):
            try:
                event = self.net.events.get_nowait()
            except Empty:
                break
            kind = event["kind"]
            if kind == "connected" and self.connecting:
                self.connected = True
                self.send(self.join_packet)
            elif kind in ("connect_failed", "disconnected"):
                if self.connecting or self.connected:
                    reason = "連線失敗，請檢查 IP 和 Port" if self.connecting else "與伺服器連線中斷"
                    self.reset_to_menu(reason)
                return
            elif kind == "message" and self.connected:
                self._receive_message(event["message"])

        # 沿用翻牌及 Bot 畫面節奏。每個版本依序呈現，斷線時一併清除待播事件。
        for _ in range(EVENTS_PER_FRAME):
            if not self.presentation or self.roulette_anim or time.monotonic() < self.resume_at:
                break
            kind, data = self.presentation.popleft()
            if kind == "action_ack":
                self.action_acked = True
            elif kind == "apply_pair":
                # 這是客戶端內部的佇列項目，動畫播完才切到下一輪或結算。
                self._apply_pair(data)
            else:
                getattr(self, "on_" + kind)(data)

    def _receive_message(self, msg):
        kind, number, data = msg["type"], msg["request_id"], msg["payload"]
        if number is None:
            if kind in GAME_PUSHES and self.my_id is not None:
                self.presentation.append((kind, data))
            elif kind == "error":
                self.status_banner = data["message"]
            return

        action = self.pending.get(number)
        if action is None:
            return
        if kind == "error":
            del self.pending[number]
            if action in GAME_ACTIONS:
                self.waiting_action = self.action_acked = False
            if action == "join":
                self.reset_to_menu(data["message"])
            else:
                self.status_banner = data["message"]
        elif kind == "ack" and action not in ("rule_query", "stats_query"):
            del self.pending[number]
            if action == "join":
                self.my_id = data["player_id"]
                self.my_name = self.join_packet["name"]
                self.room_id = data.get("room_id", "")
                self.connecting = False
                self.status_banner = "已連線，等待伺服器同步大廳"
            elif action == "leave":
                self.reset_to_menu("已退出房間")
            elif action in GAME_ACTIONS:
                # ACK 標記與遊戲推送一起排隊，較早的快照無法提前解鎖。
                self.presentation.append(("action_ack", None))
        elif (kind, action) == ("rule_result", "rule_query"):
            del self.pending[number]
            self.on_rule_result(data)
        elif (kind, action) == ("stats_result", "stats_query"):
            del self.pending[number]
            self.on_stats_result(data)

    # 收到：公開狀態
    def on_state(self, data):
        self._pair("state", data)

    # 收到：我的手牌 (只有我自己收得到)
    def on_hand(self, data):
        self._pair("hand", data)

    # 公開狀態與私人手牌必須是同一個版本才一起套用，避免短暫顯示上一輪的手牌
    def _pair(self, kind, data):
        version = data["state_version"]
        if version <= self.version: # 舊版本，忽略
            return
        pair = self.snapshots.setdefault(version, {}) # 這個版本收到的資料
        pair[kind] = data
        if len(pair) != 2: # state 和 hand 還沒到齊
            return
        self.version = version
        if self.action_acked:
            self.waiting_action = self.action_acked = False
        self.snapshots = {v: p for v, p in self.snapshots.items() if v > version} # 只保留更新的版本
        # 收齊同一版本的公開狀態和手牌後，先比對前後兩版。
        # 若玩家放棄質疑，讓大家先看完判定，不提前顯示下一輪的手牌。
        if self._show_give_up(pair["state"]):
            self.presentation.appendleft(("apply_pair", pair))
            return
        self._apply_pair(pair)

    def _apply_pair(self, pair):
        """將配對完成的狀態一次套用到畫面，不再次觸發同一段動畫。"""
        st = pair["state"]
        version = st["state_version"]
        players = [dict(p, id=p["player_id"], shots_fired=p["risk_stage"], # 轉成畫面使用的欄位名稱
                        left=not p["connected"], is_bot=p.get("is_bot", False))
                   for p in st["players"]]
        phase = st["phase"]
        if phase == "LOBBY": # 回到大廳：清除上一場的資料
            self.people.clear()
            self.round_base = None
            self.game_over_msg = self.game_summary = self.stats_data = None
            self.last_liar_summary = ""
            self.dead_blood_marks.clear() # 清除血跡
            self.status_banner = "等待玩家準備"
        elif self.round_base is None and st["round_id"] is not None: # 這場第一輪
            self.round_base = st["round_id"]
        for p in players:
            self.people[p["id"]] = p # 記住每位玩家
        last = st["last_play"]
        self._show_give_up(st, players)
        active = st["active_player_id"]
        duel = bool(last and sum(p["connected"] and p["alive"] and p["card_count"] > 0 for p in players) == 1) # 最終對決：有上一手，而且只剩一人持牌
        round_no = (self.room_state or {}).get("round", 0) # 結算時 round_id 可能是 null，沿用上一個輪數
        if self.round_base is not None and st["round_id"] is not None:
            round_no = st["round_id"] - self.round_base + 1 # 第幾輪 (從 1 開始)
        self.room_state = dict(st, players=players, state=phase, turn_player_id=active, # 畫面使用的房間狀態
            target_card=st["target_rank"], must_challenge=duel, round=round_no,
            host_id=next((p["id"] for p in players if p["is_host"]), None),
            last_play=dict(last, count=last["card_count"]) if last else None)
        self.my_hand = pair["hand"]["cards"] # 我的手牌
        self.selected_ids.clear() # 狀態更新後清除選牌
        self.table.card_rects.clear()
        # 讀規則時若有人進房，繼續停在規則頁；開局則自動回牌桌
        if phase != "LOBBY" or self.screen_mode != "RULES":
            self.screen_mode = "LOBBY" if phase == "LOBBY" else "TABLE"
        if phase == "LOBBY":
            self._ready_for_rematch(players)
        if phase == "PLAYER_TURN":
            self.status_banner = "輪到你了" if active == self.my_id else f"等待 {self._name(active)} 行動"
            if duel:
                self.status_banner += "（最終對決）"
            if last:
                self.last_liar_summary = ""
                self.ui.assets.play("play") # 播放出牌音效
            if self.people.get(active, {}).get("is_bot"):
                # 連續 Bot 快照仍逐版畫出。已有後續事件時縮短普通回合的停留。
                self.resume_at = time.monotonic() + (0.08 if self.presentation else 0.45)

    def _ready_for_rematch(self, players):
        if not self.want_ready:
            return
        self.want_ready = False
        me = next((p for p in players if p["id"] == self.my_id), None)
        if me and not me["is_host"] and not me["ready"]:
            self.send({"type": "ready", "ready": True})

    def _show_give_up(self, state) -> bool:
        """放棄質疑沒有 reveal，所有座位都依 Server 公開結果播放同一段動畫。"""
        previous = self.room_state
        # 一般質疑已有翻牌動畫。略過斷線、跳版或單純換人造成的狀態變動。
        if (not previous or not previous["must_challenge"] or state["last_play"]
                or state["state_version"] != previous["state_version"] + 1
                or state["state_version"] == self.reveal_version
                or state["phase"] not in ("PLAYER_TURN", "GAME_OVER")):
            return False
        pid = previous["active_player_id"]
        before = next((p for p in previous["players"] if p["id"] == pid), None)
        after = next((p for p in state["players"] if p["player_id"] == pid), None)
        if (not before or not after or not before["alive"] or not after["connected"]
                or after["risk_stage"] != before["risk_stage"] + 1):
            return False

        # 只讀公開的風險格數與存活狀態，不看牌面，也不在客戶端抽籤。
        stage = after["risk_stage"]
        name = after["name"]
        self.roulette_anim = {
            "kind": "give_up", "start_time": time.monotonic(),
            "name": name, "stage": stage, "eliminated": not after["alive"],
            "game_over": state["phase"] == "GAME_OVER",
        }
        self.status_banner = f"【{name}】放棄質疑，本輪不翻牌"
        self.last_liar_summary = f"上回結果：【{name}】放棄質疑（不翻牌，風險 {stage}/{RISK_STAGES}）"
        return True

    # 用玩家 ID 查名字
    def _name(self, pid):
        return self.people.get(pid, {}).get("name", str(pid))

    # 收到質疑的翻牌結果，依版本播放判定動畫。
    def on_reveal(self, data):
        if data["state_version"] <= self.version: # 舊的結果，忽略
            return
        self.reveal_version = data["state_version"]
        loser = data["penalty_player_id"] # 接受處決的人
        caller, target = self._name(data["challenger_id"]), self._name(data["played_by"]) # 質疑者、被質疑者
        success = data["challenge_succeeded"] # 質疑成功 = 出牌者說謊
        cards = [c["rank"] for c in data["cards"]] # 翻開的牌面
        headline = f"【{caller}】抓【{target}】說謊 → {'抓謊成功！' if success else '抓謊失敗！'}"
        result = dict(loser_id=loser, loser_name=self._name(loser), is_dead=data["eliminated"], # 動畫使用的資料
                      call_success=success, revealed_cards=cards, headline=headline, caller_name=caller,
                      target_name=target, target_card=data["target_rank"], shots_fired=data["risk_stage"])
        self.ui.assets.play("liar") # 播放抓謊音效
        blood = None # 預設沒有血跡
        if data["eliminated"] and ui_module.REALISTIC_EFFECTS: # 有人淘汰 (而且有開啟寫實特效)
            blood = make_blood_overlay() # 產生全畫面的血跡遮罩
            self.dead_blood_marks[loser] = make_seat_blood_marks() # 在淘汰者的座位上留下血跡
        self.roulette_anim = dict(data=result, start_time=time.monotonic(), blood=blood) # 記下動畫資料和開始時間
        self.roulette_anim.update(prepare_aimed_gun(self.table.seat_index_of(loser))) # 算好槍的位置與方向 (也包含 seat_idx)
        self.last_liar_summary = f"上回結果：{headline}（翻牌：{', '.join(cards)}）"
        self.status_banner = headline

    # 收到：遊戲結束 → 整理結算表格
    def on_game_over(self, data):
        if data["state_version"] != self.version: # 不是目前這個版本的結算
            return
        winner = data["winner_id"]
        rows = []
        for stats in data["players"]: # 每位玩家的本場資料
            pid = stats["player_id"]
            row = self.people.get(pid, {}).copy() # 從見過的玩家資料開始
            row.update(stats, id=pid, name=self._name(pid), challenge_success=stats["challenges_won"])
            if not any(p["id"] == pid for p in self.room_state["players"]): # 已經不在房間
                row["left"] = True
            rows.append(row)
        self.game_summary = dict(winner_id=winner, rounds=data["rounds"], players=rows) # 結算表
        self.game_over_msg = f"遊戲結束！最終贏家是【{self._name(winner)}】！" if winner is not None else "本場結束，沒有贏家"
        self.status_banner = self.game_over_msg

    # 收到：規則問答 → 轉成規則畫面的章節格式
    def on_rule_result(self, data):
        sections = [{"heading": q["question"], "lines": [q["answer"]]} for q in data["items"]]
        if sections:
            self.rules.set_rules({"title": "規則問答", "sections": sections})

    # 收到：我的累計戰績
    def on_stats_result(self, data):
        self.stats_data = data

    # ---------------- 主迴圈 ----------------
    # 依照目前的畫面模式，回傳要顯示的畫面物件
    def current_screen(self):
        return {"MENU": self.menu, "RULES": self.rules, "LOBBY": self.lobby}.get(self.screen_mode, self.table) # 查表；都不是就是牌桌

    # 遊戲主迴圈：處理封包 → 處理滑鼠鍵盤 → 畫畫面，每秒 60 次
    def run(self):
        while True: # 一直執行，直到關閉視窗
            self.process_network_messages() # 1. 處理伺服器送來的封包
            for event in pygame.event.get(): # 2. 處理所有滑鼠、鍵盤事件
                if event.type == pygame.QUIT: # 按了視窗右上角的 X
                    self.net.close() # 關閉連線
                    pygame.quit() # 關閉 pygame
                    sys.exit() # 結束程式
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1: # 按下滑鼠左鍵
                    self.current_screen().handle_click(event.pos) # 交給目前的畫面處理點擊
                elif event.type == pygame.MOUSEWHEEL and self.screen_mode == "RULES": # 在規則畫面滾動滑鼠滾輪
                    self.rules.handle_wheel(event.y) # 捲動規則內容
                elif self.screen_mode == "MENU": # 在主選單的其他事件 (打字、輸入法、按鍵)
                    self.menu.handle_event(event) # 交給主選單處理

            self.current_screen().draw(self.screen) # 3. 畫出目前的畫面
            pygame.display.flip() # 把畫好的內容顯示到螢幕上
            self.clock.tick(FPS) # 控制速度，每秒最多 60 幀


# ============================================================
# 入口
# ============================================================
# 主程式：讀取啟動參數 (可帶伺服器 IP)，建立並執行遊戲
def main():
    parser = argparse.ArgumentParser(description="啟動遊戲的 Pygame Client")
    parser.add_argument("host", nargs="?", default=DEFAULT_HOST, help="預設伺服器 IP")
    parser.add_argument("port", nargs="?", type=int, default=DEFAULT_PORT, help="預設伺服器埠")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("伺服器埠必須介於 1 與 65535")
    LiarsBarApp(default_host=args.host, port=args.port).run()


if __name__ == "__main__": # 只有直接執行這個檔案時才會進來
    main() # 呼叫主程式

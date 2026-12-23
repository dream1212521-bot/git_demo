# -*- coding: utf-8 -*- # 設定檔案的編碼為 utf-8，這樣才不會出現中文亂碼
# 專題名稱：基於 TCP/IP 之多人連線欺騙策略卡牌遊戲 Liar's Bar
# 檔案功能：2D 遊戲介面 (pygame)。包含外觀設定、素材載入、按鈕輸入框等元件、判定特效，以及四個畫面
"""2D 介面（pygame）：外觀設定、素材載入、共用元件、特效，以及四個畫面
（主選單、規則、房間大廳、牌桌）。

素材檔名（放進 assets/ 就會自動使用，沒有就用程式繪製）：
    assets/cards/        Q、K、A、JOKER、back（牌背）
    assets/backgrounds/  menu（主選單、規則、大廳）、table（牌桌）
    assets/avatars/      player（真人）、bot（人機）
    assets/sounds/       play（出牌）、liar（抓謊）、click（風險判定）
"""
from __future__ import annotations # 讓型別標註 (例如 str | None) 在舊版 Python 也能使用

import json # 匯入 JSON 工具，用來讀取規則檔 rules.json

import os # 匯入作業系統工具，用來找素材檔案
import math # 匯入數學工具，用來計算槍口的角度 (三角函數)
import random # 匯入亂數工具，用來產生暱稱編號、血跡位置、畫面震動
import time # 匯入時間工具，用來計算動畫播放了幾秒

import pygame # 匯入 pygame 遊戲引擎，負責畫圖、文字、圖片、音效

from pathlib import Path
from sys import platform

from common.constants import DEFAULT_PORT, MAX_PLAYERS, MIN_PLAYERS, RISK_STAGES

# 從目前檔案定位專案，從 VS Code 或命令列啟動都可共用素材。
ROOT = Path(__file__).resolve().parents[1]
RULES_FILE = ROOT / "data" / "rules.json"
AVATARS_DIR = ROOT / "assets" / "avatars"
BACKGROUNDS_DIR = ROOT / "assets" / "backgrounds"
CARDS_DIR = ROOT / "assets" / "cards"
SOUNDS_DIR = ROOT / "assets" / "sounds"

# 畫面操作交給 client.py 包裝，沿用 A 的請求名稱。
MSG_ADD_BOT, MSG_REMOVE_BOT = "add_bot", "remove_bot"
MSG_JOIN, MSG_READY, MSG_START = "join", "ready", "start"


# ============================================================
# 外觀設定：視窗大小、顏色、座位位置
# ============================================================
WIDTH, HEIGHT = 1100, 760 # 視窗大小：寬 1100、高 760
FPS = 60 # 每秒畫 60 次 (畫面更新速率)

# 顏色（暗黑酒館風格）
BG_WOOD = (28, 18, 14) # 背景：深木頭色 (RGB = 紅, 綠, 藍，範圍 0～255)
TOP_BAR_BG = (18, 12, 10) # 頂部狀態列：更深的黑褐色
TABLE_FELT = (20, 68, 45) # 牌桌：深綠色絨布
TABLE_BORDER = (95, 60, 30) # 牌桌邊框：木頭棕色
GOLD = (235, 195, 90) # 金色 (標題、重點文字)
WHITE = (245, 245, 245) # 白色 (一般文字)
GRAY = (120, 120, 125) # 灰色 (停用的按鈕、提示文字)
DARK_PANEL = (38, 32, 30) # 深色面板 (座位框)
INPUT_BG = (48, 40, 38) # 輸入框底色
RED = (215, 50, 50) # 紅色 (退出、抓謊按鈕)
BLOOD_RED = (170, 10, 15) # 血紅色 (淘汰血跡)

BLUE = (50, 120, 210) # 藍色 (出牌按鈕、真人頭像)
GREEN = (42, 175, 90) # 綠色 (開始、成功)
PURPLE = (130, 75, 185) # 紫色 (加入房間、中階人機)
ORANGE = (210, 110, 40) # 橘色 (放棄質疑按鈕)
WARN = (255, 190, 120) # 淡橘色 (提示訊息)

BOT_COLOR = PURPLE # 人機的頭像顏色

# 牌桌座位（以「自己」為基準順時針）：下、右、上、左
SEAT_POSITIONS = [ # 四個座位框的中心點座標
    (150, HEIGHT - 82),               # 下方（自己）
    (WIDTH - 108, HEIGHT // 2 - 10),  # 右方
    (WIDTH // 2, 106),                # 上方
    (108, HEIGHT // 2 - 10),          # 左方
]
TABLE_RECT = (185, 165, WIDTH - 370, HEIGHT - 345) # 綠色牌桌的位置與大小 (x, y, 寬, 高)


RISK_COLORS = [(90, 170, 90), (150, 185, 70), (210, 190, 60), (225, 150, 50), (225, 100, 45), (215, 50, 50)] # 風險指示器 6 格的顏色：綠 → 紅
TABLE_CENTER = (WIDTH // 2, 372) # 牌桌中心點 (槍會從這裡滑出去)
GUN_DISTANCE = 120 # 槍離受罰者座位中心的距離
GUN_SCALE = 0.7 # 槍的大小
REALISTIC_EFFECTS = True # 是否顯示槍、血跡與畫面震動 (預設開啟；改成 False 就只顯示六階段風險指示器)
ROULETTE_DURATION = 3.6 # 開槍動畫總長（秒）
FIRE_TIME = 1.3 # 第幾秒扣下板機


# ============================================================
# 素材載入：assets/ 有圖片或音效就用，沒有回傳 None
# ============================================================
IMAGE_EXTS = (".png", ".jpg", ".jpeg") # 支援的圖片副檔名
SOUND_EXTS = (".wav", ".ogg", ".mp3") # 支援的音效副檔名
FOLDERS = {"cards": CARDS_DIR, "backgrounds": BACKGROUNDS_DIR, "avatars": AVATARS_DIR} # 素材種類對應的資料夾


# 在資料夾裡找某個名字的檔案 (依序試每種副檔名)
def _find(folder: str, name: str, exts) -> str | None:
    for ext in exts: # 逐一嘗試副檔名，例如 Q.png、Q.jpg
        path = os.path.join(folder, name + ext) # 組出完整路徑
        if os.path.isfile(path): # 檔案存在
            return path # 回傳路徑
    return None # 都找不到就回傳 None


# Assets(類別)：素材管理員，載入過的圖片和音效會記住，不用每次重新讀檔
class Assets:
    # 初始化：準備快取，並嘗試啟動音效功能
    def __init__(self):
        self._images: dict = {} # 圖片快取 {(種類, 名稱, 大小): 圖片}
        self._sounds: dict = {} # 音效快取 {名稱: 音效}
        try:
            pygame.mixer.init() # 啟動 pygame 的音效功能
            self.sound_ok = True # 音效可以用
        except Exception: # 電腦沒有音效裝置
            self.sound_ok = False  # 沒有音效裝置也能玩

    # 取得一張圖片 (可以指定縮放大小)
    def image(self, category: str, name: str, size=None):
        """category：cards / backgrounds / avatars；找不到檔案回傳 None"""
        key = (category, name, size) # 快取用的鑰匙
        if key in self._images: # 之前載入過
            return self._images[key] # 直接回傳，不用再讀檔
        surf = None # 預設沒有圖片
        path = _find(FOLDERS[category], name, IMAGE_EXTS) # 找檔案
        if path: # 找到了
            try:
                surf = pygame.image.load(path).convert_alpha() # 讀取圖片；convert_alpha 轉成適合畫面的格式 (保留透明背景)
                if size: # 有指定大小
                    surf = pygame.transform.smoothscale(surf, size) # 平滑縮放到指定大小
            except Exception: # 圖片壞掉讀不了
                surf = None # 當作沒有圖片
        self._images[key] = surf # 記到快取 (沒有圖片也記，下次就不用再找)
        return surf # 回傳圖片 (或 None)

    # 播放一個音效
    def play(self, name: str):
        """播放 assets/sounds/<name> 音效，沒有檔案就安靜略過"""
        if not self.sound_ok: # 音效功能沒有啟動
            return # 不播
        if name not in self._sounds: # 這個音效還沒載入過
            path = _find(SOUNDS_DIR, name, SOUND_EXTS) # 找音效檔
            try:
                self._sounds[name] = pygame.mixer.Sound(path) if path else None # 有檔案就載入，沒有就記 None
            except Exception: # 音效檔壞掉
                self._sounds[name] = None
        snd = self._sounds[name] # 取出音效
        if snd: # 有音效
            snd.play() # 播放


# ============================================================
# 共用元件：字型、文字快取、按鈕、輸入框、頭像
# ============================================================
def _direct_font_candidates(bold: bool):
    if platform == "win32":
        windows = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
        directories = [Path(windows) / "Fonts"]
        local = os.environ.get("LOCALAPPDATA")
        if local:
            directories.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
        families = (
            (("msjhbd.ttc", "msjhbd.ttf"), ("msjh.ttc", "msjh.ttf")),
            (("NotoSansCJKtc-Bold.otf", "NotoSansTC-Bold.ttf"),
             ("NotoSansCJKtc-Regular.otf", "NotoSansTC-Regular.ttf", "NotoSansTC[wght].ttf")),
            ((), ("mingliu.ttc", "msyh.ttc", "simhei.ttf")),
        )
    elif platform.startswith("linux"):
        directories = [Path("/usr/share/fonts") / directory for directory in (
            "opentype/noto", "truetype/noto", "noto-cjk", "google-noto-cjk",
        )]
        families = (
            (("NotoSansCJKtc-Bold.otf", "NotoSansCJK-Bold.ttc"),
             ("NotoSansCJKtc-Regular.otf", "NotoSansCJK-Regular.ttc")),
        )
    else:
        return

    for bold_files, regular_files in families:
        for files, synthetic_bold in ((bold_files if bold else (), False), (regular_files, bold)):
            for directory in directories:
                for filename in files:
                    yield directory / filename, synthetic_bold


def _load_font_file(path: Path, size: int):
    try:
        if path.is_file():
            font = pygame.font.Font(str(path), size)
            # 量測文字會驗證 SDL_ttf 是否成功開啟字型。
            if font.size(" ")[1] > 0:
                return font
    except (OSError, ValueError, pygame.error):
        # 無法讀取或解析時，交給下一個字型候選。
        pass
    return None


def get_cjk_font(size: int, bold: bool = False):
    """優先使用繁體中文字型，最後直接載入 Pygame 隨附字型。"""
    # Windows 的 Pygame 系統字型列舉可能因整數型別的登錄值拋出 TypeError。
    if platform != "win32":
        for name in ("PingFang TC", "Noto Sans CJK TC", "Noto Sans TC", "SimHei"):
            try:
                path = pygame.font.match_font(name, bold=bold)
            except (OSError, TypeError, ValueError, pygame.error):
                break
            if path:
                font = _load_font_file(Path(path), size)
                if font is not None:
                    return font

    for path, synthetic_bold in _direct_font_candidates(bold):
        font = _load_font_file(path, size)
        if font is not None:
            if synthetic_bold:
                font.set_bold(True)
            return font

    font = pygame.font.Font(None, size)
    font.set_bold(bold)
    return font


# 讀取剪貼簿的文字 (讓暱稱可以用 Ctrl+V 貼上)
def get_clipboard_text() -> str:
    """優先用 pygame 內建剪貼簿，失敗才退回 tkinter"""
    try:
        if not pygame.scrap.get_init(): # pygame 的剪貼簿功能還沒啟動
            pygame.scrap.init() # 啟動它
        if hasattr(pygame.scrap, "get_text"): # 新版 pygame 才有 get_text
            text = pygame.scrap.get_text() # 讀取剪貼簿文字
            if text: # 有讀到
                return text
    except Exception: # pygame 剪貼簿失敗
        pass # 改用下面的方法
    try:
        import tkinter as tk # 只有需要時才匯入 tkinter (視窗工具箱)
        root = tk.Tk() # 建立一個隱藏的 tkinter 視窗
        root.withdraw() # 把視窗藏起來
        text = root.clipboard_get() # 讀取剪貼簿
        root.destroy() # 關閉這個隱藏視窗
        return text
    except Exception: # 剪貼簿是空的或讀不了
        return "" # 回傳空字串


# UI(類別)：所有畫面共用的繪圖工具箱
class UI:
    """字型、素材與常用繪圖函式，所有畫面共用一份"""

    # 初始化：載入素材管理員和五種大小的字型
    def __init__(self):
        self.assets = Assets() # 素材管理員
        self.font_xs = get_cjk_font(15) # 特小字
        self.font_sm = get_cjk_font(18) # 小字
        self.font_md = get_cjk_font(23, bold=True) # 中字 (粗體)
        self.font_lg = get_cjk_font(33, bold=True) # 大字 (粗體)
        self.font_xl = get_cjk_font(46, bold=True) # 特大字 (粗體)
        self._cache: dict = {} # 文字圖片快取

    # 把文字變成圖片 (同樣的字只做一次，節省效能)
    def text(self, font, s: str, color) -> pygame.Surface:
        """文字渲染快取：同樣的字不用每一幀重新渲染"""
        key = (id(font), s, color) # 用 (字型, 文字, 顏色) 當快取鑰匙
        surf = self._cache.get(key) # 查快取
        if surf is None: # 沒做過
            if len(self._cache) > 600: # 快取太多了
                self._cache.clear() # 清空，避免吃太多記憶體
            surf = font.render(s, True, color) # 把文字畫成圖片；True=反鋸齒 (邊緣比較平滑)
            self._cache[key] = surf # 存進快取
        return surf # 回傳文字圖片

    # 把圖片畫在指定的中心點上 (置中對齊)
    @staticmethod # 靜態方法：不需要用到 self
    def blit_center(surface, surf, center):
        surface.blit(surf, (center[0] - surf.get_width() // 2, center[1] - surf.get_height() // 2)) # 左上角 = 中心點 - 寬高的一半

    # 畫一個按鈕 (圓角色塊 + 置中白字)
    def button(self, surface, rect, label, color, font=None):
        pygame.draw.rect(surface, color, rect, border_radius=10) # 畫圓角矩形
        self.blit_center(surface, self.text(font or self.font_md, label, WHITE), rect.center) # 按鈕文字放中間

    # 畫一個輸入框 (正在輸入時邊框變金色)
    def input_box(self, surface, rect, text: str, active: bool, composing: str = "", placeholder: str = ""):
        pygame.draw.rect(surface, INPUT_BG, rect, border_radius=8) # 輸入框底色
        pygame.draw.rect(surface, GOLD if active else GRAY, rect, 2 if active else 1, border_radius=8) # 邊框：選中時金色粗框，否則灰色細框
        display_str = text # 要顯示的文字
        if active and composing: # 正在用中文輸入法組字
            display_str += f"[{composing}]" # 把還沒選定的字放在括號裡顯示
        if display_str: # 有文字
            surf = self.text(self.font_md, display_str, WHITE) # 白色文字
        else: # 沒有文字
            surf = self.text(self.font_sm, placeholder, GRAY) # 顯示灰色的提示文字
        surface.blit(surf, (rect.x + 14, rect.centery - surf.get_height() // 2)) # 文字靠左、垂直置中

    # 畫六階段風險指示器 (非寫實)：6 個格子，已經判定過的格子由綠到紅點亮
    def risk_meter(self, surface, rect, stage: int, flash: int | None = None):
        gap = 3 # 格子之間的間距
        w = (rect.width - gap * (RISK_STAGES - 1)) // RISK_STAGES # 每一格的寬度
        for i in range(RISK_STAGES): # 逐格畫
            cell = pygame.Rect(rect.x + i * (w + gap), rect.y, w, rect.height) # 這一格的位置
            if i < stage: # 已經判定過的格子
                col = RISK_COLORS[i] # 依序由綠到紅
                if i == flash and int(time.time() * 8) % 2 == 0: # 剛點亮的那一格會閃爍
                    col = WHITE
            else: # 還沒用到的格子
                col = (60, 52, 48)
            pygame.draw.rect(surface, col, cell, border_radius=3)

    # 畫玩家頭像
    def avatar(self, surface, p: dict, center, radius: int):
        """頭像：有 assets/avatars 圖片就用圖片；否則真人藍色顯示名字首字、人機紫色顯示 AI"""
        name = "bot" if p["is_bot"] else "player" # 人機用 bot 當檔名，真人用 player
        img = self.assets.image("avatars", name, (radius * 2, radius * 2)) # 嘗試載入頭像圖片
        if img: # 有頭像圖片
            surface.blit(img, (center[0] - radius, center[1] - radius)) # 畫圖片
            if not p.get("alive", True): # 已淘汰
                pygame.draw.circle(surface, GRAY, center, radius, 3) # 加一圈灰框
            return
        if not p.get("alive", True): # 沒有圖片，而且已淘汰
            col, label = GRAY, ("AI" if p["is_bot"] else p["name"][:1].upper()) # 灰色圓圈
        elif p["is_bot"]: # 人機
            col, label = BOT_COLOR, "AI" # 紫色圓圈，寫「AI」
        else: # 真人
            col, label = BLUE, p["name"][:1].upper() # 藍色圓圈，寫名字第一個字
        pygame.draw.circle(surface, col, center, radius) # 畫圓形頭像
        self.blit_center(surface, self.text(self.font_sm, label, WHITE), center) # 圓圈中間寫字


# ============================================================


# ============================================================
FIELDS = ["NICKNAME", "SERVER_IP", "ROOM_CODE"] # 三個輸入框：暱稱、伺服器 IP、房號 (按 Tab 依這個順序切換)


# ============================================================
# 特效：左輪手槍、槍口對準受罰者、血跡
# ============================================================
# 用簡單的方塊和多邊形畫出一把左輪手槍 (槍口朝右)
def draw_revolver(surface, cx, cy, muzzle_flash=False):
    """以 (cx, cy) 為基準畫一把槍口朝右的左輪"""
    x, y = cx, cy # 槍的基準點
    pygame.draw.rect(surface, (85, 90, 98), (x - 10, y - 22, 115, 22), border_radius=4) # 槍管 (灰色長方形)
    pygame.draw.rect(surface, (50, 54, 60), (x + 15, y - 26, 85, 6)) # 槍管上方的深色條紋
    pygame.draw.rect(surface, (115, 120, 128), (x - 45, y - 24, 42, 34), border_radius=6) # 轉輪 (彈巢)
    for cy_off in (-16, -6, 4): # 在轉輪上畫三條橫線
        pygame.draw.line(surface, (55, 58, 65), (x - 42, y + cy_off), (x - 6, y + cy_off), 2) # 彈巢的紋路
    pygame.draw.polygon(surface, (70, 74, 82), [(x - 60, y - 20), (x - 42, y - 20), (x - 42, y + 18), (x - 75, y + 18)]) # 槍身後段
    pygame.draw.polygon(surface, (115, 65, 35), [(x - 75, y + 12), (x - 46, y + 14), (x - 62, y + 72), (x - 96, y + 66)]) # 木頭握把 (棕色)
    pygame.draw.circle(surface, (60, 64, 70), (x - 30, y + 20), 14, 3) # 扳機護圈 (空心圓)

    if muzzle_flash: # 要畫槍口火光 (中彈的那一瞬間)
        fx, fy = x + 110, y - 11 # 火光位置在槍口前方
        pts = [ # 火光的星形頂點
            (fx, fy - 32), (fx + 18, fy - 12), (fx + 55, fy - 18),
            (fx + 28, fy), (fx + 55, fy + 18), (fx + 18, fy + 12), (fx, fy + 32),
            (fx - 8, fy),
        ]
        pygame.draw.polygon(surface, (255, 215, 50), pts) # 畫黃色火光
        pygame.draw.circle(surface, (255, 255, 220), (fx + 10, fy), 14) # 中間畫一個亮白色的圓


# 計算槍要出現在哪裡、要轉幾度才會對準受罰者 (動畫開始時算一次)
def prepare_aimed_gun(seat_idx) -> dict:
    """
    算好槍的位置與角度，並先轉好圖（不必每一幀重新旋轉）。
    seat_idx：受罰者座位（0 下、1 右、2 上、3 左），None 代表已離開房間
    """
    if seat_idx is None: # 受罰者已經離開房間
        seat = (TABLE_CENTER[0], TABLE_CENTER[1] - 200) # 就假裝他在牌桌上方
    else:
        seat = SEAT_POSITIONS[seat_idx] # 受罰者座位的中心點
    dx, dy = TABLE_CENTER[0] - seat[0], TABLE_CENTER[1] - seat[1] # 從座位指向牌桌中心的向量
    dist = math.hypot(dx, dy) or 1.0 # 向量長度 (畢氏定理)；避免變成 0
    ux, uy = dx / dist, dy / dist # 座位 → 牌桌中央的方向，再變成長度 1 的方向向量
    gun_pos = (seat[0] + ux * GUN_DISTANCE, seat[1] + uy * GUN_DISTANCE) # 槍放在座位往牌桌方向 120 像素的地方

    # 槍口方向 = 從槍指回受罰者（-ux, -uy）；pygame 旋轉是逆時針、螢幕 y 軸朝下
    angle = math.degrees(math.atan2(uy, -ux)) # atan2 算出角度 (弧度)，再轉成度數
    point_left = -ux < -1e-6 # 槍口是不是朝左 (朝左時圖片要翻轉，不然握把會朝上)

    # 畫一把槍並轉到正確角度 (flash=是否有火光)
    def make(flash: bool):
        base = pygame.Surface((300, 160), pygame.SRCALPHA) # 建立一張透明的畫布；SRCALPHA=支援透明
        draw_revolver(base, 110, 60, muzzle_flash=flash) # 在畫布上畫一把槍口朝右的槍
        base = pygame.transform.smoothscale(base, (int(300 * GUN_SCALE), int(160 * GUN_SCALE))) # 縮小到 0.7 倍
        if point_left: # 槍口朝左
            base = pygame.transform.flip(base, False, True)  # 朝左時上下翻轉，握把才會在下面
        return pygame.transform.rotate(base, angle) # 旋轉到對準受罰者的角度

    return { # 回傳動畫需要的資料
        "seat_idx": seat_idx, # 受罰者座位
        "gun_pos": gun_pos, # 槍的最終位置
        "gun_dir": (ux, uy), # 方向 (後座力往這個方向彈)
        "gun_img": make(False), # 沒有火光的槍
        "gun_img_flash": make(True), # 有火光的槍
    }


# 每一幀畫出槍 (包含滑入、顫抖、後座力)
def draw_aimed_gun(canvas, anim: dict, elapsed: float):
    ux, uy = anim["gun_dir"] # 方向
    gx, gy = anim["gun_pos"] # 最終位置
    # 0~0.35 秒：槍從牌桌中央滑到受罰者面前
    t = min(1.0, elapsed / 0.35) # 滑入的進度 (0 到 1)
    ease = 1 - (1 - t) ** 3 # 緩動效果：一開始快、快到時變慢，看起來比較自然
    x = TABLE_CENTER[0] + (gx - TABLE_CENTER[0]) * ease # 目前的 x 座標
    y = TABLE_CENTER[1] + (gy - TABLE_CENTER[1]) * ease # 目前的 y 座標

    fired = elapsed >= FIRE_TIME # 是否已經扣下板機 (1.3 秒)
    if fired and elapsed < FIRE_TIME + 0.25: # 開槍後的 0.25 秒內
        back = 22  # 後座力：往遠離受罰者的方向彈開
    elif not fired and t >= 1.0: # 已經就定位、還沒開槍
        back = math.sin(elapsed * 32) * 2 # 扣板機前的顫抖：用正弦波左右晃動
    else:
        back = 0 # 其他時候不動
    x += ux * back # 套用後座力或顫抖
    y += uy * back

    flash = fired and elapsed < FIRE_TIME + 0.25 and anim["data"]["is_dead"] # 中彈的那一瞬間才有火光
    img = anim["gun_img_flash"] if flash else anim["gun_img"] # 選用有火光或沒火光的圖
    canvas.blit(img, (int(x - img.get_width() / 2), int(y - img.get_height() / 2))) # 以 (x, y) 為中心畫出槍


# 產生中彈時全畫面的血跡遮罩
def make_blood_overlay() -> pygame.Surface:
    """中彈時整個畫面的血跡遮罩（只在動畫開始時畫一次）"""
    blood = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA) # 建立和視窗一樣大的透明畫布
    blood.fill((140, 0, 0, 95)) # 塗一層半透明的紅色 (第 4 個數字 95 是透明度)
    for _ in range(30): # 隨機畫 30 個血點
        dx, dy, r = random.randint(-130, 130), random.randint(-95, 95), random.randint(14, 52) # 隨機位置和大小
        pygame.draw.circle(blood, (175, 10, 15, 185), (WIDTH // 2 + dx * 3, HEIGHT // 2 + dy * 2), r) # 畫血點
    return blood # 回傳血跡遮罩


# 產生淘汰者座位上的血跡位置
def make_seat_blood_marks() -> list:
    """淘汰者座位上留下的血跡點"""
    return [(random.randint(-35, 35), random.randint(-35, 35), random.randint(6, 18)) for _ in range(12)] # 12 個 (x 偏移, y 偏移, 半徑)


# ============================================================
# 畫面 1：主選單
# ============================================================
FIELDS = ["NICKNAME", "SERVER_IP", "ROOM_CODE"] # 三個輸入框：暱稱、伺服器 IP、房號 (按 Tab 依這個順序切換)


# MenuScreen(類別)：主選單畫面
# MenuScreen(類別)：主選單畫面
class MenuScreen:
    # 初始化：輸入框內容與所有按鈕的位置
    def __init__(self, app, default_host: str):
        self.app = app # 記住整個程式 (才能讀寫遊戲狀態)
        self.nickname = "" # 暱稱輸入框的內容
        self.server_ip = default_host # 伺服器 IP 輸入框的內容 (預設 127.0.0.1)
        self.room_code = "" # 房號輸入框的內容
        self.ime_composing = "" # 中文輸入法正在組字的內容
        self.active_input = "NICKNAME" # 目前正在打字的輸入框

        left = WIDTH // 2 - 220 # 所有元件的左邊界 (置中)
        self.rect_nick = pygame.Rect(left, 165, 440, 44) # 暱稱輸入框的位置 (x, y, 寬, 高)
        self.rect_ip = pygame.Rect(left, 245, 440, 44) # IP 輸入框
        self.btn_create_room = pygame.Rect(left, 330, 440, 52) # 建立房間按鈕
        self.rect_room_code = pygame.Rect(left, 410, 220, 50) # 房號輸入框
        self.btn_join_room = pygame.Rect(WIDTH // 2 + 15, 410, 205, 50) # 加入房間按鈕
        self.btn_rules = pygame.Rect(WIDTH - 170, 20, 150, 40) # 右上角的規則按鈕
        self.btn_quit = pygame.Rect(20, 20, 150, 40) # 左上角的離開遊戲按鈕
        self.set_active_input("NICKNAME") # 一開始先在暱稱框打字

    # ---------------- 動作 ----------------
    # 取得暱稱 (沒填就隨機產生一個)
    def player_name(self, fallback_prefix: str) -> str:
        return self.nickname.strip() or f"{fallback_prefix}{random.randint(10, 99)}" # 例如「玩家37」

    # 按下「建立房間」
    def action_create_room(self):
        self.app.connect_and_send({"type": MSG_JOIN, "name": self.player_name("房主"), "room_id": ""}) # 送出加入遊戲 (房號留空 = 建立新房間)

    # 按下「輸入房號加入」
    def action_join_room(self):
        code = self.room_code.strip() # 取出房號
        if len(code) != 4 or not code.isascii() or not code.isdigit():
            self.app.status_banner = "請先輸入 4 位數房號再按加入！" # 提示
            return
        self.app.connect_and_send({"type": MSG_JOIN, "name": self.player_name("玩家"), "room_id": code}) # 送出加入遊戲 (帶房號 = 加入那個房間)

    # ---------------- 文字輸入 ----------------
    # 依輸入框名稱取得它的位置
    def field_rect(self, key: str):
        return {"NICKNAME": self.rect_nick, "SERVER_IP": self.rect_ip, "ROOM_CODE": self.rect_room_code}[key] # 查表

    # 切換目前要打字的輸入框
    def set_active_input(self, key: str):
        self.active_input = key # 記住目前的輸入框
        self.ime_composing = "" # 清掉輸入法組字中的內容
        try:
            pygame.key.set_text_input_rect(self.field_rect(key))  # 中文輸入法選字框跟著輸入框
        except Exception: # 舊版 pygame 沒有這個功能
            pass

    # 把打的字加到目前的輸入框
    def append_text(self, s: str):
        if self.active_input == "NICKNAME": # 暱稱
            self.nickname = (self.nickname + s)[:12] # 最多 12 個字
        elif self.active_input == "SERVER_IP": # 伺服器 IP 輸入框
            self.server_ip = (self.server_ip + s.strip())[:32] # 去掉空白，最多 32 個字
        elif self.active_input == "ROOM_CODE": # 房號
            digits = "".join(ch for ch in s if ch.isascii() and ch.isdigit()) # 只保留數字
            self.room_code = (self.room_code + digits)[:4] # 最多 4 碼

    # 刪除目前輸入框的最後一個字
    def backspace(self):
        if self.active_input == "NICKNAME":
            self.nickname = self.nickname[:-1] # [:-1] = 去掉最後一個字
        elif self.active_input == "SERVER_IP":
            self.server_ip = self.server_ip[:-1]
        elif self.active_input == "ROOM_CODE":
            self.room_code = self.room_code[:-1]

    # 處理鍵盤和輸入法事件
    def handle_event(self, event):
        if event.type == pygame.TEXTEDITING: # 中文輸入法正在組字 (還沒按空白選字)
            self.ime_composing = event.text # 記下組字中的內容
        elif event.type == pygame.TEXTINPUT: # 確定輸入了文字
            self.ime_composing = "" # 組字結束
            self.append_text(event.text) # 加到輸入框
        elif event.type == pygame.KEYDOWN: # 按下特殊按鍵
            self.handle_key(event)

    # 處理特殊按鍵 (Ctrl+V、Backspace、Tab、Enter)
    def handle_key(self, event):
        if self.ime_composing: # 正在用輸入法組字
            return  # 中文輸入法組字中，交給輸入法處理
        if event.key == pygame.K_v and (event.mod & pygame.KMOD_CTRL): # Ctrl+V 貼上
            clip = get_clipboard_text().strip() # 讀取剪貼簿
            if clip:
                self.append_text(clip) # 貼到輸入框
        elif event.key == pygame.K_BACKSPACE: # 退格鍵
            self.backspace() # 刪一個字
        elif event.key == pygame.K_TAB: # Tab 鍵
            self.set_active_input(FIELDS[(FIELDS.index(self.active_input) + 1) % len(FIELDS)]) # 切換到下一個輸入框 (最後一個會繞回第一個)
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER): # Enter 鍵 (含數字鍵盤的 Enter)
            if self.active_input == "ROOM_CODE": # 在房號框按 Enter
                self.action_join_room() # 加入房間
            else: # 在其他框按 Enter
                self.action_create_room() # 建立房間

    # 處理滑鼠點擊
    def handle_click(self, pos):
        for key in FIELDS: # 先檢查是不是點到輸入框
            if self.field_rect(key).collidepoint(pos): # collidepoint = 這個點在不在框框裡面
                self.set_active_input(key) # 切換到那個輸入框
                return
        if self.btn_rules.collidepoint(pos): # 點到規則
            self.app.open_rules()
        elif self.btn_quit.collidepoint(pos): # 點到離開遊戲
            self.app.quit_game()
        elif self.btn_create_room.collidepoint(pos): # 點到建立房間
            self.action_create_room()
        elif self.btn_join_room.collidepoint(pos): # 點到加入房間
            self.action_join_room()

    # ---------------- 繪圖 ----------------
    # 畫出主選單
    def draw(self, scr):
        ui = self.app.ui # 取得繪圖工具箱
        bg = ui.assets.image("backgrounds", "menu", (scr.get_width(), scr.get_height())) # 嘗試載入背景圖
        if bg: # 有背景圖
            scr.blit(bg, (0, 0)) # 畫背景圖
        else: # 沒有
            scr.fill(BG_WOOD) # 塗滿深木頭色
        ui.blit_center(scr, ui.text(ui.font_xl, "LIAR'S BAR  謊言酒吧", GOLD), (WIDTH // 2, 80)) # 遊戲標題
        ui.button(scr, self.btn_rules, "規則", (95, 60, 30), ui.font_sm) # 規則按鈕
        ui.button(scr, self.btn_quit, "離開遊戲", RED, ui.font_sm) # 離開遊戲按鈕

        scr.blit(ui.text(ui.font_sm, "玩家暱稱（支援中文輸入法 / Ctrl+V 貼上，留空自動隨機）：", WHITE), # 暱稱標籤
                 (self.rect_nick.x, self.rect_nick.y - 26)) # 放在輸入框上方
        ui.input_box(scr, self.rect_nick, self.nickname, self.active_input == "NICKNAME", # 暱稱輸入框
                     self.ime_composing, "點此輸入你的暱稱（支援中文）...")

        scr.blit(ui.text(ui.font_sm, "伺服器 IP（本機填 127.0.0.1；Port 預設 1060，要改可寫成 IP:Port）：", WHITE), # IP 標籤
                 (self.rect_ip.x, self.rect_ip.y - 26))
        ui.input_box(scr, self.rect_ip, self.server_ip, self.active_input == "SERVER_IP", # IP 輸入框
                     self.ime_composing, "127.0.0.1")

        busy = self.app.connecting # 是否正在連線中 (連線中按鈕變灰)
        ui.button(scr, self.btn_create_room, "建立房間（取得房號 / 可加人機補位）", GRAY if busy else BLUE) # 建立房間按鈕
        ui.input_box(scr, self.rect_room_code, self.room_code, self.active_input == "ROOM_CODE", # 房號輸入框
                     self.ime_composing, "輸入 4 位房號")
        ui.button(scr, self.btn_join_room, "輸入房號加入", GRAY if busy else PURPLE) # 加入房間按鈕

        ui.blit_center(scr, ui.text(ui.font_sm, self.app.status_banner, WARN), (WIDTH // 2, 510)) # 狀態提示 (例如「正在連線…」「無法連線…」)
        ui.blit_center(scr, ui.text(ui.font_xs, "提示：Tab 切換輸入框；跟朋友連線時，把「伺服器 IP」與「4 位房號」告訴朋友即可。", GRAY), # 底部操作提示
                       (WIDTH // 2, 640))


# ============================================================
# 畫面 2：規則（讀取 data/rules.json，內容為《遊戲規則書》）
# ============================================================
# 檢查規則資料格式 (要有 sections 章節清單)
def rules_ok(data) -> bool:
    return isinstance(data, dict) and (isinstance(data.get("sections"), list) or isinstance(data.get("items"), list)) # 章節格式或問答格式都可以


# 統一轉成畫面使用的章節格式：問答格式 {"items": [{"question", "answer"}]} 每題變成一節
def normalize_rules(data: dict) -> dict:
    if isinstance(data.get("sections"), list): # 本來就是章節格式
        return data
    return {"title": "規則問答", "sections": [{"heading": it.get("question", ""), "lines": [it.get("answer", "")]} # 標題放問題，內容放答案
                                         for it in data["items"] if isinstance(it, dict)]}


# 讀取規則檔
def load_rules(path: str = RULES_FILE) -> dict:
    try:
        with open(path, encoding="utf-8") as f: # 用 utf-8 打開 rules.json
            data = json.load(f) # 把 JSON 讀成 Python 字典
        if rules_ok(data): # 格式正確就回傳
            return normalize_rules(data)
    except (OSError, ValueError): # 檔案不存在或格式壞掉
        pass
    return {"title": "遊戲規則", "sections": [{"heading": "找不到規則檔", "lines": [f"請確認 {path} 存在且格式正確。"]}]} # 讀不到時顯示提示，不讓程式當掉


# 把長句子切成好幾行，每行不超過指定寬度
def wrap_text(font, text: str, max_width: int) -> list:
    """中文逐字換行"""
    lines, line = [], "" # lines=切好的所有行，line=正在組的這一行
    for ch in text: # 一個字一個字加
        if font.size(line + ch)[0] > max_width and line: # 加上這個字會超出寬度
            lines.append(line) # 這一行結束
            line = ch # 這個字放到下一行開頭
        else:
            line += ch # 還放得下，繼續加
    if line: # 最後剩下的字
        lines.append(line) # 也要加進去
    return lines # 回傳所有行


# RulesScreen(類別)：規則畫面 (可用滑鼠滾輪捲動)
class RulesScreen:
    # 初始化
    def __init__(self, app):
        self.app = app # 記住整個程式
        self.rules = load_rules() # 讀取規則
        self.scroll = 0 # 目前捲動到哪裡 (像素)
        self.btn_back = pygame.Rect(24, 14, 120, 38) # 左上角的返回按鈕
        self.view = pygame.Rect(WIDTH // 2 - 380, 90, 760, HEIGHT - 120) # 顯示規則的區域
        self._content = None # 預先排好版的長圖：把所有規則先畫成一張長圖，捲動時只顯示其中一段

    # 換成伺服器送來的規則 (回覆 rule_query)
    def set_rules(self, rules):
        if rules_ok(rules): # 格式正確才換
            self.rules = normalize_rules(rules)
            self._content = None # 重新排版

    # 打開規則畫面時呼叫
    def open(self):
        self.rules = load_rules() # 每次打開都重新讀，改了 JSON 不用重開遊戲
        self._content = None # 清掉舊的排版
        self.scroll = 0 # 捲回最上面

    # 把所有規則排版畫成一張長圖
    def build_content(self):
        ui = self.app.ui # 繪圖工具箱
        width = self.view.width - 40 # 可用寬度 (留左右邊距)
        rows = [] # 排好的每一行：(字型, 文字, 顏色, 左邊位置, 行高)
        for sec in self.rules["sections"]: # 逐章處理
            for ln in wrap_text(ui.font_md, sec.get("heading", ""), width): # 章節標題用金色大字
                rows.append((ui.font_md, ln, GOLD, 20, 34))
            indent = 40 # 一般內容的縮排
            for item in sec.get("lines", []): # 章節裡的每一行
                if isinstance(item, dict): # {"sub": "..."} = 小標題 (例如「情況 A」)
                    for ln in wrap_text(ui.font_sm, item.get("sub", ""), width - 20):
                        rows.append((ui.font_sm, ln, WARN, 40, 28))
                    indent = 60 # 小標題底下的內容再縮排一點
                else: # 一般文字
                    for ln in wrap_text(ui.font_sm, str(item), width - indent + 20):
                        rows.append((ui.font_sm, ln, WHITE, indent, 26))
            rows.append((None, "", WHITE, 0, 18)) # 每章之間多空一點
        total = sum(r[4] for r in rows) + 20 # 算出全部內容的總高度
        surf = pygame.Surface((self.view.width, max(total, self.view.height)), pygame.SRCALPHA) # 建立一張夠高的透明畫布
        y = 10 # 從上面 10 像素開始寫
        for font, text, color, x, h in rows: # 逐行畫
            if font: # 空白行不用畫
                surf.blit(ui.text(font, text, color), (x, y))
            y += h # 往下一行
        self._content = surf # 記住排好的長圖

    # 滑鼠滾輪捲動
    def handle_wheel(self, dy: int):
        if self._content is None: # 還沒排版
            return
        max_scroll = max(0, self._content.get_height() - self.view.height) # 最多能捲多遠
        self.scroll = max(0, min(max_scroll, self.scroll - dy * 40)) # 每格滾輪捲 40 像素，限制在 0 到最大值之間

    # 處理點擊
    def handle_click(self, pos):
        if self.btn_back.collidepoint(pos): # 點到返回按鈕
            self.app.screen_mode = getattr(self.app, "rules_back_to", "MENU") # 回到打開規則前的畫面

    # 畫出規則畫面
    def draw(self, scr):
        ui = self.app.ui # 繪圖工具箱
        bg = ui.assets.image("backgrounds", "menu", (scr.get_width(), scr.get_height())) # 嘗試載入背景圖
        if bg:
            scr.blit(bg, (0, 0))
        else:
            scr.fill(BG_WOOD) # 沒有背景圖就塗深木頭色
        ui.button(scr, self.btn_back, "← 返回", RED, ui.font_sm) # 返回按鈕
        ui.blit_center(scr, ui.text(ui.font_lg, self.rules.get("title", "遊戲規則"), GOLD), (WIDTH // 2, 50)) # 標題

        if self._content is None: # 還沒排版
            self.build_content() # 先排版
        pygame.draw.rect(scr, DARK_PANEL, self.view, border_radius=12) # 內容區的深色底
        pygame.draw.rect(scr, TABLE_BORDER, self.view, 2, border_radius=12) # 內容區的邊框
        area = pygame.Rect(0, self.scroll, self.view.width, self.view.height - 4) # 要從長圖中取出的那一段 (依捲動位置)
        scr.blit(self._content, (self.view.x, self.view.y + 2), area) # 只畫出那一段
        if self._content.get_height() > self.view.height: # 內容比顯示區長 (需要捲動)
            ui.blit_center(scr, ui.text(ui.font_xs, "滑鼠滾輪可上下捲動", GRAY), (WIDTH // 2, HEIGHT - 16)) # 提示可以捲動


# ============================================================
# 畫面 3：房間大廳
# ============================================================
# LobbyScreen(類別)：房間大廳畫面
class LobbyScreen:
    # 初始化按鈕位置
    def __init__(self, app):
        self.app = app # 記住整個程式
        self.btn_leave = pygame.Rect(24, 14, 120, 38) # 左上角退出房間按鈕
        self.btn_rules = pygame.Rect(WIDTH - 144, 14, 120, 38)
        self.btn_add_bot = pygame.Rect(WIDTH // 2 - 240, 580, 150, 48) # 加入人機按鈕
        self.btn_rem_bot = pygame.Rect(WIDTH // 2 - 75, 580, 150, 48) # 移除人機按鈕
        self.btn_start_game = pygame.Rect(WIDTH // 2 + 90, 580, 160, 48) # 開始遊戲按鈕
        self.btn_ready = pygame.Rect(WIDTH // 2 - 100, 548, 200, 50) # 準備 / 取消準備按鈕 (房主以外的玩家)

    # 判斷我是不是房主
    def is_host(self) -> bool:
        st = self.app.room_state # 目前的房間狀態
        return bool(st and st["host_id"] == self.app.my_id) # 房主編號等於我的編號

    # 我現在是不是已準備
    def i_am_ready(self) -> bool:
        st = self.app.room_state
        me = next((p for p in st["players"] if p["id"] == self.app.my_id), None) if st else None # 找出自己
        return bool(me and me.get("ready"))

    def can_start(self) -> bool:
        st = self.app.room_state
        if not self.is_host() or st["state"] != "LOBBY":
            return False
        players = st["players"]
        return MIN_PLAYERS <= len(players) <= MAX_PLAYERS and all(
            p["ready"] for p in players if not p["is_host"] and not p["is_bot"]
        )

    # 處理點擊
    def handle_click(self, pos):
        app = self.app
        if self.btn_rules.collidepoint(pos):
            app.open_rules()
            return
        if self.btn_leave.collidepoint(pos):
            app.leave_room()
            return
        if not self.is_host(): # 不是房主：只能按準備 / 取消準備
            if self.btn_ready.collidepoint(pos):
                app.send({"type": MSG_READY, "ready": not self.i_am_ready()}) # 切換準備狀態
            return
        if self.btn_add_bot.collidepoint(pos) and len(app.room_state["players"]) < MAX_PLAYERS:
            app.send({"type": MSG_ADD_BOT}) # 通知伺服器
        elif self.btn_rem_bot.collidepoint(pos) and any(p["is_bot"] for p in app.room_state["players"]):
            app.send({"type": MSG_REMOVE_BOT})
        elif self.btn_start_game.collidepoint(pos) and self.can_start():
            app.send({"type": MSG_START})

    # 畫出大廳
    def draw(self, scr):
        app, ui = self.app, self.app.ui # 程式本體、繪圖工具箱
        bg = ui.assets.image("backgrounds", "menu", (scr.get_width(), scr.get_height())) # 嘗試載入背景圖
        if bg:
            scr.blit(bg, (0, 0))
        else:
            scr.fill(BG_WOOD)
        ui.button(scr, self.btn_leave, "退出房間", RED, ui.font_sm) # 退出房間按鈕
        ui.button(scr, self.btn_rules, "規則", TABLE_BORDER, ui.font_sm)

        ui.blit_center(scr, ui.text(ui.font_xl, f"房號：{app.room_id}", GOLD), (WIDTH // 2, 75)) # 大大的房號
        players = app.room_state["players"] if app.room_state else []
        endpoint = f"伺服器：{app.server_endpoint}　房號：{app.room_id}　（目前人數：{len(players)} / {MAX_PLAYERS}）"
        ui.blit_center(scr, ui.text(ui.font_md, endpoint, GOLD), (WIDTH // 2, 118))

        host_id = app.room_state["host_id"] if app.room_state else None # 房主編號

        for slot in range(MAX_PLAYERS): # 畫 4 個座位框
            card_rect = pygame.Rect(WIDTH // 2 - 260, 160 + slot * 90, 520, 74) # 每個座位框往下排
            if slot < len(players): # 這個座位有人
                p = players[slot]
                pygame.draw.rect(scr, DARK_PANEL, card_rect, border_radius=12) # 座位框底色
                pygame.draw.rect(scr, GOLD if p["id"] == app.my_id else TABLE_BORDER, card_rect, 2, border_radius=12) # 自己的座位用金框
                ui.avatar(scr, p, (card_rect.x + 42, card_rect.centery), 24) # 頭像
                if p["id"] == host_id: # 依身分加上標籤
                    role_tag = " [房主]"
                elif p["is_bot"]:
                    role_tag = " [人機]"
                else:
                    role_tag = " [玩家]"
                me_tag = " (你)" if p["id"] == app.my_id else "" # 自己加上「(你)」
                ntxt = ui.text(ui.font_md, f"{p['name']}{me_tag}{role_tag}", WHITE) # 名字 + 標籤
                scr.blit(ntxt, (card_rect.x + 82, card_rect.centery - ntxt.get_height() // 2))
                if not p["is_bot"] and p["id"] != host_id: # 房主以外的真人顯示準備狀態
                    rtxt = ui.text(ui.font_sm, "● 已準備" if p.get("ready") else "未準備", GREEN if p.get("ready") else GRAY)
                    scr.blit(rtxt, (card_rect.right - rtxt.get_width() - 20, card_rect.centery - rtxt.get_height() // 2)) # 放在座位框右邊
            else: # 空位
                pygame.draw.rect(scr, (34, 24, 20), card_rect, border_radius=12) # 更暗的底色
                pygame.draw.rect(scr, GRAY, card_rect, 1, border_radius=12) # 灰色細框
                ui.blit_center(scr, ui.text(ui.font_sm, f"座位 {slot + 1}：空位（等待朋友加入，或由房主加入人機）", GRAY), # 空位提示
                               card_rect.center)

        if self.is_host(): # 房主才看得到操作按鈕
            can_add = len(players) < MAX_PLAYERS # 還沒滿 4 人才能加人機
            has_bot = any(p["is_bot"] for p in players) # 有人機才能移除
            can_start = self.can_start()
            ui.button(scr, self.btn_add_bot, "+ 加入人機", BOT_COLOR if can_add else GRAY, ui.font_sm) # 加入人機按鈕 (不能按時變灰)
            ui.button(scr, self.btn_rem_bot, "- 移除人機", RED if has_bot else GRAY, ui.font_sm) # 移除人機按鈕
            ui.button(scr, self.btn_start_game, "開始遊戲", GREEN if can_start else GRAY) # 開始遊戲按鈕
        else: # 不是房主
            ready = self.i_am_ready()
            ui.button(scr, self.btn_ready, "取消準備" if ready else "準備", ORANGE if ready else GREEN) # 準備 / 取消準備按鈕
            ui.blit_center(scr, ui.text(ui.font_md, "等待房主加入人機或點擊「開始遊戲」...", GOLD), (WIDTH // 2, 625)) # 顯示等待訊息

        ui.blit_center(scr, ui.text(ui.font_sm, app.status_banner, WARN), (WIDTH // 2, 665)) # 狀態提示


# ============================================================
# 畫面 4：牌桌、出牌／抓謊、判定動畫、遊戲結束
# ============================================================
# TableScreen(類別)：牌桌畫面 (遊戲進行中顯示)
class TableScreen:
    # 初始化：準備畫布和按鈕位置
    def __init__(self, app):
        self.app = app # 記住整個程式
        # 重複使用的畫布與遮罩（不必每一幀重新配置記憶體）
        self.canvas = pygame.Surface((WIDTH, HEIGHT)).convert() # 先畫在這張畫布上，最後一次貼到螢幕
        self.dim_overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA) # 半透明黑色遮罩 (判定動畫、結算時讓背景變暗)
        self.dim_overlay.fill((0, 0, 0, 185)) # 黑色，透明度 185

        self.btn_leave = pygame.Rect(14, 6, 118, 36) # 左上角退出房間按鈕
        self.btn_play = pygame.Rect(WIDTH - 195, HEIGHT - 145, 165, 48) # 右下角出牌按鈕
        self.btn_liar = pygame.Rect(WIDTH - 195, HEIGHT - 82, 165, 48) # 右下角抓謊按鈕
        self.btn_play_again = pygame.Rect(WIDTH // 2 - 415, HEIGHT // 2 + 150, 190, 52) # 結算畫面的「再玩一場」
        self.btn_stats = pygame.Rect(WIDTH // 2 + 5, HEIGHT // 2 + 150, 190, 52) # 結算畫面的「我的戰績」
        self.btn_back_lobby = pygame.Rect(WIDTH // 2 + 215, HEIGHT // 2 + 150, 190, 52) # 結算畫面的「返回房間大廳」
        self.btn_over_leave = pygame.Rect(WIDTH // 2 - 205, HEIGHT // 2 + 150, 190, 52) # 結算畫面的「退出房間」
        self.card_rects: list = [] # 每張手牌的位置 (點擊選牌時用)

    # ---------------- 狀態查詢 ----------------
    # 以自己為第一位，重新排列玩家順序 (這樣自己永遠坐在畫面下方)
    def ordered_players(self) -> list:
        """以自己為第一位重新排序，對應 SEAT_POSITIONS 的 下、右、上、左"""
        st = self.app.room_state # 房間狀態
        if not st: # 還沒收到狀態
            return []
        plist = st["players"] # 伺服器給的玩家順序
        my_idx = next((i for i, p in enumerate(plist) if p["id"] == self.app.my_id), 0) # 找出自己在第幾位
        return (plist[my_idx:] + plist[:my_idx])[:4] # 從自己開始轉一圈，例如 [C, D, 我, B] → [我, B, C, D]

    # 查某位玩家坐在畫面上的哪個座位 (0 下、1 右、2 上、3 左)
    def seat_index_of(self, pid):
        for idx, p in enumerate(self.ordered_players()): # 依排好的順序找
            if p["id"] == pid: # 找到了
                return idx # 回傳座位編號
        return None # 找不到 (已經離開房間)

    # 判斷現在能不能操作 (輪到我、沒有在播動畫、遊戲還沒結束)
    def is_my_turn(self) -> bool:
        app = self.app
        st = app.room_state
        return bool(
            st and st["state"] == "PLAYER_TURN" and st["turn_player_id"] == app.my_id # 等待玩家行動，而且輪到我
            and not app.game_over_msg and not app.roulette_anim # 不在結算畫面，也不在判定動畫中
            and not app.presentation and not app.snapshots and not app.waiting_action
            and "leave" not in app.pending.values()
        )

    # ---------------- 點擊 ----------------
    # 處理牌桌上的點擊
    def handle_click(self, pos):
        app = self.app
        if self.btn_leave.collidepoint(pos): # 退出房間 (任何時候都能按)
            app.leave_room()
            return

        if app.game_over_msg and not app.roulette_anim: # 正在顯示結算畫面

            if self.btn_play_again.collidepoint(pos): # 按「再玩一場」：回大廳後自動準備
                app.play_again()
            elif self.btn_stats.collidepoint(pos): # 按「我的戰績」
                app.send({"type": "stats_query"})
            elif self.btn_back_lobby.collidepoint(pos) and app.lobby.is_host(): # 按「返回房間大廳」(只有房主有這顆按鈕)
                app.back_to_lobby()

            elif self.btn_over_leave.collidepoint(pos): # 按「退出房間」
                app.leave_room()
            return # 結算畫面時不處理其他點擊

        if not app.room_state or app.roulette_anim: # 還沒有狀態、或正在播動畫
            return # 不能操作

        for card_id, rect in self.card_rects: # 檢查是不是點到手牌
            if rect.collidepoint(pos): # 點到這張牌
                app.toggle_card(card_id) # 選起來或取消 (依照 Card ID 記錄，最多 3 張)
                return

        if not self.is_my_turn(): # 不是我的回合
            return # 出牌、抓謊按鈕都不能按
        if self.btn_play.collidepoint(pos) and app.room_state.get("must_challenge"): # 最終對決：這顆按鈕變成「放棄質疑」
            app.give_up() # 放棄質疑，自己接受淘汰
        elif self.btn_play.collidepoint(pos) and app.selected_ids: # 按出牌，而且有選牌
            app.play_selected() # 送出選好的 Card ID (由伺服器判斷是否合法)
        elif self.btn_liar.collidepoint(pos) and app.room_state.get("last_play"): # 按抓謊，而且有上一手可抓
            app.challenge() # 告訴伺服器我要質疑上一手

    # ---------------- 繪圖 ----------------
    # 畫一位玩家的座位框 (頭像、名字、判定次數、手牌數)
    def draw_seat(self, surface, p, pos, is_turn):
        ui = self.app.ui
        cx, cy = pos # 座位中心點
        box = pygame.Rect(cx - 98, cy - 46, 196, 92) # 座位框大小 196 x 92
        border_col = GOLD if is_turn else (RED if not p["alive"] else TABLE_BORDER) # 邊框顏色：輪到他=金、淘汰=紅、其他=木頭色
        pygame.draw.rect(surface, DARK_PANEL, box, border_radius=12) # 座位框底色
        pygame.draw.rect(surface, border_col, box, 4 if is_turn else 2, border_radius=12) # 邊框 (輪到他時比較粗)
        ui.avatar(surface, p, (box.x + 34, box.centery), 23) # 頭像

        surface.blit(ui.text(ui.font_sm, p["name"], WHITE if p["alive"] else GRAY), (box.x + 66, box.y + 10)) # 名字 (淘汰變灰)
        risk_label = "彈巢" if REALISTIC_EFFECTS else "風險" # 寫實模式說彈巢，否則說風險
        surface.blit(ui.text(ui.font_sm, f"{risk_label}: {p['shots_fired']}/6", (255, 130, 130)), (box.x + 66, box.y + 35)) # 已開槍次數
        surface.blit(ui.text(ui.font_sm, f"手牌: {p['card_count']} 張", GOLD), (box.x + 66, box.y + 59)) # 剩幾張牌
        ui.risk_meter(surface, pygame.Rect(box.x + 66, box.bottom - 9, box.width - 78, 5), p["shots_fired"]) # 六階段風險指示器 (座位下緣的 6 格細條)

        if is_turn and p["alive"]: # 輪到他
            tag = ui.text(ui.font_xs, "行動中...", GOLD)
            surface.blit(tag, (box.centerx - tag.get_width() // 2, box.bottom + 3)) # 座位下方顯示「行動中」
        if not p["alive"]: # 已淘汰
            if REALISTIC_EFFECTS: # 有開啟寫實特效才畫血跡
                for dx, dy, r in self.app.dead_blood_marks.get(p["id"], [(0, 0, 18)]): # 畫血跡 (沒有記錄就畫一個預設的)
                    pygame.draw.circle(surface, BLOOD_RED, (box.x + 34 + dx // 2, box.centery + dy // 2), r // 2)
            lbl = ui.text(ui.font_xs, "ELIMINATED", RED)
            surface.blit(lbl, (box.centerx - lbl.get_width() // 2, box.y - 18)) # 座位上方顯示「ELIMINATED」(已淘汰)

    # 畫出整個牌桌畫面
    def draw(self, scr):
        app, ui = self.app, self.app.ui
        anim = app.roulette_anim # 判定動畫資料
        elapsed = time.monotonic() - anim["start_time"] if anim else 0.0 # 動畫已經播放幾秒
        giving_up = bool(anim and anim.get("kind") == "give_up")
        if anim and elapsed >= ROULETTE_DURATION:
            # 本幀仍保留放棄質疑的結果畫面，下一幀才套用等候中的手牌。
            app.roulette_anim = None
            if not giving_up:
                anim = None

        shake_x = shake_y = 0 # 畫面震動的偏移量
        if REALISTIC_EFFECTS and anim and not giving_up and FIRE_TIME <= elapsed <= FIRE_TIME + 0.7 and anim["data"]["is_dead"]: # 中彈後的 0.7 秒內
            shake_x, shake_y = random.randint(-12, 12), random.randint(-12, 12) # 隨機晃動，製造震動效果

        canvas = self.canvas # 先畫在畫布上
        bg = ui.assets.image("backgrounds", "table", (WIDTH, HEIGHT)) # 嘗試載入牌桌背景圖
        if bg:
            canvas.blit(bg, (0, 0))
        else:
            canvas.fill(BG_WOOD) # 沒有就塗深木頭色

        # 頂部狀態列
        pygame.draw.rect(canvas, TOP_BAR_BG, (0, 0, WIDTH, 48)) # 深色長條
        pygame.draw.line(canvas, TABLE_BORDER, (0, 48), (WIDTH, 48), 2) # 下方分隔線
        banner = ui.text(ui.font_sm, f"房號：{app.room_id}   |   第 {(app.room_state or {}).get('round', 0)} 輪   |   {app.status_banner}", GOLD) # 房號 + 第幾輪 + 最新訊息
        canvas.blit(banner, (140 + (WIDTH - 155) // 2 - banner.get_width() // 2, 13)) # 在退出按鈕右邊的空間置中

        # 綠絨牌桌與座位（有 table 背景圖時就不另外畫桌面）
        if not bg:
            table_rect = pygame.Rect(*TABLE_RECT) # 牌桌位置
            pygame.draw.rect(canvas, TABLE_BORDER, table_rect.inflate(18, 18), border_radius=32) # 外圈木框 (inflate=往外擴大)
            pygame.draw.rect(canvas, TABLE_FELT, table_rect, border_radius=26) # 綠色絨布

        st = app.room_state
        turn_pid = st["turn_player_id"] if st else None # 輪到誰
        ordered = self.ordered_players() # 以自己為第一位的玩家順序
        for idx, p in enumerate(ordered): # 逐一畫座位
            self.draw_seat(canvas, p, SEAT_POSITIONS[idx], p["id"] == turn_pid)

        self.draw_center_info(canvas) # 牌桌中間的資訊
        self.draw_hand(canvas) # 自己的手牌

        my_turn = self.is_my_turn() # 現在能不能操作
        if st and st.get("must_challenge"): # 最終對決：不能出牌，出牌按鈕改成「放棄質疑」
            ui.button(canvas, self.btn_play, "放棄質疑", ORANGE if my_turn else GRAY)
        else:
            ui.button(canvas, self.btn_play, "出牌 (PLAY)", BLUE if (my_turn and app.selected_ids) else GRAY) # 出牌按鈕 (不能按時變灰)
        ui.blit_center(canvas, ui.text(ui.font_xs, f"已選 {len(app.selected_ids)} / 3 張", GOLD), (self.btn_play.centerx, self.btn_play.y - 13)) # 目前選了幾張
        ui.button(canvas, self.btn_liar, "抓謊 (LIAR!)", RED if (my_turn and st.get("last_play")) else GRAY) # 抓謊按鈕

        if giving_up:
            self.draw_give_up(canvas, anim, elapsed)
        elif anim: # 一般質疑維持原本的翻牌動畫
            self.draw_roulette(canvas, anim, elapsed, ordered)

        if app.game_over_msg and not anim: # 遊戲結束 (而且動畫播完了)
            canvas.blit(self.dim_overlay, (0, 0)) # 背景變暗
            self.draw_game_over(canvas) # 結算畫面：贏家、每位玩家最終狀態、本場統計

        # 「退出房間」永遠畫在最上層，任何時候都可點
        ui.button(canvas, self.btn_leave, "退出房間", RED, ui.font_sm)

        scr.fill(BG_WOOD) # 先把螢幕塗滿 (震動時邊緣才不會露出殘影)
        scr.blit(canvas, (shake_x, shake_y)) # 把畫布貼到螢幕上 (加上震動偏移)

    # 畫牌桌中間的資訊 (目標牌、上回結果、上一手蓋了幾張)
    def draw_center_info(self, canvas):
        app, ui = self.app, self.app.ui
        st = app.room_state
        if not st:
            return
        if not st["target_card"]: # 結算時沒有目標牌，桌面中間不顯示資訊
            return
        ui.blit_center(canvas, ui.text(ui.font_lg, f"本輪目標牌：{st['target_card']}", GOLD), (WIDTH // 2, 218)) # 目標牌
        if app.last_liar_summary: # 有上一次抓謊的結果
            ui.blit_center(canvas, ui.text(ui.font_xs, app.last_liar_summary, (255, 225, 150)), (WIDTH // 2, 254)) # 顯示摘要

        lp = st.get("last_play") # 上一手
        if lp: # 有人出過牌
            pname = next((p["name"] for p in st["players"] if p["id"] == lp["player_id"]), "?") # 找出是誰出的
            ui.blit_center(canvas, ui.text(ui.font_md, f"【{pname}】蓋了 {lp['count']} 張牌", WHITE), (WIDTH // 2, 292)) # 誰蓋了幾張
            back = ui.assets.image("cards", "back", (46, 68)) # 嘗試載入牌背圖片
            for i in range(lp["count"]): # 畫出蓋著的牌
                cx = WIDTH // 2 - (lp["count"] * 52) // 2 + i * 54 # 每張牌的 x 位置 (整排置中)
                if back: # 有牌背圖
                    canvas.blit(back, (cx, 322))
                else: # 沒有就畫紅色方塊
                    pygame.draw.rect(canvas, (145, 35, 35), (cx, 322, 46, 68), border_radius=6)
                    pygame.draw.rect(canvas, GOLD, (cx, 322, 46, 68), 2, border_radius=6) # 金色外框
        else: # 這局還沒人出牌
            ui.blit_center(canvas, ui.text(ui.font_md, "請首家出牌（點選下方 1~3 張牌）", (200, 235, 200)), (WIDTH // 2, 316)) # 提示首家出牌

    # 畫自己的手牌 (選起來的牌會往上浮)
    def draw_hand(self, canvas):
        app, ui = self.app, self.app.ui
        self.card_rects = [] # 清空舊的位置記錄
        for i, c in enumerate(app.my_hand): # 逐張畫
            card = c["rank"] # 牌名 (Q、K、A、JOKER)
            is_sel = c["card_id"] in app.selected_ids # 這張有沒有被選起來 (依照 Card ID)
            rect = pygame.Rect(300 + i * 96, HEIGHT - 150 - (22 if is_sel else 0), 84, 120) # 牌的位置 (選起來的往上 22 像素)
            self.card_rects.append((c["card_id"], rect)) # 記住 Card ID 和位置，點擊時判斷用
            face = ui.assets.image("cards", card, (rect.width, rect.height)) # 嘗試載入牌面圖片
            if face: # 有圖片
                canvas.blit(face, rect.topleft)
                if is_sel: # 選起來的加金框
                    pygame.draw.rect(canvas, GOLD, rect, 4, border_radius=10)
                continue # 這張畫完了
            pygame.draw.rect(canvas, WHITE, rect, border_radius=10) # 沒有圖片：白色牌面
            pygame.draw.rect(canvas, GOLD if is_sel else (40, 40, 40), rect, 4 if is_sel else 2, border_radius=10) # 邊框 (選起來是金色粗框)
            col = RED if card in ("Q", "JOKER") else (25, 25, 30) # Q 和鬼牌用紅字，其他黑字
            ui.blit_center(canvas, ui.text(ui.font_lg, "★" if card == "JOKER" else card, col), rect.center) # 牌中間寫字 (鬼牌畫星星)
            if card == "JOKER": # 鬼牌
                j_lbl = ui.text(ui.font_xs, "JOKER", RED)
                canvas.blit(j_lbl, (rect.centerx - j_lbl.get_width() // 2, rect.y + 8)) # 上方加小字 JOKER
            id_lbl = ui.text(ui.font_xs, c["card_id"], GRAY) # 下方小字顯示 Card ID
            canvas.blit(id_lbl, (rect.centerx - id_lbl.get_width() // 2, rect.bottom - 22))

    # 畫結算畫面 (遊戲結束)：贏家、每位玩家的最終狀態與本場出牌、質疑數據
    def draw_game_over(self, canvas):
        app, ui = self.app, self.app.ui
        summary = app.game_summary or {}
        ui.blit_center(canvas, ui.text(ui.font_xl, app.game_over_msg, GOLD), (WIDTH // 2, HEIGHT // 2 - 230)) # 顯示贏家
        details = f"本場共 {summary.get('rounds', 0)} 輪"
        if app.last_liar_summary:
            details += f"　{app.last_liar_summary}"
        ui.blit_center(canvas, ui.text(ui.font_sm, details, WHITE), (WIDTH // 2, HEIGHT // 2 - 185))
        cols = [("玩家", 230), ("最終狀態", 150), ("風險指示器", 170), ("出牌次數", 110), ("質疑（成功）", 140)] # 欄位名稱與寬度
        total_w = sum(w for _, w in cols)
        x0, y = WIDTH // 2 - total_w // 2, HEIGHT // 2 - 150 # 表格左上角
        panel = pygame.Rect(x0 - 16, y - 10, total_w + 32, 44 + 46 * max(1, len(summary.get("players", []))))
        pygame.draw.rect(canvas, DARK_PANEL, panel, border_radius=12) # 表格底色
        pygame.draw.rect(canvas, TABLE_BORDER, panel, 2, border_radius=12)
        x = x0
        for name, w in cols: # 表頭
            canvas.blit(ui.text(ui.font_sm, name, GOLD), (x, y))
            x += w
        y += 40
        for p in summary.get("players", []): # 每位玩家一列
            if p["id"] == summary.get("winner_id"):
                status, col = "勝利", GOLD
            elif p.get("left"):
                status, col = "中途離開", GRAY
            else:
                status, col = ("淘汰" if not p.get("alive") else "存活"), (GRAY if not p.get("alive") else WHITE)
            label = p["name"] + ("（人機）" if p.get("is_bot") else "") + ("（你）" if p.get("id") == app.my_id else "")
            x = x0
            canvas.blit(ui.text(ui.font_sm, label, WHITE), (x, y))
            x += cols[0][1]
            canvas.blit(ui.text(ui.font_sm, status, col), (x, y))
            x += cols[1][1]
            ui.risk_meter(canvas, pygame.Rect(x, y + 4, 140, 16), p.get("shots_fired", 0)) # 六階段風險指示器
            x += cols[2][1]
            canvas.blit(ui.text(ui.font_sm, f"{p.get('plays', 0)} 次", WHITE), (x, y))
            x += cols[3][1]
            canvas.blit(ui.text(ui.font_sm, f"{p.get('challenges', 0)}（{p.get('challenge_success', 0)}）", WHITE), (x, y))
            y += 46
        ui.button(canvas, self.btn_play_again, "已登記" if app.want_ready else "再玩一場", BLUE) # 再玩一場
        if app.want_ready: # 按過了：按鈕外框亮金色
            pygame.draw.rect(canvas, GOLD, self.btn_play_again.inflate(8, 8), 4, border_radius=12)
        ui.button(canvas, self.btn_stats, "我的戰績", PURPLE) # 查詢累計戰績
        if app.stats_data:
            record = app.stats_data["player"]
            line = (f"累計 {record['games_played']} 場，獲勝 {record['wins']} 場，"
                    f"質疑成功 {record['challenges_won']} / {record['challenges']} 次")
            ui.blit_center(canvas, ui.text(ui.font_sm, line, GOLD), (WIDTH // 2, HEIGHT // 2 + 120))
        # 只有房主能送出返回大廳的請求。
        if app.lobby.is_host():
            ui.button(canvas, self.btn_back_lobby, "返回房間大廳", GREEN)
        else:
            ui.blit_center(canvas, ui.text(ui.font_sm, "等待房主返回大廳", GOLD), self.btn_back_lobby.center)

        ui.button(canvas, self.btn_over_leave, "退出房間", RED)

    def draw_give_up(self, canvas, anim, elapsed):
        """放棄質疑不顯示牌面。新的一格漸亮後，再公布伺服器的判定。"""
        ui = self.app.ui
        canvas.blit(self.dim_overlay, (0, 0))
        cx = WIDTH // 2
        # 以經過秒數計算進度，讓不同畫面更新率的電腦有相同節奏。
        progress = min(1.0, max(0.0, elapsed / FIRE_TIME))
        done = progress >= 1.0
        top = 202 + round(20 * (1 - min(1.0, elapsed / 0.25)) ** 2)
        panel = pygame.Rect(cx - 317, top, 634, 336)
        pygame.draw.rect(canvas, (26, 32, 30), panel, border_radius=22)
        pygame.draw.rect(canvas, (168, 135, 73), panel, 2, border_radius=22)

        def label(font, text, color, y):
            # 長暱稱縮到面板內，不能蓋住邊框。
            image = ui.text(font, text, color)
            limit = panel.width - 56
            if image.get_width() > limit:
                height = round(image.get_height() * limit / image.get_width())
                image = pygame.transform.smoothscale(image, (limit, height))
            ui.blit_center(canvas, image, (cx, top + y))

        label(ui.font_sm, "最終對決　／　本輪不翻牌", GOLD, 37)
        label(ui.font_lg, f"【{anim['name']}】放棄質疑", WHITE, 86)
        stage = anim["stage"]
        # 維持原有格數，只讓這次增加的格子由左到右填滿。
        gap, width = 8, 74
        left = cx - (RISK_STAGES * (width + gap) - gap) // 2
        for index in range(RISK_STAGES):
            cell = pygame.Rect(left + index * (width + gap), top + 145, width, 30)
            pygame.draw.rect(canvas, (63, 70, 67), cell, border_radius=6)
            if index < stage - 1:
                pygame.draw.rect(canvas, RISK_COLORS[index], cell, border_radius=6)
            elif index == stage - 1:
                fill = cell.copy()
                fill.width = round(width * progress * progress * (3 - 2 * progress))
                if fill.width:
                    pygame.draw.rect(canvas, RISK_COLORS[index], fill, border_radius=6)
                pygame.draw.rect(canvas, GOLD, cell.inflate(6, 6), 2, border_radius=8)
        label(ui.font_sm, f"風險進度　{stage if done else stage - 1} / {RISK_STAGES}", WHITE, 202)

        if not done:
            label(ui.font_md, "判定中…", GOLD, 264)
            return
        if not anim.get("sound_done"):
            anim["sound_done"] = True
            ui.assets.play("click")
        out = anim["eliminated"]
        label(ui.font_lg, "淘汰" if out else "存活", (255, 145, 120) if out else (135, 223, 166), 257)
        hint = "即將公布勝利者" if anim["game_over"] else (
            "接下來以觀戰身分留在牌桌" if out else "即將進入下一輪")
        label(ui.font_sm, hint, GOLD, 301)

    def draw_roulette(self, canvas, anim, elapsed, ordered):
        """翻牌後標示受罰座位，用六格風險指示器呈現伺服器判定。"""
        ui = self.app.ui
        data = anim["data"] # 伺服器送來的結算資料
        canvas.blit(self.dim_overlay, (0, 0)) # 背景變暗
        fired = elapsed >= FIRE_TIME # 是否已經顯示結果
        if fired and not anim.get("sound_done"): # 剛顯示結果，而且還沒播過音效
            anim["sound_done"] = True # 標記已播放 (只播一次)
            ui.assets.play("shot" if (REALISTIC_EFFECTS and data["is_dead"]) else "click") # 中彈播槍聲，空包彈播喀嚓聲
        if fired and data["is_dead"] and anim.get("blood") is not None: # 中彈 (有開啟寫實特效才有血跡)
            canvas.blit(anim["blood"], (0, 0)) # 蓋上血跡遮罩

        seat_idx = anim["seat_idx"] # 受罰者的座位
        if seat_idx is not None and seat_idx < len(ordered): # 受罰者還在房間
            pos = SEAT_POSITIONS[seat_idx] # 他的座位位置
            self.draw_seat(canvas, ordered[seat_idx], pos, False) # 在變暗的畫面上重新畫他的座位 (讓他亮起來)
            if int(elapsed * 6) % 2 == 0 or fired: # 判定前每秒閃 3 次，判定後一直亮
                ring = pygame.Rect(pos[0] - 104, pos[1] - 52, 208, 104) # 比座位框大一圈
                pygame.draw.rect(canvas, RED, ring, 4, border_radius=14) # 畫紅色外框

        if REALISTIC_EFFECTS and "gun_img" in anim: # 有開啟寫實特效才畫槍
            draw_aimed_gun(canvas, anim, elapsed) # 畫出對準他的槍

        # 將結果文字移到受罰玩家座位的另一側。
        ys = (400, 442, 482, 530) if seat_idx == 2 else (185, 226, 266, 312) # 四行文字的 y 座標
        call_ok = data.get("call_success", False) # 抓謊成功或失敗
        headline = data.get("headline") or f"【{data['caller_name']}】抓【{data['target_name']}】說謊" # 大標題
        ui.blit_center(canvas, ui.text(ui.font_lg, headline, GREEN if call_ok else RED), (WIDTH // 2, ys[0])) # 第 1 行：誰抓誰 (成功綠字、失敗紅字)
        rev_str = f"翻開牌面：{', '.join(data['revealed_cards'])}（本輪目標牌：{data['target_card']}）"
        ui.blit_center(canvas, ui.text(ui.font_md, rev_str, GOLD), (WIDTH // 2, ys[1])) # 第 2 行：翻牌結果
        if REALISTIC_EFFECTS: # 寫實模式：開槍的說法
            line3 = f"懲罰輪盤：【{data['loser_name']}】扣下板機 (第 {data['shots_fired']}/6 發)"
            dead_txt, safe_txt = "BANG!! 中彈淘汰！", "喀嚓... 空包彈！安全過關"
        else: # 非寫實模式：只說風險指示器與判定結果
            line3 = f"【{data['loser_name']}】風險指示器點亮第 {data['shots_fired']}/6 格"
            dead_txt, safe_txt = "判定結果：淘汰，轉為觀戰", "判定結果：存活，安全過關"

        ui.blit_center(canvas, ui.text(ui.font_md, line3, WHITE), (WIDTH // 2, ys[2])) # 第 3 行：誰接受淘汰、第幾格
        if fired: # 判定之後
            res = ui.text(ui.font_lg, dead_txt if data["is_dead"] else safe_txt, RED if data["is_dead"] else GREEN)
            ui.blit_center(canvas, res, (WIDTH // 2, ys[3])) # 第 4 行：判定結果

        # 六階段風險指示器：判定前顯示原本的進度，判定後點亮新的一格
        stage = data["shots_fired"] if fired else data["shots_fired"] - 1
        meter = pygame.Rect(WIDTH // 2 - 150, ys[3] + 34, 300, 20) # 放在結果文字下方
        ui.risk_meter(canvas, meter, stage, flash=data["shots_fired"] - 1 if fired else None)
        if fired: # 判定之後提示接下來會發生什麼
            players = self.app.room_state["players"] if self.app.room_state else []
            others = [p for p in players if p.get("alive") and p["id"] != data.get("loser_id")] # 受罰者以外還存活的人
            ending = data["is_dead"] and len(others) <= 1 # 這次淘汰後只剩 1 人 → 遊戲結束
            hint = "即將公布最終贏家..." if ending else "下一輪即將開始..."
            ui.blit_center(canvas, ui.text(ui.font_sm, hint, WHITE), (WIDTH // 2, ys[3] + 72))

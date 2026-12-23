"""以 Pygame Client 搭配正式 Game，透過回環 TCP 驗收 GUI。"""

import os
import unittest
from itertools import count
from pathlib import Path
from random import Random
from shutil import copyfile
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

try:
    import pygame
except ModuleNotFoundError as exc:
    if exc.name != "pygame":
        raise
    pygame = None

from server.game import Game
from server.server import TCPServer

if pygame is not None:
    from client.client import LiarsBarApp
    from client.ui import ROULETTE_DURATION, get_cjk_font

    class ObservedApp(LiarsBarApp):
        """保留 GUI 實際收到和呈現的事件，供測試比較。"""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.received = []
            self.applied = []
            self.reveals = []
            self.settlements = []

        def _receive_message(self, message):
            self.received.append(message)
            super()._receive_message(message)

        def _pair(self, kind, data):
            previous = self.version
            super()._pair(kind, data)
            if self.version != previous:
                self.applied.append(self.version)

        def on_reveal(self, data):
            super().on_reveal(data)
            if self.roulette_anim:
                self.reveals.append(data)

        def on_game_over(self, data):
            super().on_game_over(data)
            if self.game_summary and self.version == data["state_version"]:
                self.settlements.append(data)


@unittest.skipIf(pygame is None, "GUI 驗收需先安裝 requirements.txt 的 Pygame")
class GuiTCPTests(unittest.TestCase):
    def setUp(self):
        settings = {name: os.environ.get(name, "dummy")
                    for name in ("SDL_VIDEODRIVER", "SDL_AUDIODRIVER")}
        self.enterContext(patch.dict(os.environ, settings))
        self.addCleanup(pygame.quit)
        directory = self.enterContext(TemporaryDirectory())
        seeds = count(20261223)
        stats_path = Path(directory) / "stats.json"
        self.server = TCPServer(
            port=0, game_factory=lambda: Game(rng=Random(next(seeds)), stats_path=stats_path),
        )
        self.addCleanup(self.server.close)
        self.host, self.port = self.server.start()
        self.apps = []

    def app(self, name):
        app = ObservedApp(self.host, self.port)
        self.addCleanup(app.net.close)
        self.apps.append(app)
        # 走正式畫面的 Pygame 文字輸入及按鈕入口。
        app.menu.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=name))
        return app

    def frame(self, *, finish_animation=True):
        pygame.event.pump()
        for app in self.apps:
            if finish_animation and app.roulette_anim:
                # 加快測試時鐘，動畫仍由正式 draw() 結束。
                app.roulette_anim["start_time"] = monotonic() - ROULETTE_DURATION - 0.01
            app.process_network_messages()
            app.current_screen().draw(app.screen)
            pygame.display.flip()

    def wait_for(self, predicate, *, finish_animation=True):
        deadline = monotonic() + 8
        while monotonic() < deadline:
            self.frame(finish_animation=finish_animation)
            if predicate():
                return
            sleep(0.005)
        self.fail([(app.screen_mode, app.version, app.status_banner) for app in self.apps])

    def click(self, app, button):
        app.current_screen().handle_click(button.center)

    def create_room(self, app):
        self.click(app, app.menu.btn_create_room)
        self.wait_for(lambda: app.screen_mode == "LOBBY")
        self.assertRegex(app.room_id, r"^[0-9]{4}$")

    def join_room(self, app, room_id):
        self.click(app, app.menu.rect_room_code)
        app.menu.room_code = ""
        app.menu.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=room_id))
        self.click(app, app.menu.btn_join_room)

    def humans(self, names):
        host, *others = [self.app(name) for name in names]
        self.create_room(host)
        joined = [host]
        for app in others:
            self.join_room(app, host.room_id)
            joined.append(app)
            size = len(joined)
            self.wait_for(lambda: all(a.screen_mode == "LOBBY" and
                                      len(a.room_state["players"]) == size for a in joined))
        return joined

    def start_humans(self, apps):
        host, *guests = apps
        for guest in guests:
            self.click(guest, guest.lobby.btn_ready)
        self.wait_for(host.lobby.can_start)
        self.click(host, host.lobby.btn_start_game)
        self.wait_for(lambda: all(app.screen_mode == "TABLE" and len(app.my_hand) == 5
                                  for app in apps))
        self.assertEqual(len({card["card_id"] for app in apps for card in app.my_hand}),
                         5 * len(apps))

    @staticmethod
    def owner_id(app):
        return app.room_state["active_player_id"]

    def play(self, app, count):
        self.assertTrue(app.table.is_my_turn())
        for _, rect in app.table.card_rects[:count]:
            self.click(app, rect)
        self.assertEqual(len(app.selected_ids), count)
        played = [card for card in app.my_hand if card["card_id"] in app.selected_ids]
        self.click(app, app.table.btn_play)
        self.assertTrue(app.waiting_action)
        return played

    def assert_correlated(self, app):
        versions = [msg["payload"]["state_version"] for msg in app.received if msg["type"] == "state"]
        self.assertEqual(app.applied, versions)
        hand_versions = [msg["payload"]["state_version"] for msg in app.received if msg["type"] == "hand"]
        self.assertEqual(versions, hand_versions)
        self.assertEqual(versions, sorted(set(versions)))
        for kind, rendered in (("reveal", app.reveals), ("game_over", app.settlements)):
            self.assertEqual([msg["payload"] for msg in app.received if msg["type"] == kind], rendered)

    def test_lobby_form_rules_ready_bots_room_isolation_and_rejoin(self):
        host, guest = self.humans(("房主", "玩家"))
        outsider = self.app("另一房")
        outsider.menu.server_ip = f"127.0.0.1:{self.port}"
        outsider.default_port = 1060
        self.join_room(outsider, "9999")
        self.wait_for(lambda: outsider.screen_mode == "MENU" and "查無" in outsider.status_banner)
        self.assertEqual(outsider.received[-1]["payload"]["code"], "room_not_found")
        self.assertEqual(outsider.received[-1]["request_id"], 1)
        self.create_room(outsider)
        self.assertEqual(outsider.server_endpoint, f"127.0.0.1:{self.port}")
        self.assertNotEqual(outsider.room_id, host.room_id)
        self.assertFalse(host.lobby.can_start())
        self.assertFalse(guest.lobby.can_start())

        self.click(guest, guest.lobby.btn_ready)
        self.wait_for(host.lobby.can_start)
        self.assertFalse(host.lobby.i_am_ready())
        self.click(guest, guest.lobby.btn_ready)
        self.wait_for(lambda: not host.lobby.can_start())
        self.click(host, host.lobby.btn_add_bot)
        self.wait_for(lambda: len(guest.room_state["players"]) == 3)
        bot = next(p for p in guest.room_state["players"] if p["is_bot"])
        self.assertTrue(bot["ready"])
        self.click(host, host.lobby.btn_rem_bot)
        self.wait_for(lambda: len(guest.room_state["players"]) == 2)
        self.assertEqual([p["name"] for p in outsider.room_state["players"]], ["另一房"])

        self.click(host, host.lobby.btn_rules)
        self.wait_for(lambda: any(m["type"] == "rule_result" for m in host.received))
        self.assertEqual(host.screen_mode, "RULES")
        self.click(host, host.rules.btn_back)
        self.assertEqual(host.screen_mode, "LOBBY")

        previous_id = host.my_id
        self.click(host, host.lobby.btn_leave)
        self.wait_for(lambda: host.screen_mode == "MENU" and guest.lobby.is_host())
        self.assertEqual(host.status_banner, "已退出房間")
        self.assertEqual(host.version, -1)
        self.join_room(host, outsider.room_id)
        self.wait_for(lambda: host.screen_mode == "LOBBY")
        self.assertNotEqual(host.my_id, previous_id)
        self.assertEqual(host.version, 2)
        self.assertEqual([p["name"] for p in host.room_state["players"]], ["另一房", "房主"])
        self.assertEqual([p["name"] for p in guest.room_state["players"]], ["玩家"])

    def test_four_gui_humans_start_and_receive_twenty_distinct_cards(self):
        apps = self.humans(("一", "二", "三", "四"))
        self.start_humans(apps)
        for app in apps:
            self.assertEqual(app.room_state, apps[0].room_state)
            self.assert_correlated(app)
            self.assertFalse(any(p["is_bot"] for p in app.room_state["players"]))

    def test_two_gui_humans_finish_show_stats_and_restart(self):
        apps = self.humans(("甲", "乙"))
        host, guest = apps
        self.start_humans(apps)
        actor = next(app for app in apps if self.owner_id(app) == app.my_id)
        victim = next(app for app in apps if app is not actor)
        no_change = actor.version
        actor.send({"type": "play", "round_id": actor.room_state["round_id"],
                    "turn_id": actor.room_state["turn_id"],
                    "card_ids": [victim.my_hand[0]["card_id"]]})
        invalid_request = next(iter(actor.pending))
        self.assertTrue(actor.waiting_action)
        self.wait_for(lambda: not actor.waiting_action)
        self.assertEqual(actor.received[-1]["request_id"], invalid_request)
        self.assertEqual(actor.received[-1]["payload"]["code"], "invalid_cards")
        self.assertEqual(actor.version, no_change)
        self.assertIn("自有手牌", actor.status_banner)

        for _ in range(11):
            actor = next(app for app in apps if app.table.is_my_turn())
            other = next(app for app in apps if app is not actor)
            card = self.play(actor, 1)
            self.wait_for(other.table.is_my_turn)
            self.assertEqual(other.room_state["last_play"],
                             {"player_id": actor.my_id, "card_count": 1, "count": 1})
            self.assertTrue(all(c not in other.my_hand for c in card))
            self.click(other, other.table.btn_liar)
            version = other.version
            self.wait_for(lambda: all(app.version > version and
                                      (app.room_state["phase"] != "GAME_OVER" or app.game_over_msg)
                                      for app in apps))
            self.assertEqual(host.reveals[-1], guest.reveals[-1])
            self.assertEqual(host.reveals[-1]["cards"], card)
            if host.game_over_msg and guest.game_over_msg:
                break
        else:
            self.fail("兩人局未完成結算")

        end_round = host.room_state["round_id"]
        for app in apps:
            self.assertFalse(app.my_hand)
            self.assert_correlated(app)
            self.click(app, app.table.btn_stats)
        self.wait_for(lambda: all(a.stats_data for a in apps))
        self.assertEqual([a.stats_data["player"]["player_id"] for a in apps],
                         [a.my_id for a in apps])
        self.click(guest, guest.table.btn_play_again)
        self.assertTrue(guest.want_ready)
        self.click(host, host.table.btn_back_lobby)
        self.wait_for(lambda: host.screen_mode == "LOBBY" and host.lobby.can_start())
        self.assertTrue(guest.lobby.i_am_ready())
        self.assertFalse(host.lobby.i_am_ready())
        self.click(host, host.lobby.btn_start_game)
        self.wait_for(lambda: all(a.screen_mode == "TABLE" for a in apps))
        self.assertGreater(host.room_state["round_id"], end_round)

    def test_final_duel_give_up_updates_risk_without_reveal(self):
        apps = self.humans(("甲", "乙"))
        self.start_humans(apps)
        first = next(app for app in apps if app.table.is_my_turn())
        other = next(app for app in apps if app is not first)
        for actor, following, count in ((first, other, 3), (other, first, 1), (first, other, 2)):
            self.play(actor, count)
            self.wait_for(following.table.is_my_turn)
        self.assertTrue(other.room_state["must_challenge"])
        self.click(other, other.table.card_rects[0][1])
        self.assertEqual(other.selected_ids, [])
        self.click(other, other.table.btn_play)
        self.wait_for(lambda: all(app.game_over_msg for app in apps))
        for app in apps:
            self.assertIn("放棄質疑（不翻牌，風險 1/6）", app.last_liar_summary)
            self.assertFalse(app.reveals)
            self.assertFalse(app.roulette_anim)
            self.assertEqual(app.game_summary["winner_id"], first.my_id)
            self.assert_correlated(app)

    def test_bot_batch_applies_every_version_and_settlement(self):
        app = self.app("真人")
        self.create_room(app)
        for size in (2, 3):
            self.click(app, app.lobby.btn_add_bot)
            self.wait_for(lambda: len(app.room_state["players"]) == size)
        self.assertFalse(app.lobby.i_am_ready())
        self.assertTrue(app.lobby.can_start())
        self.click(app, app.lobby.btn_start_game)
        batched = False
        # 正式核心以固定種子推進整局，GUI 依序套用各個 Bot 中間版本。
        for _ in range(30):
            before = app.version
            self.wait_for(lambda: app.game_over_msg is not None or app.table.is_my_turn())
            batched |= app.version - before > 1
            if app.game_over_msg:
                break
            if app.room_state["last_play"]:
                self.click(app, app.table.btn_liar)
            else:
                self.play(app, 1)
        else:
            self.fail("人機局未完成結算")
        self.assertTrue(batched)
        bots = {p["id"] for p in app.room_state["players"] if p["is_bot"]}
        self.assertTrue(any(event["challenger_id"] in bots for event in app.reveals))
        self.assertEqual(len(app.settlements), 1)
        self.assert_correlated(app)
        self.click(app, app.table.btn_play_again)
        self.wait_for(lambda: app.screen_mode == "LOBBY")
        self.assertTrue(app.lobby.can_start())
        self.assertFalse(app.lobby.i_am_ready())

    def test_disconnect_processed_while_reveal_animation_is_still_active(self):
        apps = self.humans(("甲", "乙"))
        self.start_humans(apps)
        actor = next(app for app in apps if app.table.is_my_turn())
        caller = next(app for app in apps if app is not actor)
        self.play(actor, 1)
        self.wait_for(caller.table.is_my_turn)
        self.click(caller, caller.table.btn_liar)
        self.wait_for(lambda: all(a.roulette_anim for a in apps), finish_animation=False)
        self.assertTrue(all(a.presentation for a in apps))
        self.server.close()
        self.wait_for(lambda: all(a.screen_mode == "MENU" for a in apps), finish_animation=False)
        for app in apps:
            self.assertIn("連線中斷", app.status_banner)
            self.assertFalse(app.presentation)
            self.assertFalse(app.roulette_anim)
            self.assertFalse(app.pending)
            self.assertEqual(app.version, -1)

    def test_ack_cannot_unlock_old_or_unpaired_snapshot(self):
        # 在 GUI 收件邊界控制封包時間，重現 ACK 落在兩份快照之間。
        host, _ = apps = self.humans(("甲", "乙"))
        self.start_humans(apps)
        state = next(m["payload"] for m in reversed(host.received) if m["type"] == "state")
        hand = next(m["payload"] for m in reversed(host.received) if m["type"] == "hand")
        old_version = host.version
        number = 200
        host.pending[number] = "play"
        host.waiting_action = True

        def push(kind, version):
            data = state if kind == "state" else hand
            host._receive_message({"type": kind, "request_id": None,
                                   "payload": {**data, "state_version": version}})

        push("state", old_version + 1)
        push("hand", old_version + 1)
        host._receive_message({"type": "ack", "request_id": number + 1, "payload": {}})
        host.process_network_messages()
        self.assertIn(number, host.pending)
        self.assertTrue(host.waiting_action)
        host._receive_message({"type": "ack", "request_id": number, "payload": {}})
        push("state", old_version + 2)
        push("hand", old_version + 1)
        host.process_network_messages()
        self.assertTrue(host.waiting_action)
        self.assertEqual(host.version, old_version + 1)
        push("hand", old_version + 2)
        host.process_network_messages()
        self.assertFalse(host.waiting_action)
        self.assertEqual(host.version, old_version + 2)


@unittest.skipIf(pygame is None, "GUI 驗收需先安裝 requirements.txt 的 Pygame")
class GuiFontTests(unittest.TestCase):
    def test_gui_initializes_when_system_font_lookup_raises_type_error(self):
        self.enterContext(patch.dict(os.environ, {
            "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy",
        }))
        self.addCleanup(pygame.quit)
        self.enterContext(patch("client.ui.platform", "linux"))
        self.enterContext(patch("client.ui._direct_font_candidates", return_value=()))
        match = self.enterContext(patch.object(pygame.font, "match_font", side_effect=TypeError(
            "expected str, bytes or os.PathLike object, not int",
        )))
        system = self.enterContext(patch.object(pygame.font, "SysFont"))

        app = LiarsBarApp()
        app.current_screen().draw(app.screen)
        pygame.display.flip()

        self.assertEqual(app.screen_mode, "MENU")
        self.assertIsInstance(app.ui.font_xs, pygame.font.Font)
        self.assertTrue(app.ui.font_xl.get_bold())
        match.assert_called()
        system.assert_not_called()

    def test_windows_uses_existing_jhenghei_paths_without_system_font_lookup(self):
        directory, regular, bold = self.windows_font_paths()
        packaged = Path(pygame.__file__).with_name(pygame.font.get_default_font())
        copyfile(packaged, regular)
        copyfile(packaged, bold)

        with patch.dict(os.environ, {"WINDIR": str(directory), "LOCALAPPDATA": ""}), \
                patch.object(pygame.font, "Font", wraps=pygame.font.Font) as load:
            get_cjk_font(15)
            get_cjk_font(23, bold=True)

        self.assertEqual([args for args, _ in load.call_args_list],
                         [(str(regular), 15), (str(bold), 23)])

    def test_windows_falls_back_when_font_files_are_unreadable_or_missing(self):
        directory, regular, bold = self.windows_font_paths()
        packaged = Path(pygame.__file__).with_name(pygame.font.get_default_font())
        bold.write_bytes(b"invalid font")
        copyfile(packaged, regular)

        with patch.dict(os.environ, {"WINDIR": "", "SystemRoot": str(directory), "LOCALAPPDATA": ""}), \
                patch.object(pygame.font, "Font", wraps=pygame.font.Font) as load:
            self.assertTrue(get_cjk_font(23, bold=True).get_bold())
            self.assertEqual([args for args, _ in load.call_args_list],
                             [(str(bold), 23), (str(regular), 23)])
            load.reset_mock()
            regular.unlink()
            self.assertTrue(get_cjk_font(23, bold=True).get_bold())
            load.assert_called_with(None, 23)

    def windows_font_paths(self):
        pygame.font.init()
        self.addCleanup(pygame.font.quit)
        self.enterContext(patch("client.ui.platform", "win32"))
        for name in ("match_font", "SysFont"):
            self.enterContext(patch.object(pygame.font, name, side_effect=AssertionError(name)))
        directory = Path(self.enterContext(TemporaryDirectory()))
        fonts = directory / "Fonts"
        fonts.mkdir()
        return directory, fonts / "msjh.ttc", fonts / "msjhbd.ttc"

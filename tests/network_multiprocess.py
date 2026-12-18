"""以獨立 Python 程序驗收單機 TCP，並保留原有 unittest 套件。"""

import argparse
import json
import socket
import subprocess
import sys
from collections import deque
from contextlib import ExitStack
from ipaddress import IPv4Address
from queue import Empty, Queue
from threading import Thread
from time import monotonic

from common.constants import DEFAULT_HOST
from common.protocol import Message

_WAIT = 10.0


class Child:
    """持續收集子程序輸出。失敗時只清理這次啟動的程序。"""

    def __init__(self, stack: ExitStack, *args: str) -> None:
        self.label = " ".join(args)
        self.process = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-u", "-m", "tests.network_demo", *args],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8",
        )
        assert self.process.stdin is not None and self.process.stdout is not None
        self.lines: Queue[str | None] = Queue()
        self.tail: deque[str] = deque(maxlen=8)
        self.reader = Thread(target=self._read, daemon=True)
        self.reader.start()
        stack.callback(self.close)

    def _read(self) -> None:
        assert self.process.stdout is not None
        try:
            for line in self.process.stdout:
                self.lines.put(line.rstrip())
        finally:
            self.lines.put(None)

    def line(self, timeout: float = _WAIT) -> str:
        try:
            line = self.lines.get(timeout=timeout)
        except Empty:
            raise AssertionError(f"{self.label} 等待輸出逾時，最近輸出：{list(self.tail)}") from None
        if line is None:
            raise AssertionError(f"{self.label} 已結束，最近輸出：{list(self.tail)}")
        self.tail.append(line)
        return line

    def until(self, fragment: str) -> str:
        deadline = monotonic() + _WAIT
        while (remaining := deadline - monotonic()) > 0:
            line = self.line(remaining)
            if fragment in line:
                return line
        raise AssertionError(f"{self.label} 未出現 {fragment!r}，最近輸出：{list(self.tail)}")

    def command(self, value: str) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(value + "\n")
        self.process.stdin.flush()

    def wait_ok(self) -> None:
        assert self.process.wait(timeout=_WAIT) == 0, self.label

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=_WAIT)
        assert self.process.stdin is not None and self.process.stdout is not None
        self.process.stdin.close()
        self.reader.join(timeout=2)
        self.process.stdout.close()


class Peer:
    def __init__(self, stack: ExitStack, host: str, port: int) -> None:
        self.child = Child(stack, "client", "--host", host, "--port", str(port), "--json")
        self.number = 0
        self.player_id = ""
        self.event("connected")

    def event(self, kind: str) -> dict:
        line = self.child.line()
        try:
            event = json.loads(line)
        except ValueError:
            raise AssertionError(f"Client 輸出不是 NetworkEvent：{line}") from None
        assert event["kind"] == kind, event
        return event

    def message(self, kind: str, number: int | None = None) -> Message:
        message = self.event("message")["message"]
        assert (message["type"], message["request_id"]) == (kind, number), message
        return message

    def request(self, command: str) -> int:
        self.number += 1
        self.child.command(command)
        return self.number

    def join(self, expected_id: str) -> None:
        reply = self.message("ack", self.request(f"join Player-{expected_id}"))
        self.player_id = reply["payload"]["player_id"]
        assert self.player_id == expected_id, reply

    def reconnect(self) -> None:
        self.child.command("reconnect")
        self.event("connected")
        self.number = 0

    def quit(self) -> None:
        self.child.command("quit")
        self.child.wait_ok()


def _start_server(stack: ExitStack, host: str, port: int) -> tuple[Child, int]:
    child = Child(stack, "server", "--host", host, "--port", str(port), "--control-stdin")
    startup = child.until("伺服器開始監聽")
    return child, int(startup.rsplit(":", 1)[1])


def _snapshot(peer: Peer, room: list[Peer], version: int, *, active: bool = False,
              state: Message | None = None) -> Message:
    if state is None:
        state = peer.message("state")
    assert state["type"] == "state" and state["request_id"] is None, state
    payload = state["payload"]
    assert payload["state_version"] == version, state
    assert payload["phase"] == ("PLAYER_TURN" if active else "LOBBY"), state
    assert [row["player_id"] for row in payload["players"]] == [p.player_id for p in room], state
    hand = peer.message("hand")
    assert hand["payload"]["state_version"] == version, hand
    cards = [card["card_id"] for card in hand["payload"]["cards"]]
    assert cards == ([f"{peer.player_id}-card"] if active else []), hand
    return state


def _same_snapshot(room: list[Peer], version: int, *, active: bool = False) -> None:
    states = [_snapshot(peer, room, version, active=active) for peer in room]
    assert all(state == states[0] for state in states), states


def _parallel_ready(room: list[Peer], version: int) -> int:
    # 全部請求先送入四個獨立 Client 程序。不同 Socket 的先後由 Server 決定。
    requests = {peer: peer.request("ready") for peer in room}
    end_version = version + len(room)
    histories = []
    for peer in room:
        seen = []
        states = []
        for number in range(version + 1, end_version + 1):
            state = peer.event("message")["message"]
            if state["type"] == "ack":
                seen.append(state["request_id"])
                state = peer.message("state")
            states.append(_snapshot(peer, room, number, state=state))
        assert seen == [requests[peer]], seen
        histories.append(states)
    assert all(history == histories[0] for history in histories), histories
    return end_version


def _malformed_json(host: str, port: int) -> None:
    # 額外的 TCP 連線只送半個 JSON 物件，驗證格式錯誤回覆。
    with socket.create_connection((host, port), timeout=_WAIT) as connection:
        connection.sendall(b"{\n")
        with connection.makefile("rb") as received:
            reply = json.loads(received.readline())
    assert reply["type"] == "error" and reply["request_id"] is None, reply
    assert reply["payload"]["code"] == "invalid_json", reply


def verify(host: str) -> None:
    with ExitStack() as stack:
        server, port = _start_server(stack, host, 0)
        players = [Peer(stack, host, port) for _ in range(4)]
        extra = Peer(stack, host, port)
        pids = [peer.child.process.pid for peer in players]
        assert len({server.process.pid, *pids}) == 5
        print(f"{host}:{port} Server PID={server.process.pid}，四個 Client PID={pids}", flush=True)

        # 先送出四筆 join 再收回覆。每個程序從自己的 ACK 得知 Server 分配的身分。
        names = {peer: f"Player-{index}" for index, peer in enumerate(players, 1)}
        join_ids = {peer: peer.request(f"join {name}") for peer, name in names.items()}
        for peer, number in join_ids.items():
            peer.player_id = peer.message("ack", number)["payload"]["player_id"]
        room = sorted(players, key=lambda peer: peer.player_id)
        assert [peer.player_id for peer in room] == ["p1", "p2", "p3", "p4"]
        expected_names = {peer.player_id: name for peer, name in names.items()}
        for first_version, peer in enumerate(room, 1):
            for version in range(first_version, len(room) + 1):
                state = _snapshot(peer, room[:version], version)
                assert all(row["name"] == expected_names[row["player_id"]]
                           for row in state["payload"]["players"]), state
        version = len(room)
        first, second, third, _ = room
        full = extra.message("error", extra.request("join Extra"))
        assert full["payload"]["code"] == "room_full", full

        forged = first.message("error", first.request('send ready {"ready":true,"player_id":"p2"}'))
        assert forged["payload"]["code"] == "invalid_message", forged
        _malformed_json(host, port)
        first.message("rule_result", first.request("rule"))
        version = _parallel_ready(room, version)

        first.message("ack", first.request("leave"))
        first.event("disconnected")
        room.remove(first)
        version += 1
        _same_snapshot(room, version)
        extra.join("p5")
        room.append(extra)
        version += 1
        _same_snapshot(room, version)

        # 終止的是驗收程式自己建立的程序。Server 必須從 TCP 斷線得知玩家離開。
        second.child.process.kill()
        second.child.process.wait(timeout=_WAIT)
        room.remove(second)
        version += 1
        _same_snapshot(room, version)
        first.reconnect()
        first.join("p6")
        assert first.number == 1
        room.append(first)
        version += 1
        _same_snapshot(room, version)

        third.message("ack", third.request("start"))
        version += 1
        _same_snapshot(room, version, active=True)
        print(f"{host}:{port} 四人狀態與私人手牌通過，版本 {version}", flush=True)

        # 先讓 Client 主動關閉，確認 Server 釋放全部連線後再重綁同一個埠。
        # 共七條：初始五條、無效 JSON 的一條、first 重新連線的一條。
        for peer in room:
            peer.quit()
        for _ in range(7):
            server.until("連線已關閉")
        server.command("stop")
        server.until("伺服器已停止")
        server.wait_ok()

        restarted, actual_port = _start_server(stack, host, port)
        assert actual_port == port
        probe = Peer(stack, host, port)
        probe.join("p1")
        _same_snapshot([probe], 1)
        restarted.command("stop")
        probe.event("disconnected")
        restarted.until("伺服器已停止")
        restarted.wait_ok()
        probe.quit()
    print(f"{host}:{port} 單機多程序 TCP 驗收 OK", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="單機四人 TCP 多程序驗收")
    parser.add_argument("--ipv4", type=IPv4Address, help="同機非 loopback 的網卡 IPv4")
    args = parser.parse_args()
    if args.ipv4 is not None and (
        args.ipv4.is_loopback or args.ipv4.is_unspecified or args.ipv4.is_multicast
    ):
        parser.error("--ipv4 請指定本機網卡的實際 IPv4")
    verify(DEFAULT_HOST)
    if args.ipv4 is not None:
        verify(str(args.ipv4))


if __name__ == "__main__":
    main()
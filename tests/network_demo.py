"""A 網路模組的命令列展示工具。Server 與 Client 由各自的程序啟動。"""

import argparse
import json
import logging
import os
import sys
from queue import Empty
from threading import Event, Lock, Thread

from client.network import ClientNetwork
from common.constants import DEFAULT_HOST, DEFAULT_PORT, MAX_PLAYERS
from common.protocol import GameResult, Message, NetworkEvent
from server.server import TCPServer
from tests.test_network_dispatch import ScriptedGame


class DemoGame(ScriptedGame):
    """重用第四階段的固定快照，補上展示滿房及重複加入用的拒絕回覆。"""

    def handle(self, player_id: str | None, request: Message) -> GameResult:
        kind = request["type"]
        error = None
        if kind == "join":
            if player_id is not None:
                error = ("already_joined", "這條連線已加入")
            elif len(self.players) >= MAX_PLAYERS:
                error = ("room_full", "房間已滿")
            elif self.phase != "LOBBY":
                error = ("wrong_phase", "請在大廳加入")
        elif kind != "rule_query" and player_id is None:
            error = ("not_joined", "請先加入")

        if error is None:
            return super().handle(player_id, request)
        code, detail = error
        reply = Message(type="error", request_id=request["request_id"],
                        payload={"code": code, "message": detail})
        return GameResult(reply=reply, public_messages=[], private_messages={})


def _stop_on_command(server: TCPServer) -> None:
    # 驗收程式透過子程序的 stdin 要求關閉，Windows 與 Linux 都走 close()。
    for line in sys.stdin:
        if line.strip() == "stop":
            server.close()
            return


def _run_server(host: str, port: int, control_stdin: bool) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    server = TCPServer(host=host, port=port, game=DemoGame())
    if control_stdin:
        Thread(target=_stop_on_command, args=(server,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def _describe(event: NetworkEvent) -> str:
    if event["kind"] != "message":
        return f"{event['kind']} {event['detail'] or ''}".rstrip()
    message = event["message"]
    kind, number, payload = message["type"], message["request_id"], message["payload"]
    if kind == "state":
        players = ", ".join(f"{row['player_id']}:{row['name']}" for row in payload["players"])
        return f"state v{payload['state_version']} {payload['phase']} [{players}]"
    suffix = f" #{number}" if number is not None else ""
    return f"{kind}{suffix} {json.dumps(payload, ensure_ascii=False)}"


def _run_client(host: str, port: int, json_output: bool) -> None:
    client = ClientNetwork()
    stopping = Event()
    output_lock = Lock()

    def emit(text: str) -> None:
        with output_lock:
            print(text, flush=True)

    def show_events() -> None:
        while not stopping.is_set():
            try:
                event = client.events.get(timeout=0.1)
            except Empty:
                continue
            # 驗收模式每行輸出一筆原始 NetworkEvent。手動模式顯示可讀的快照摘要。
            emit(json.dumps(event, ensure_ascii=True) if json_output else _describe(event))

    if not json_output:
        emit(f"Client PID {os.getpid()}。指令：join 名稱 | ready | start | rule | leave | reconnect | quit")
        emit('任意請求：send 類型 JSON物件，例如 send challenge {"round_id":1,"turn_id":1}')
    client.connect(host, port)
    reader = Thread(target=show_events, daemon=True)
    reader.start()
    try:
        for line in sys.stdin:
            command, _, argument = line.strip().partition(" ")
            try:
                if command == "quit":
                    break
                if command == "reconnect":
                    client.close()
                    client.connect(host, port)
                elif command == "join":
                    client.send("join", {"name": argument.strip()})
                elif command == "ready":
                    client.send("ready", {"ready": True})
                elif command == "rule":
                    client.send("rule_query", {"rule_id": None})
                elif command in {"start", "leave"}:
                    client.send(command, {})
                elif command == "send":
                    kind, _, encoded = argument.partition(" ")
                    payload = json.loads(encoded)
                    if not isinstance(payload, dict):
                        raise ValueError("payload 必須是 JSON 物件")
                    client.send(kind, payload)
                elif command:
                    raise ValueError(f"未知指令 {command}")
            except (ValueError, ConnectionError) as exc:
                print(f"指令失敗：{exc}", file=sys.stderr, flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        stopping.set()
        client.close()
        reader.join()


def main() -> None:
    parser = argparse.ArgumentParser(description="TCP 網路展示")
    roles = parser.add_subparsers(dest="role", required=True)
    server = roles.add_parser("server")
    client = roles.add_parser("client")
    for role in (server, client):
        role.add_argument("--host", default=DEFAULT_HOST)
        role.add_argument("--port", type=int, default=DEFAULT_PORT)
    server.add_argument("--control-stdin", action="store_true", help="驗收程式用的停止指令")
    client.add_argument("--json", action="store_true", help="逐行輸出原始 NetworkEvent")
    args = parser.parse_args()
    minimum = 0 if args.role == "server" else 1
    if not minimum <= args.port <= 65535:
        parser.error(f"埠必須介於 {minimum} 與 65535")
    if args.role == "server":
        _run_server(args.host, args.port, args.control_stdin)
    else:
        _run_client(args.host, args.port, args.json)


if __name__ == "__main__":
    main()
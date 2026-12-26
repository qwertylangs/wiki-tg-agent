"""Единая точка синхронизации, локальный клиент и управление остановкой."""
import http.client
from pathlib import Path
import socket
import subprocess
import sys
import threading

from wiki_agent.orchestrator.workspace import Workspace, RollbackFailed
from wiki_agent.rpc import post, server, valid_request

LOCAL = "127.0.0.1"
ERRORS = {
    "login": "Не удалось подтвердить вход ChatGPT. Проверь make login.",
    "limit": "Лимит Codex исчерпан.",
    "timeout": "Codex превысил отведённое время.",
    "codex": "Ошибка Codex.",
}
UNKNOWN = "Результат предыдущей операции неизвестен. Запросы остановлены до сверки состояния."
TRANSPORT = (OSError, http.client.HTTPException, ValueError)


def sync(*args):
    with open("/run/secrets/b2", "rb") as config:
        subprocess.run([sys.executable, "/app/wiki_agent/orchestrator/sync_worker.py", *args], stdin=config, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def check_remote(files):
    import hashlib
    import json
    manifest = {str(path): hashlib.sha256(body).hexdigest() if body is not None else None
                for path, body in files.items()}
    sync("verify", json.dumps(manifest, ensure_ascii=False))


def result(code, text):
    return {"code": code, "text": text}


class Orchestrator:
    def __init__(self, state=Path("/state"), notes=Path("/wiki"), work=Path("/work")):
        self.workspace = Workspace(notes, work)
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.pending = state / "codex-pending"

    def drain(self, _):
        self.stopping.set()
        with self.lock:
            return {"ok": True}

    def resume(self, _):
        self.stopping.clear()
        return {"ok": True}

    def ask(self, channel, data):
        if not valid_request(data, channel):
            return result(1, "Некорректный запрос.")
        with self.lock:
            if self.stopping.is_set():
                return result(1, "Сервис останавливается.")
            if self.pending.exists():
                return result(1, UNKNOWN)
            try:
                if not post("wiki", "/login", {}).get("ok"):
                    return result(1, ERRORS["login"])
            except TRANSPORT:
                return result(1, "Сервис wiki недоступен.")
            try:
                sync()
                self.workspace.prepare()
                self.pending.touch(exist_ok=False)
            except (OSError, subprocess.CalledProcessError):
                return result(1, "Не удалось обновить вики. Codex не запускался.")

            # При потере ответа Codex может продолжать запись. Сохраняем маркер
            # и не начинаем новый обмен до сверки, даже после перезапуска.
            try:
                reply = post("wiki", "/" + channel, data)
            except TRANSPORT:
                return result(2, UNKNOWN)
            if not isinstance(reply, dict) or reply.get("error") == "busy":
                return result(2, UNKNOWN)
            answer = reply.get("answer")
            changed = {}
            failure = ""
            if not isinstance(answer, str) or not answer.strip():
                failure = ERRORS.get(reply.get("error"), ERRORS["codex"])
            else:
                try:
                    ws = self.workspace
                    delta = ws.changes(data)
                    if delta:
                        check_remote({p: ws.before.get(p) for p in delta})
                        ws.apply(delta)
                        changed = delta
                except subprocess.CalledProcessError:
                    failure = "Правки не приняты. Конфликт версий или ошибка сверки с B2."
                except RollbackFailed:
                    return result(2, UNKNOWN)
                except (ValueError, OSError) as exc:
                    reason = str(exc) if type(exc) is ValueError else "Не удалось проверить или записать файлы"
                    failure = "Правки не приняты. " + reason
            try:
                sync()
                if changed:
                    check_remote(changed)
                    answer += "\n\nЗапись в B2 подтверждена."
            except (OSError, ValueError, subprocess.CalledProcessError):
                if not changed:
                    self.pending.unlink()
                paths = ", ".join(map(str, sorted(changed)))
                return result(3, (failure + paths + " Запись в B2 не подтверждена.").strip())
            self.pending.unlink()
            return result(2, failure) if failure else result(0, answer)


def serve():
    app = Orchestrator()
    bot_ip = socket.gethostbyname("telegram-entry")
    telegram = server((bot_ip, 8080), {
        "/ask": lambda data: app.ask("telegram", data),
    })
    local = server((LOCAL, 8080), {
        "/ask": lambda data: app.ask("terminal", data),
        "/drain": app.drain,
        "/resume": app.resume,
    })
    threading.Thread(target=telegram.serve_forever, daemon=True).start()
    local.serve_forever()


def client(action):
    data = {"question": sys.stdin.read()} if action == "ask" else {}
    try:
        reply = post(LOCAL, "/" + action, data)
    except TRANSPORT:
        sys.exit("Нет связи с оркестратором. Проверь make status.")
    if action == "ask":
        print(reply["text"], file=sys.stderr if reply["code"] else sys.stdout)
        return reply["code"]
    return 0 if reply.get("ok") else 1


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(client(sys.argv[1]))
    serve()

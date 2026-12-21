"""Единая точка синхронизации, локальный клиент и управление остановкой."""
import http.client
from pathlib import Path
import socket
import subprocess
import sys
import threading

from rpc import post, server

LOCAL = "127.0.0.1"
ERRORS = {
    "login": "Не удалось подтвердить вход ChatGPT. Проверь make login.",
    "limit": "Лимит Codex исчерпан.",
    "timeout": "Codex превысил отведённое время.",
    "codex": "Ошибка Codex.",
}
UNKNOWN = "Связь с wiki прервана. Запросы остановлены до сверки состояния."
TRANSPORT = (OSError, http.client.HTTPException, ValueError)


def sync():
    with open("/run/secrets/b2", "rb") as config:
        subprocess.run([sys.executable, "/app/sync_worker.py"], stdin=config, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def result(code, text):
    return {"code": code, "text": text}


class Orchestrator:
    def __init__(self, state=Path("/state")):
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
        question = data.get("question")
        material = data.get("material", "")
        if (not isinstance(question, str) or not question.strip()
                or not isinstance(material, str) or data.keys() - {"question", "material"}):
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
            failure = ""
            if not isinstance(answer, str) or not answer.strip():
                failure = ERRORS.get(reply.get("error"), ERRORS["codex"])
                if channel == "terminal":
                    failure += " Возможны частичные правки."
            self.pending.unlink()
            try:
                sync()
            except (OSError, subprocess.CalledProcessError):
                return result(3, (failure + " Запись в B2 не подтверждена.").strip())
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

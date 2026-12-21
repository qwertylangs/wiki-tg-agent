"""Запуск на хосте с доступом к Docker Compose."""
from contextlib import contextmanager
from functools import cache
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

from sync_worker import check_scope

HERE = Path(__file__).resolve().parent


def docker(scope, *args, data=b"", capture=True):
    check_scope(scope)
    cmd = ["docker", "compose", "-p", "wiki-" + scope.lower(), "-f", "compose.yaml", "-f", "compose.sync.yaml",
           *args]
    if os.getenv("WIKI_SUDO") == "1":
        cmd = ["sudo", "-n", "env", f"WIKI_SCOPE={scope}", *cmd]
    return subprocess.run(cmd, input=data, cwd=HERE, stdout=subprocess.PIPE if capture else None,
                          env={**os.environ, "WIKI_SCOPE": scope}, check=True).stdout


def compose(scope, service, *args, data=b""):
    return docker(scope, "exec", "-T", service, *args, data=data)


def exchange(scope, action="sync", text=""):
    check_scope(scope)
    path = Path(os.environ.get("WIKI_B2_FILE", "~/.config/wiki-sync.env")).expanduser()
    config = read_config(path)
    payload = json.dumps(dict(config=config, text=text)).encode()
    return compose(scope, "sync", "python", "-B", "/app/sync_worker.py", scope, action, data=payload)


@cache
def read_config(path):
    config = {}
    for line in path.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and key in ("B2_ENDPOINT", "B2_BUCKET", "B2_KEY_ID", "B2_APPLICATION_KEY"):
            config[key] = value.strip().strip("'\"")
    return config


@contextmanager
def lock(scope):
    check_scope(scope)
    directory = HERE / "runtime"
    directory.mkdir(exist_ok=True, mode=0o700)
    with (directory / (scope + ".lock")).open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def ask(scope, prompt):
    return compose(scope, "wiki", "codex", "exec", "--ephemeral",
                   "--skip-git-repo-check", "--cd", "/wiki", "-",
                   data=f"$wiki-agent\n{prompt}\n".encode()).decode().strip()


def handle(scope, prompt):
    with lock(scope):
        try:
            exchange(scope)
        except (OSError, subprocess.CalledProcessError):
            return 1, "Ошибка синхронизации с B2. Codex не запускался."
        try:
            response = ask(scope, prompt)
            status = 0
        except (OSError, subprocess.CalledProcessError):
            response = "Ошибка Codex. Возможны частичные правки."
            status = 2
        try:
            exchange(scope)
        except (OSError, subprocess.CalledProcessError):
            return 3, response + "\nИзменения остались локально. Запись в B2 не подтверждена."
        return status, response + "\nСинхронизация с B2 завершена."


def manage(scope, action):
    check_scope(scope)
    if action in ("status", "logs"):
        args = ["ps", "--all"] if action == "status" else ["logs", "--tail", "100"]
        docker(scope, *args, capture=False)
        return

    start = ["up", "-d", "--build", "--wait"]
    commands = {
        "up": start, "start": start, "update": start,
        "down": ["down"], "stop": ["stop"],
        "restart": [*start, "--force-recreate"],
    }
    if action not in commands:
        sys.exit("Неизвестная команда управления")
    with lock(scope):
        if action == "update":
            if subprocess.check_output(["git", "status", "--porcelain"], cwd=HERE):
                sys.exit("В рабочем каталоге есть изменения. Обновление отменено.")
            subprocess.run(["git", "pull", "--ff-only"], cwd=HERE, check=True)
        docker(scope, *commands[action], capture=False)


if __name__ == "__main__":
    scope = os.getenv("WIKI_SCOPE")
    if not scope:
        sys.exit("Задай WIKI_SCOPE для выбора папки вики.")
    if len(sys.argv) > 2:
        sys.exit("Укажи одну команду управления.")
    if len(sys.argv) == 2:
        manage(scope, sys.argv[1])
    else:
        code, message = handle(scope, sys.stdin.read())
        print(message)
        sys.exit(code)

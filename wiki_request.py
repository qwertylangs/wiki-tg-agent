"""Терминальный клиент Wiki Agent. Запускается на хосте."""
import fcntl
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ERRORS = (OSError, subprocess.CalledProcessError)


def compose(*args, **kwargs):
    return subprocess.run(["docker", "compose", *args], cwd=HERE, check=True, **kwargs)


def sync():
    path = Path(os.getenv("WIKI_B2_FILE", "~/.config/wiki-sync.env")).expanduser()
    with path.open("rb") as config:
        compose("exec", "-T", "sync", "python", "-B", "/app/sync_worker.py", stdin=config)


def ask(prompt):
    try:
        compose("exec", "-T", "wiki", "codex", "login", "status", capture_output=True)
    except ERRORS:
        sys.exit("Не удалось подтвердить вход Codex. Проверь make status и выполни make login.")
    try:
        sync()
    except ERRORS as error:
        sys.exit(f"Не удалось обновить вики. Codex не запускался. {error}")

    try:
        result = compose("exec", "-T", "wiki", "codex", "exec", "--ephemeral",
                         "--skip-git-repo-check", "--sandbox", "danger-full-access", "-",
                         input=f"$wiki-agent\n{prompt}\n", text=True, stdout=subprocess.PIPE)
        status = 0
    except ERRORS:
        print("Ошибка Codex. Возможны частичные правки.", file=sys.stderr)
        status = 2

    try:
        sync()
    except ERRORS as error:
        print(f"Изменения остались локально. Запись в B2 не подтверждена. {error}", file=sys.stderr)
        return 3
    if status == 0:
        print(result.stdout.strip())
    return status


def main():
    if os.getenv("WIKI_SCOPE", "Knowledge") != "Knowledge":
        sys.exit("Поддерживается только Knowledge/. Проверь WIKI_SCOPE перед запуском.")
    action = sys.argv[1] if len(sys.argv) > 1 else "ask"
    if action == "ask":
        prompt = input("Вопрос: ") if sys.stdin.isatty() else sys.stdin.read()
        if not prompt.strip():
            sys.exit("Введи вопрос или просьбу изменить заметку.")

    (HERE / "runtime").mkdir(mode=0o700, exist_ok=True)
    with (HERE / "runtime/Knowledge.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action == "ask":
            return ask(prompt)
        if action == "update":
            if subprocess.check_output(["git", "status", "--porcelain"], cwd=HERE):
                sys.exit("В рабочем каталоге есть изменения. Обновление отменено.")
            subprocess.run(["git", "pull", "--ff-only"], cwd=HERE, check=True)
        if action in ("start", "restart", "update"):
            volume = os.getenv("WIKI_CODEX_VOLUME") or "wiki-agent_codex"
            subprocess.run(["docker", "volume", "create", "--", volume],
                           check=True, stdout=subprocess.DEVNULL)
            extra = ["--force-recreate"] if action == "restart" else []
            compose("up", "-d", "--build", "--wait", *extra)
        elif action == "stop":
            compose("stop")
        else:
            sys.exit("Неизвестная команда управления.")


if __name__ == "__main__":
    sys.exit(main())

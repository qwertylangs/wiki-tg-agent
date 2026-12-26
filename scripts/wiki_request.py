"""Терминальный клиент и управление Compose на хосте."""
import fcntl
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parents[1]
ALL = ("--profile", "telegram")


def compose(*args, **kwargs):
    return subprocess.run(["docker", "compose", *args], cwd=HERE, check=True, **kwargs)


def client(action, **kwargs):
    compose("exec", "-T", "orchestrator", "python", "orchestrator.py", action, **kwargs)


def skill_revision(update):
    cached = HERE / "runtime/skills.rev"
    if not update and cached.exists():
        rev = cached.read_text().strip()
    else:
        rev = subprocess.check_output(
            ["git", "ls-remote", "--exit-code", "https://github.com/qwertylangs/agent-skills.git",
             "refs/heads/main"], timeout=30).decode().partition("\t")[0]
    if not re.fullmatch("[a-f0-9]{40}", rev):
        raise ValueError("Некорректная ревизия agent-skills")
    return rev


def manage(action):
    if action not in {"start", "restart", "update", "stop"}:
        sys.exit("Неизвестная команда управления.")
    if action == "update" and subprocess.check_output(["git", "status", "--porcelain"], cwd=HERE):
        sys.exit("В рабочем каталоге есть изменения. Обновление отменено.")

    running = compose(*ALL, "ps", "--services", "--status", "running",
                      capture_output=True, text=True).stdout.split()
    draining = "orchestrator" in running
    if draining:
        client("drain")
    try:
        if action == "stop":
            compose(*ALL, "stop")
            return
        if action == "update":
            subprocess.run(["git", "pull", "--ff-only"], cwd=HERE, check=True)
        for key, default in [("WIKI_TELEGRAM_FILE", "~/.config/wiki-telegram.env"),
                             ("WIKI_B2_FILE", "~/.config/wiki-sync.env")]:
            os.environ[key] = str(Path(os.getenv(key) or default).expanduser().resolve())
        telegram = Path(os.environ["WIKI_TELEGRAM_FILE"]).is_file()
        profile = ALL if telegram else ()
        revision = skill_revision(action == "update")
        os.environ["SKILLS_REV"] = revision
        compose(*profile, "build", "wiki", "orchestrator", *(["bot"] if telegram else []))
        cached = HERE / "runtime/skills.rev"
        cached.with_suffix(".tmp").write_text(revision)
        cached.with_suffix(".tmp").replace(cached)
        volume = os.getenv("WIKI_CODEX_VOLUME") or "wiki-agent_codex"
        subprocess.run(["docker", "volume", "create", "--", volume],
                       check=True, stdout=subprocess.DEVNULL)
        if "bot" in running:
            compose(*ALL, "stop", "bot")
        extra = ["--force-recreate"] if action == "restart" else []
        compose(*profile, "up", "-d", "--no-build", "--wait", *extra, "wiki", "orchestrator")
    except BaseException:
        if draining:
            client("resume")
        raise
    if draining:
        client("resume")
    if telegram:
        compose(*ALL, "up", "-d", "--no-build", "--no-deps", "--force-recreate", "--wait", "bot")


def main():
    if os.getenv("WIKI_SCOPE", "Knowledge") != "Knowledge":
        sys.exit("Поддерживается только Knowledge/. Проверь WIKI_SCOPE перед запуском.")
    action = sys.argv[1] if len(sys.argv) > 1 else "ask"
    if action == "ask":
        prompt = input("Вопрос: ") if sys.stdin.isatty() else sys.stdin.read()
        if not prompt.strip():
            sys.exit("Введи вопрос или просьбу изменить заметку.")
        client("ask", input=prompt, text=True)
        return
    (HERE / "runtime").mkdir(mode=0o700, exist_ok=True)
    with (HERE / "runtime/Knowledge.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        manage(action)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)

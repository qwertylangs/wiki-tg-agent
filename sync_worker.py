"""Одноразовый процесс синхронизации. Конфигурация B2 поступает через stdin."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import UUID

NOTE = "Проверка VPS.md"


def check_scope(scope):
    if scope == "Knowledge":
        return
    token = scope.removeprefix("Sync-test-")
    if scope != f"Sync-test-{UUID(token)}" or UUID(token).version != 4:
        raise ValueError("Недопустимый префикс B2")


def remote(config, scope):
    check_scope(scope)
    endpoint = config["B2_ENDPOINT"].rstrip("/")
    match = re.fullmatch(r"(?:https://)?s3\.([a-z0-9-]+)\.backblazeb2\.com", endpoint)
    bucket = config["B2_BUCKET"]
    if not match or not re.fullmatch(r"[a-zA-Z0-9-]{6,63}", bucket):
        raise ValueError("Проверьте адрес B2 и имя бакета")
    region = match[1]
    settings = dict(TYPE="s3", PROVIDER="Other", FORCE_PATH_STYLE="true",
                    NO_CHECK_BUCKET="true", REGION=region,
                    ENDPOINT=f"https://s3.{region}.backblazeb2.com",
                    ACCESS_KEY_ID=config["B2_KEY_ID"],
                    SECRET_ACCESS_KEY=config["B2_APPLICATION_KEY"])
    return f"b:{bucket}/{scope}", {"RCLONE_CONFIG_B_" + k: v for k, v in settings.items()}


def bisync(root, wiki, state, run):
    marker = state / "initialized"
    args = ["bisync", root, str(wiki), "--workdir", str(state),
            "--conflict-resolve", "newer"]
    if not marker.exists():
        if any(wiki.iterdir()) or any(state.iterdir()):
            raise RuntimeError("Проверьте локальную копию и состояние bisync")
        args.append("--resync")
    elif marker.read_text() != root or len(list(state.glob("*.lst"))) < 2:
        raise RuntimeError("Состояние bisync отсутствует или изменился путь B2")
    run(*args)
    marker.write_text(root)


def main():
    scope, action = sys.argv[1:]
    if scope != os.environ["WIKI_SCOPE"]:
        raise ValueError("Папка запроса не совпадает с томом контейнера")
    request = json.load(sys.stdin)
    root, settings = remote(request["config"], scope)

    def run(*args, data=b""):
        subprocess.run(["rclone", "--config", "/dev/null", *args], input=data,
                       env={**os.environ, **settings}, check=True)

    if action == "sync":
        bisync(root, Path("/wiki"), Path("/state"), run)
    elif scope.startswith("Sync-test-"):
        # Независимая сторона E2E. Путь задаёт только этот процесс.
        if action == "seed":
            run("rcat", f"{root}/Index.md", data="# Проверка\n\n[[Проверка VPS]]\n".encode())
        elif action == "list":
            run("lsjson", root, "--recursive", "--files-only")
        elif action == "read":
            run("cat", f"{root}/{NOTE}")
        elif action == "write":
            run("rcat", f"{root}/{NOTE}", data=request["text"].encode())
        else:
            raise ValueError("Неизвестная операция")
    else:
        raise ValueError("Тестовая операция вне тестовой папки")


if __name__ == "__main__":
    main()

"""Двусторонний обмен Knowledge/ с B2. Настройки поступают через stdin."""
import os
from pathlib import Path
import re
import subprocess
import sys


def remote(stream):
    config = {}
    for line in stream:
        key, sep, value = line.partition("=")
        if sep:
            config[key] = value.strip().strip("'\"")

    endpoint = config["B2_ENDPOINT"].rstrip("/")
    match = re.fullmatch(r"(?:https://)?s3\.([a-z0-9-]+)\.backblazeb2\.com", endpoint)
    bucket = config["B2_BUCKET"]
    if not match or not re.fullmatch(r"[a-zA-Z0-9-]{6,63}", bucket):
        sys.exit("Проверьте адрес B2 и имя бакета")
    region = match[1]
    settings = dict(TYPE="s3", PROVIDER="Other", FORCE_PATH_STYLE="true",
                    NO_CHECK_BUCKET="true", REGION=region,
                    ENDPOINT=f"https://s3.{region}.backblazeb2.com",
                    ACCESS_KEY_ID=config["B2_KEY_ID"],
                    SECRET_ACCESS_KEY=config["B2_APPLICATION_KEY"])
    env = {**os.environ, **{"RCLONE_CONFIG_B_" + k: v for k, v in settings.items()}}

    return f"b:{bucket}/Knowledge", env


def main():
    root, env = remote(sys.stdin)
    if sys.argv[1:]:
        import json
        import hashlib
        if len(sys.argv) != 3 or sys.argv[1] != "verify":
            sys.exit(1)
        expected = json.loads(sys.argv[2])
        cmd = ["rclone", "--config", "/dev/null"]
        objects = json.loads(subprocess.check_output(
            [*cmd, "lsjson", root, "--recursive", "--files-only"], env=env))
        paths = {o["Path"] for o in objects}
        for path, digest in expected.items():
            if path not in paths:
                if digest is not None:
                    sys.exit(1)
                continue
            if digest is None:
                sys.exit(1)
            data = subprocess.check_output([*cmd, "cat", root + "/" + path], env=env)
            if hashlib.sha256(data).hexdigest() != digest:
                sys.exit(1)
        return
    marker = Path("/state/initialized")
    cmd = ["rclone", "--config", "/dev/null", "bisync", root, "/wiki",
           "--workdir", "/state", "--conflict-resolve", "newer"]
    if not marker.exists():
        if any(Path("/wiki").iterdir()) or any(marker.parent.iterdir()):
            sys.exit("Проверьте локальную копию и состояние bisync")
        cmd.append("--resync")
    elif marker.read_text() != root or len(list(marker.parent.glob("*.lst"))) < 2:
        sys.exit("Состояние bisync отсутствует или изменился путь B2")
    subprocess.run(cmd, env=env, check=True)
    marker.write_text(root)


if __name__ == "__main__":
    main()

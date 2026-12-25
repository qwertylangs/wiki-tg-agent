"""Одноразовый Compose с заглушками вместо внешних сервисов и отдельными томами."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import time
import uuid

import pytest

pytestmark = pytest.mark.skipif(os.getenv("STACK_TEST") != "1", reason="нужен STACK_TEST=1")
ROOT = Path(__file__).resolve().parents[1]


def test_stack(tmp_path):
    project = "wiki-test-" + uuid.uuid4().hex[:10]
    telegram = tmp_path / "telegram.env"
    telegram.write_text("TELEGRAM_OWNER_ID=42\nTELEGRAM_BOT_TOKEN=1234:FAKE_TOKEN\n")
    b2 = tmp_path / "b2.env"
    b2.write_text("B2_APPLICATION_KEY=TEST_SECRET\n")
    worker = tmp_path / "worker.py"
    worker.write_text("""
import sys
from pathlib import Path
assert "TEST_SECRET" in sys.stdin.read()
if sys.argv[1:]: sys.exit(0)
with open("/state/passes", "a") as f:
    f.write("x")
Path("/wiki/Index.md").touch()
Path("/wiki/English").mkdir(exist_ok=True)
Path("/wiki/English/private.md").write_text("private")
Path("/wiki/.hidden.md").touch()
""")
    override = tmp_path / "override.json"
    override.write_text(json.dumps({"services": {
        "wiki": {"image": "wiki-agent-check-wiki", "volumes": [
            f"{ROOT}/tests/fixture_codex:/test/codex:ro"],
            "environment": {"PATH": "/test:/usr/local/bin:/usr/bin:/bin"}},
        "orchestrator": {"image": "wiki-agent-check-orchestrator",
                         "volumes": [f"{worker}:/app/sync_worker.py:ro"]},
        "bot": {"image": "wiki-agent-check-bot", "command": ["python", "fixture_bot.py"],
                "volumes": [f"{ROOT}/tests/fixture_bot.py:/app/fixture_bot.py:ro"]}
    }}))
    env = dict(os.environ, COMPOSE_PROJECT_NAME=project, WIKI_CODEX_TIMEOUT_SECONDS="1",
               WIKI_NOTES_VOLUME=project+"-notes", WIKI_STATE_VOLUME=project+"-state",
               WIKI_CODEX_VOLUME=project+"-codex", WIKI_TELEGRAM_FILE=str(telegram),
               WIKI_B2_FILE=str(b2), COMPOSE_FILE=f"{ROOT}/compose.yaml:{override}")

    def command(*args, check=True, data=None):
        if args[0] == "make" and not shutil.which("make"):
            args = (sys.executable, "wiki_request.py", *args[1:])
        return subprocess.run(args, cwd=ROOT, env=env, input=data, text=True, capture_output=True,
                              check=check, timeout=180)

    def dc(*args, **opts):
        return command("docker", "compose", "--profile", "telegram", *args, **opts)

    def passes():
        return dc("exec", "-T", "orchestrator", "cat", "/state/passes").stdout

    def wait_bot():
        for _ in range(25):
            if not dc("exec", "-T", "bot", "test", "-e", "/tmp/complete", check=False).returncode:
                return
            time.sleep(.4)
        pytest.fail(dc("logs", "--tail", "10").stdout)

    try:
        boot = command("make", "start", check=False)
        assert not boot.returncode, boot.stderr[-1500:]
        wait_bot()
        ids = dc("ps", "-q").stdout.split()
        assert len(ids) == 3 and passes() == "xxxx"
        for name in ("wiki", "orchestrator", "bot"):
            assert not dc("port", name, "8080", check=False).stdout.strip()
            dc("exec", "-T", name, "test", "!", "-S", "/var/run/docker.sock")
        dc("exec", "-T", "wiki", "python", "-c", """
import os, socket
assert 'TEST_SECRET' not in str(os.environ) and 'FAKE_TOKEN' not in str(os.environ)
assert not os.path.exists('/run/secrets/b2') and not os.path.exists('/run/secrets/telegram')
for addr in ['orchestrator', 'telegram-entry']:
    try:
        socket.create_connection((addr,8080), timeout=1)
    except OSError:
        continue
    raise AssertionError(addr)
""")
        dc("exec", "-T", "wiki", "sh", "-ec",
           "test ! -e /wiki/English && test ! -e /wiki/.hidden.md && touch /wiki/stale.md")
        dc("exec", "-T", "orchestrator", "test", "!", "-e", "/wiki/stale.md")
        for request in ("write", "read"):
            assert "terminal ok" in command("make", "ask", data=request).stdout
        assert passes() == "xxxxxxxx" and sorted(ids) == sorted(dc("ps", "-q").stdout.split())
        timeout = command("make", "ask", data="hang", check=False)
        assert timeout.returncode and "время" in timeout.stderr and len(passes()) == 10
        assert dc("exec", "-T", "orchestrator", "cat", "/wiki/new.md").stdout.strip()=="hello"
        dc("exec", "-T", "orchestrator", "touch", "/state/codex-pending")
        blocked = command("make", "ask", data="test", check=False)
        assert blocked.returncode and "сверки" in blocked.stderr
        dc("exec", "-T", "orchestrator", "unlink", "/state/codex-pending")
        command("make", "restart")
        wait_bot()
        assert len(passes()) == 14
        assert "terminal ok" in command("make", "ask", data="read").stdout
        telegram.rename(tmp_path / "removed")
        command("make", "start")
        assert len(dc("ps", "-q").stdout.split()) == 2
        assert "terminal ok" in command("make", "ask", data="last").stdout
        assert len(passes()) == 18
        logs = dc("logs").stdout
        assert all(marker not in logs for marker in ["TEST_SECRET", "FAKE_TOKEN", "test-marker"])
    finally:
        dc("down", "--volumes", check=False)
        command("docker", "volume", "rm", project + "-codex", check=False)

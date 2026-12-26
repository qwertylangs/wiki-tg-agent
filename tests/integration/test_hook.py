"""Настоящий CLI, локальный Responses API, без сети и сессии ChatGPT."""
import os
from pathlib import Path
import subprocess

import pytest


@pytest.mark.skipif(os.getenv("STACK_TEST") != "1", reason="нужен STACK_TEST=1")
def test_hook():
    subprocess.run(["docker", "run", "--rm", "--init", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--tmpfs", "/tmp:mode=1777",
        "--tmpfs", "/wiki:uid=1000,gid=1000", "--tmpfs", "/home/node/.codex:uid=1000,gid=1000",
        "--network=none", "-v", f"{Path(__file__).resolve().parents[1] / 'fixtures/fixture_model.py'}:/probe.py:ro",
        "wiki-agent-check-wiki", "python", "/probe.py"], check=True, timeout=90)

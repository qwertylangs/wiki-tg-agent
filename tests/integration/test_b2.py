"""Настоящий тестовый бакет, случайный изолированный префикс, без Codex."""
import os
from pathlib import Path
import subprocess
import uuid

import pytest


@pytest.mark.skipif(os.getenv("B2_TEST") != "1", reason="нужен B2_TEST=1")
def test_b2(tmp_path):
    root = Path(__file__).resolve().parents[2]
    config = Path.home()/".config/wiki-sync-test.env"
    assert config.is_file() and not config.is_symlink()
    prefix = "integration-" + uuid.uuid4().hex
    source = (root / "src/wiki_agent/orchestrator/sync_worker.py").read_text()
    assert source.count('f"b:{bucket}/Knowledge"') == 1
    worker = tmp_path/"sync_worker.py"
    worker.write_text(source.replace('f"b:{bucket}/Knowledge"', f'f"b:{{bucket}}/{prefix}/Knowledge"'))
    subprocess.run(["docker","run","--rm","--read-only","--cap-drop=ALL",
        "--tmpfs","/wiki:uid=1000,gid=1000","--tmpfs","/state:uid=1000,gid=1000",
        "--tmpfs","/work:uid=1000,gid=1000","--tmpfs","/tmp",
        "-v",f"{config}:/run/secrets/b2:ro","-v",f"{worker}:/app/wiki_agent/orchestrator/sync_worker.py:ro",
        "-v",f"{root}/tests/fixtures/fixture_b2.py:/app/check.py:ro",
        "wiki-agent-check-orchestrator","python","/app/check.py"],check=True,timeout=420)

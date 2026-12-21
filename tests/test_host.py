import io
from unittest.mock import Mock

import pytest

import wiki_request as host


@pytest.mark.parametrize("action", ["stop", "restart", "update", "start"])
def test_management(monkeypatch, tmp_path, action):
    log = []
    monkeypatch.setenv("WIKI_TELEGRAM_FILE", str(tmp_path / "missing"))
    monkeypatch.setattr(host.subprocess, "check_output", lambda *a, **k: b"")

    def call(args, **opts):
        log.append(args)
        return Mock(stdout="bot\nwiki\norchestrator\n")

    monkeypatch.setattr(host.subprocess, "run", call)
    host.manage(action)
    assert log[1][-1] == "drain"
    assert any("stop" in args for args in log[2:])
    if action != "stop":
        assert log[-1][-1] == "resume"
        assert any("up" in args and "bot" not in args for args in log)
    if action == "update":
        assert log[2] == ["git", "pull", "--ff-only"]


@pytest.mark.parametrize("tty", [True, False])
def test_ask(monkeypatch, tty):
    monkeypatch.setattr("sys.argv", ["wiki_request.py", "ask"])
    stdin = io.StringIO("question")
    stdin.isatty = lambda: tty
    monkeypatch.setattr("sys.stdin", stdin)
    monkeypatch.setattr("builtins.input", lambda prompt: "question")
    client = Mock()
    monkeypatch.setattr(host, "client", client)
    host.main()
    client.assert_called_once_with("ask", input="question", text=True)

import io
from unittest.mock import Mock

import pytest

from scripts import wiki_request as host


@pytest.mark.parametrize("action", ["stop", "restart", "update", "start"])
def test_management(monkeypatch, tmp_path, action):
    monkeypatch.setattr(host, "HERE", tmp_path)
    (tmp_path / "runtime").mkdir()
    log = []
    monkeypatch.setenv("WIKI_TELEGRAM_FILE", str(tmp_path / "missing"))
    monkeypatch.setattr(host.subprocess, "check_output", lambda args, **k: b"a"*40 if "ls-remote" in args else b"")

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
    monkeypatch.setattr("sys.argv", ["scripts/wiki_request.py", "ask"])
    stdin = io.StringIO("question")
    stdin.isatty = lambda: tty
    monkeypatch.setattr("sys.stdin", stdin)
    monkeypatch.setattr("builtins.input", lambda prompt: "question")
    client = Mock()
    monkeypatch.setattr(host, "client", client)
    host.main()
    client.assert_called_once_with("ask", input="question", text=True)


@pytest.mark.parametrize("failure", ["github", "invalid-skill", None])
def test_refresh(monkeypatch, tmp_path, failure):
    monkeypatch.setattr(host, "HERE", tmp_path)
    monkeypatch.setenv("WIKI_TELEGRAM_FILE", str(tmp_path / "missing"))
    cache = tmp_path / "runtime/skills.rev"
    cache.parent.mkdir()
    cache.write_text("b"*40)
    monkeypatch.setattr(host.subprocess, "check_output",
                        Mock(side_effect=[b"", OSError() if failure == "github" else b"a"*40]))
    monkeypatch.setattr(host.subprocess, "run", Mock())
    calls = []

    def compose(*args, **kwargs):
        calls.append(args)
        if "build" in args and failure == "invalid-skill":
            raise host.subprocess.CalledProcessError(1, args)
        return Mock(stdout="wiki\norchestrator\nbot")

    monkeypatch.setattr(host, "compose", compose)
    if failure:
        with pytest.raises((OSError, host.subprocess.CalledProcessError)):
            host.manage("update")
        assert not any("stop" in a or "up" in a for a in calls)
        assert cache.read_text() == "b"*40
    else:
        host.manage("update")
        assert cache.read_text() == "a"*40
        assert next(i for i,a in enumerate(calls) if "build" in a) < next(i for i,a in enumerate(calls) if "stop" in a)
    assert calls[-1][-1] == "resume"

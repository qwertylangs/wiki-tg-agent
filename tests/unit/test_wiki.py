import os
import subprocess
import time
from unittest.mock import patch

import pytest

from wiki_agent.wiki import server as wiki


def test_login():
    with patch("subprocess.run") as run:
        run.return_value = subprocess.CompletedProcess([], 0, b"", b"Logged in using ChatGPT")
        assert wiki.login({}) == {"ok": True}
        run.return_value = subprocess.CompletedProcess([], 0, b"", b"Logged in with an API key")
        assert wiki.login({}) == {"ok": False}


@pytest.mark.parametrize("channel", ["telegram", "terminal"])
def test_model(monkeypatch, capsys, channel):
    monkeypatch.setenv("WIKI_CODEX_MODEL", "gpt-6-luna")
    with patch("subprocess.Popen") as popen:
        p = popen.return_value.__enter__.return_value
        p.returncode = 0
        p.communicate.return_value = b"done", b"model: actual\nprovider: openai\nuser\nsecret"
        wiki.execute(channel, {"question": "secret"})
        args = popen.call_args.args[0]
        assert args[args.index("--model") + 1] == "gpt-6-luna"
        assert capsys.readouterr().err == f"codex channel={channel} model=actual\n"


def test_channel(monkeypatch):
    monkeypatch.delenv("WIKI_CODEX_MODEL", raising=False)
    with patch("subprocess.Popen") as popen:
        p = popen.return_value.__enter__.return_value
        p.returncode = 0
        p.communicate.return_value = b"done\n", b"secret"
        assert wiki.execute("telegram", {"question": "$(echo hi)", "material": "test"}) == {"answer": "done"}
        args = popen.call_args.args[0]
        assert "--model" not in args
        assert args[:3] == ["codex", "exec", "--ephemeral"] and args[-1] == "-"
        assert "Telegram" in args[-2] and "$(echo hi)" not in str(args)
        assert not popen.call_args.kwargs.get("shell")
        assert p.communicate.call_args.args[0].startswith(b"$wiki-agent\n$(echo hi)\n")
        assert b"test" in p.communicate.call_args.args[0]
        wiki.execute("terminal", {"question": "next"})
        assert "-c" not in popen.call_args.args[0]
        assert p.communicate.call_args.args[0] == b"$wiki-agent\nnext\n"


@pytest.mark.parametrize("reason,category", [(b"usage limit", "limit"), (b"401", "login"),
                                             (b"unknown", "codex")])
def test_failure(reason, category):
    with patch("subprocess.Popen") as popen:
        p = popen.return_value.__enter__.return_value
        p.returncode = 1
        p.communicate.return_value = b"secret", reason + b" secret"
        assert wiki.execute("telegram", {"question": "hello"}) == {"error": category}


def test_limit(monkeypatch):
    monkeypatch.delenv("WIKI_CODEX_TIMEOUT_SECONDS", raising=False)
    assert wiki.timeout_seconds() == 300
    for bad in ["0", "-1", "", "abc", "1.5"]:
        monkeypatch.setenv("WIKI_CODEX_TIMEOUT_SECONDS", bad)
        with pytest.raises(ValueError):
            wiki.timeout_seconds()


def test_timeout(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WIKI_CODEX_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("PATH", str(tmp_path) + ":" + os.environ["PATH"])
    executable = tmp_path / "codex"
    executable.write_text("#!/bin/sh\nsleep 30 &\necho $$ $! > pids\nwait\n")
    executable.chmod(0o700)
    assert wiki.execute("terminal", {"question": "test"}) == {"error": "timeout"}
    for pid in (tmp_path / "pids").read_text().split():
        for _ in range(50):
            try:
                os.kill(int(pid), 0)
            except ProcessLookupError:
                break
            time.sleep(0.02)
        else:
            pytest.fail(f"process {pid} alive")


@pytest.mark.parametrize("command", ["cat ~/.codex/auth.json", "cat /home/node/.codex/auth.json",
    "printenv", "env", "curl http://orchestrator", "cat /run/secrets/b2",
    "cat /proc/self/environ", "cat /wiki/a.md; id", "cat ../secret", "python -c pass"])
def test_guard(command):
    from wiki_agent.wiki.pretool import permitted
    assert not permitted({"tool_name": "Bash", "tool_input": {"command": command}})


def test_allowed():
    from wiki_agent.wiki.pretool import permitted
    assert permitted({"tool_name": "Bash", "tool_input": {"command": "cat 'Моя заметка.md'"}})
    assert permitted({"tool_name": "apply_patch", "tool_input": {"command": "*** Add File: A.md"}})
    assert not permitted({"tool_name": "apply_patch", "tool_input": {"command": "*** Add File: /tmp/A.md"}})


@pytest.mark.parametrize("extra", [{"channel":"terminal"},{"skill":"other"},{"root":"/"},
                                  {"links":[4]}, {"forwarded":True}])
def test_bad_request(extra):
    assert wiki.execute("telegram", {"question":"x", **extra})=={"error":"input"}

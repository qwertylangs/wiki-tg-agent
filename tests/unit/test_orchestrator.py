from concurrent.futures import ThreadPoolExecutor
import io
import threading
from unittest.mock import Mock

import pytest

from wiki_agent.orchestrator import main as mod


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setattr(mod, "sync", Mock())
    monkeypatch.setattr(mod, "post", Mock(side_effect=[{"ok": True}, {"answer": "result"}]))
    for folder in ["notes", "work"]:
        (tmp_path / folder).mkdir()
    return mod.Orchestrator(tmp_path, tmp_path / "notes", tmp_path / "work")


@pytest.mark.parametrize("data", [{}, {"question": " "}, {"question": "x", "channel": "terminal"}])
def test_bad_input(app, data):
    assert app.ask("telegram", data)["code"] == 1
    mod.post.assert_not_called()
    mod.sync.assert_not_called()


@pytest.mark.parametrize("channel", ["telegram", "terminal"])
def test_serial(app, channel):
    started, release = threading.Event(), threading.Event()
    calls = []

    def post(host, route, data):
        calls.append(route)
        if route == "/login":
            return {"ok": True}
        started.set()
        assert release.wait(5)
        return {"answer": "result"}

    mod.post.side_effect = post
    mod.sync.side_effect = lambda: calls.append("sync")
    other = "terminal" if channel == "telegram" else "telegram"
    with ThreadPoolExecutor(2) as threads:
        a = threads.submit(app.ask, channel, {"question": "q"})
        assert started.wait(5)
        b = threads.submit(app.ask, other, {"question": "q"})
        release.set()
        assert a.result() == b.result() == {"code": 0, "text": "result"}
    assert calls == ["/login", "sync", "/" + channel, "sync",
                     "/login", "sync", "/" + other, "sync"]


@pytest.mark.parametrize("login,reply,passes,code,hint", [
    (False, None, [], 1, "вход"),
    (True, None, [OSError()], 1, "обновить"),
    (True, {"error": "codex"}, [None, None], 2, "Codex"),
    (True, {"error": "timeout"}, [None, None], 2, "время"),
    (True, {"error": "limit"}, [None, None], 2, "Лимит"),
    (True, {"answer": "ok"}, [None, OSError()], 3, "B2"),
    (True, {"error": "timeout"}, [None, OSError()], 3, "время"),
])
def test_errors(app, login, reply, passes, code, hint):
    mod.post.side_effect = [{"ok": login}, reply]
    mod.sync.side_effect = passes
    out = app.ask("terminal", {"question": "x"})
    assert out["code"] == code and hint in out["text"]
    assert mod.sync.call_count == len(passes)
    assert mod.post.call_count == (2 if len(passes) == 2 else 1)
    if code == 3:
        assert "B2" in out["text"]


def test_disconnected(app, tmp_path):
    mod.post.side_effect = [{"ok": True}, ConnectionError()]
    assert app.ask("terminal", {"question": "x"})["code"] == 2
    assert mod.Orchestrator(tmp_path).ask("telegram", {"question": "q"})["code"] == 1
    assert mod.post.call_count == 2 and mod.sync.call_count == 1


@pytest.mark.parametrize("code", range(4))
def test_client(app, monkeypatch, capsys, code):
    monkeypatch.setattr("sys.stdin", io.StringIO("input"))
    mod.post.side_effect = [{"code": code, "text": "output"}]
    assert mod.client("ask") == code
    streams = capsys.readouterr()
    assert (streams.err if code else streams.out) == "output\n"


def test_drain(app):
    started, release = threading.Event(), threading.Event()

    def sync():
        if mod.sync.call_count == 2:
            started.set()
            assert release.wait(5)

    mod.sync.side_effect = sync
    with ThreadPoolExecutor(2) as threads:
        active = threads.submit(app.ask, "telegram", {"question": "q"})
        assert started.wait(5)
        drain = threads.submit(app.drain, {})
        assert app.stopping.wait(5)
        assert not drain.done()
        release.set()
        assert active.result()["code"] == 0
        assert drain.result()["ok"]
    assert app.ask("terminal", {"question": "x"})["code"] == 1
    assert mod.sync.call_count == 2


@pytest.mark.parametrize("failure", ["timeout","codex","invalid","conflict","final","verify","ok"])
def test_accept(app, failure):
    ws = app.workspace
    (ws.notes/"note.md").write_text("before")

    def reply(host, route, data):
        if route == "/login":
            return {"ok": True}
        (ws.work/"note.md").write_text("after")
        if failure == "invalid":
            (ws.work/"bad.txt").touch()
        return {"error":failure} if failure in ("timeout","codex") else {"answer":"ok"}

    mod.post.side_effect = reply
    remote = {"note.md": b"before"}
    def worker(*args):
        if args:
            import json, hashlib
            if failure == "conflict":
                remote["note.md"] = b"device"
            if json.loads(args[1]) != {p:hashlib.sha256(v).hexdigest() for p,v in remote.items()}:
                raise ValueError("Конфликт")
        elif mod.sync.call_count > 1:
            if failure == "final":
                raise OSError()
            if failure not in ("verify","conflict"):
                remote["note.md"] = (ws.notes/"note.md").read_bytes()
    mod.sync.side_effect = worker
    out = app.ask("telegram", {"question":"Исправь note"})
    assert mod.post.call_count==2
    assert sum(not call.args for call in mod.sync.call_args_list)==2
    assert app.pending.exists() == (failure in ("final","verify"))
    assert (out["code"]==0)==(failure=="ok")
    if failure=="conflict":
        assert remote["note.md"]==b"device"
    if failure in ("final","verify"):
        assert "note.md" in out["text"] and "не подтверждена" in out["text"]
    if failure=="ok":
        assert "B2 подтверждена" in out["text"]
    assert (ws.notes/"note.md").read_text()==("after" if failure in ("final","verify","ok") else "before")


def test_verify_move(monkeypatch, app):
    import json
    from pathlib import Path
    from hashlib import sha256
    paths = {Path("AI/новый.md"):b"one", Path("старый.md"):None}
    mod.check_remote(paths)
    command, manifest = mod.sync.call_args.args
    assert command=="verify"
    assert json.loads(manifest)=={"AI/новый.md":sha256(b"one").hexdigest(), "старый.md":None}
    from wiki_agent.orchestrator import sync_worker
    monkeypatch.setattr(sys := sync_worker.sys, "argv", ["worker",command,manifest])
    for files, ok in [([],False), (list(paths),False), ([next(iter(paths))],True)]:
        monkeypatch.setattr(sys, "stdin", io.StringIO(
            "B2_KEY_ID=k\nB2_APPLICATION_KEY=x\nB2_BUCKET=testkb\nB2_ENDPOINT=s3.us-west-004.backblazeb2.com\n"))
        monkeypatch.setattr(sync_worker.subprocess,"check_output",Mock(side_effect=[
            json.dumps([{"Path":str(p)} for p in files]).encode(),b"one"]))
        if ok:
            sync_worker.main()
        else:
            with pytest.raises(SystemExit):
                sync_worker.main()


@pytest.mark.parametrize("extra", [{"root":"/"}, {"skill":"test"}, {"links": "invalid"}])
def test_bad_attachment(app,extra):
    assert app.ask("telegram", {"question": "test", **extra})["code"]==1
    mod.post.assert_not_called()

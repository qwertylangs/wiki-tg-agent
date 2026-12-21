from concurrent.futures import ThreadPoolExecutor
from threading import Event
import pytest
import wiki_request as app


def test_order(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "HERE", tmp_path)
    events = []
    started, release = Event(), Event()

    def ask(scope, prompt):
        events.append(prompt)
        if prompt == "one":
            started.set()
            assert release.wait(5)
        return prompt

    monkeypatch.setattr(app, "exchange", lambda scope: events.append("sync"))
    monkeypatch.setattr(app, "ask", ask)
    assert not events
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(app.handle, "Knowledge", "one")
        assert started.wait(5)
        second = pool.submit(app.handle, "Knowledge", "two")
        (tmp_path / "note").write_text("draft")
        assert events == ["sync", "one"]
        release.set()
        assert first.result()[0] == second.result()[0] == 0
    assert events == ["sync", "one", "sync", "sync", "two", "sync"]


@pytest.mark.parametrize("fail,expected", [
    (1, "не запускался"), (2, "Ошибка Codex"), (3, "остались локально")
])
def test_failure(monkeypatch, tmp_path, fail, expected):
    events = []
    monkeypatch.setattr(app, "HERE", tmp_path)

    def call(*args):
        events.append(len(args))
        if len(args) == 2:
            (tmp_path / "note").write_text("draft")
        if len(events) == fail:
            raise OSError
        return "ok"

    monkeypatch.setattr(app, "exchange", call)
    monkeypatch.setattr(app, "ask", call)
    code, message = app.handle("Knowledge", "prompt")
    assert code == fail and expected in message
    assert events == ([1] if fail == 1 else [1, 2, 1])
    if fail > 1:
        assert (tmp_path / "note").read_text() == "draft"


@pytest.mark.parametrize("scope", ["", "/", "../Knowledge", "Sync-test-", "Sync-test-../", "Knowledge/.."])
def test_invalid_scope(scope, monkeypatch):
    monkeypatch.setattr(app, "compose", lambda *args: pytest.fail("Запуск Docker"))
    with pytest.raises(ValueError):
        app.exchange(scope)


def test_exec_only(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "HERE", tmp_path)
    monkeypatch.setenv("WIKI_B2_FILE", str(tmp_path / "config"))
    (tmp_path / "config").write_text("B2_APPLICATION_KEY=secret")
    calls = []

    def record(scope, *args, data):
        calls.append((args, data))
        return b"ok"

    monkeypatch.setattr(app, "docker", record)
    assert app.handle("Knowledge", "question")[0] == 0
    assert [args[:3] for args, _ in calls] == [
        ("exec", "-T", name) for name in ("sync", "wiki", "sync")
    ]
    assert b"secret" not in calls[1][1]
    assert b"question" in calls[1][1]

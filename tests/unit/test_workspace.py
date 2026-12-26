from pathlib import Path
import pytest
from wiki_agent.orchestrator.workspace import Workspace


@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path / "notes", tmp_path / "work")
    w.notes.mkdir()
    w.work.mkdir()
    (w.notes/"Маяк.md").write_text("old")
    (w.notes/"B.md").write_text("B")
    w.prepare()
    return w


@pytest.mark.parametrize("target", ["Новый.md", "AI/Маяк.md"])
def test_move(ws, target):
    dest = ws.work/target
    dest.parent.mkdir(exist_ok=True)
    (ws.work/"Маяк.md").rename(dest)
    q = {"question": "Перемести Маяк в "+target}
    with pytest.raises(ValueError):
        ws.changes(dict(q, forwarded=True))
    with pytest.raises(ValueError):
        ws.changes({"question":"Сравни","material":q["question"]})
    ws.apply(ws.changes(q))
    assert (ws.notes/target).read_text()=="old" and not (ws.notes/"Маяк.md").exists()


@pytest.mark.parametrize("bad", ["delete", "symlink", "link", "English/x.md", "profile.md",
                                  ".codex/hooks.md", "b.md", "x.txt", "empty", "collision"])
def test_reject(ws, bad):
    (ws.work/"ok.md").write_text("good")
    src = ws.work/"Маяк.md"
    if bad == "b.md":
        (ws.work/"B.md").rename(ws.work/bad)
    elif bad == "delete":
        src.unlink()
    elif bad == "symlink":
        (ws.work/"bad.md").symlink_to(ws.notes/"B.md")
    elif bad == "link":
        (ws.work/"bad.md").hardlink_to(src)
    elif bad == "empty":
        src.write_text(" ")
    elif bad == "collision":
        src.replace(ws.work/"B.md")
    else:
        (ws.work/bad).parent.mkdir(exist_ok=True)
        (ws.work/bad).write_text("x")
    with pytest.raises(ValueError):
        ws.changes({"question":"Переименуй Маяк в B"})
    assert not (ws.notes/"ok.md").exists()


def test_rollback(ws, monkeypatch):
    from wiki_agent.orchestrator import workspace
    original = workspace.write
    def fail(target, data):
        if target.name == "Z.md":
            raise OSError()
        original(target, data)
    monkeypatch.setattr(workspace, "write", fail)
    with pytest.raises(OSError):
        ws.apply({Path("B.md"): b"changed", Path("Z.md"): b"x"})
    assert (ws.notes/"B.md").read_text()=="B"


def test_move_requires_exact_direction(ws):
    (ws.work / "Маяк.md").rename(ws.work / "Новый.md")
    for q in ("Перемести Новый в Маяк", "Перенеси Маяк в Архив, а не в Новый"):
        with pytest.raises(ValueError):
            ws.changes({"question": q})
    (ws.work / "B.md").write_text("unrelated")
    with pytest.raises(ValueError):
        ws.changes({"question": "Переименуй Маяк в Новый"})

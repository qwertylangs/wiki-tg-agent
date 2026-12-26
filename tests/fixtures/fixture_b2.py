"""Сверка с отдельным префиксом B2 внутри одноразового сервиса."""
from pathlib import Path
import subprocess
from wiki_agent.orchestrator import main as app
from wiki_agent.orchestrator.sync_worker import remote

with open("/run/secrets/b2","r") as f:
    root, env = remote(f)
assert "/integration-" in root
service = app.Orchestrator()
work = Path("/work")
real_sync = app.sync


def storage(action, name, data=None):
    return subprocess.check_output(["rclone","--config","/dev/null",action,root+"/"+name],
                                   input=data,env=env,stderr=subprocess.DEVNULL)


def run(case, text="Проверь"):
    def request(host, route, payload):
        if route == "/login":
            return {"ok":True}
        note = work/"Note.md"
        if case == "repeat":
            assert note.read_bytes() == b"import"
        elif case == "move":
            note.rename(work/"New.md")
        elif case == "conflict":
            storage("rcat","Note.md",b"concurrent-device-version")
            note.write_text("stale")
        elif case == "invalid":
            note.unlink()
        else:
            note.write_text(case)
        return {"error":"timeout"} if case == "timeout" else {"answer":"ok"}
    app.post = request
    return service.ask("telegram", {"question":text})["code"]


try:
    storage("rcat","Index.md",b"index")
    assert run("import", "Создай Note.md")==0
    assert run("repeat")==0
    assert storage("cat","Note.md")==b"import"
    assert run("timeout")==2 and run("invalid")==2
    assert storage("cat","Note.md")==b"import"
    assert run("conflict")==2
    assert storage("cat","Note.md")==b"concurrent-device-version"
    assert run("move","Перемести Note в New")==0
    assert storage("cat","New.md")==b"concurrent-device-version"
    assert b"Note.md" not in storage("lsf","")
    def fail_verification(*args):
        real_sync(*args)
        if args and Path("/wiki/Note.md").exists():
            raise OSError()
    app.sync = fail_verification
    assert run("unconfirmed")==3
    assert service.pending.exists() and (work/"Note.md").read_text()=="unconfirmed"
finally:
    storage("purge","")

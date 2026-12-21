from wiki_request import docker

import pytest

from sync_worker import bisync
from wiki_request import compose


@pytest.mark.compose
def test_volumes(scope):
    def worker(code):
        compose(scope, "sync", "python", "-c",
                "from pathlib import Path; " + code)

    worker("Path('/state/control').touch(); Path('/wiki/note').write_text('v1')")
    compose(scope, "wiki", "python", "-c", """
from pathlib import Path
import os
assert Path('/wiki/note').read_text() == 'v1'
Path('/wiki/note').write_text('v2')
assert not Path('/state').exists()
assert not Path('/var/run/docker.sock').exists()
assert not any(k.startswith(('B2_', 'RCLONE_', 'TELEGRAM_')) for k in os.environ)
try:
    Path('/app/control').read_text()
except PermissionError:
    pass
else:
    raise AssertionError
""")
    docker(scope, "up", "-d", "--force-recreate", "--wait")
    worker("assert Path('/state/control').exists(); assert Path('/wiki/note').read_text() == 'v2'")


def test_state(tmp_path):
    wiki, state = tmp_path / "wiki", tmp_path / "state"
    wiki.mkdir()
    state.mkdir()
    calls = []

    def run(*args):
        calls.append(args)
        for side in ("a", "b"):
            (state / f"{side}.lst").touch()

    bisync("b:bucket/Knowledge", wiki, state, run)
    bisync("b:bucket/Knowledge", wiki, state, run)
    assert "--resync" in calls[0] and "--resync" not in calls[1]
    assert calls[0][1] == "b:bucket/Knowledge"
    assert calls[1][-2:] == ("--conflict-resolve", "newer")
    (state / "a.lst").unlink()
    with pytest.raises(RuntimeError):
        bisync("b:bucket/Knowledge", wiki, state, run)
    assert len(calls) == 2


@pytest.mark.compose
def test_newer(scope):
    compose(scope, "sync", "python", "-c", """
from pathlib import Path
import os, subprocess, sys
sys.path.insert(0, '/app')
from sync_worker import bisync
remote = Path('/tmp/remote')
remote.mkdir()
(remote / "Index.md").write_text("Index")
wiki = Path('/wiki')
def sync():
    bisync(str(remote), wiki, Path('/state'), lambda *args: subprocess.run(
        ['rclone', '--config', '/dev/null', *args], check=True))
sync()
(wiki / 'note').write_text('first')
sync()
assert (remote / 'note').read_text() == 'first'
for root, value, delta in [(remote, 'old', 10), (wiki, 'newest', 20)]:
    path = root / 'note'
    stamp = path.stat().st_mtime + delta
    path.write_text(value)
    os.utime(path, (stamp, stamp))
sync()
assert (remote / 'note').read_text() == 'newest'
""")

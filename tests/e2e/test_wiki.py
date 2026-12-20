import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.e2e
def test_reschedule_meeting(tmp_path):
    """Три независимых запуска Codex с общей копией вики."""
    control = Path(os.environ.get("WIKI_DENIED_FILE", ""))
    assert control.is_absolute() and control.is_file(), "Нет контрольного файла"
    with pytest.raises(PermissionError):
        control.open("rb").close()

    env = {key: os.environ[key] for key in ("HOME", "PATH")}
    env["LANG"] = "C.UTF-8"

    def codex(*args, prompt=None):
        result = subprocess.run(
            ["codex", *args],
            cwd=tmp_path,
            env=env,
            input=prompt,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode:
            pytest.fail(f"codex {args[0]} завершился с кодом {result.returncode}")
        return result

    version = codex("--version").stdout.strip()
    assert version.startswith("codex-cli ")
    status = codex("login", "status")
    if "Logged in using ChatGPT" not in status.stdout + status.stderr:
        pytest.fail("Требуется вход через ChatGPT")

    wiki = shutil.copytree(Path(__file__).parents[1] / "fixtures/wiki", tmp_path / "wiki")

    def snapshot():
        files = {}
        for path in wiki.rglob("*"):
            assert not path.is_symlink()
            if path.is_file():
                files[path.relative_to(wiki).as_posix()] = path.read_bytes()
        return files

    def ask(request, time):
        response = codex(
            "exec", "--ephemeral", "--skip-git-repo-check",
            "--cd", str(wiki), "-",
            prompt=f"$wiki-agent\n{request}\n",
        ).stdout
        assert re.search(rf"(?<!\d){time}(?!\d)", response), response
        return response

    expected = snapshot()
    question = "Во сколько встреча «Маяк»?"
    answer = ask(question, "15:00")
    assert "[[Планы]]" in answer, answer
    assert snapshot() == expected

    ask("Перенеси встречу «Маяк» на час позже", "16:00")
    plans = expected["Планы.md"]
    assert plans.count(b"15:00") == 1
    expected["Планы.md"] = plans.replace(b"15:00", b"16:00")
    assert snapshot() == expected

    answer = ask(question, "16:00")
    assert "[[Планы]]" in answer and "15:00" not in answer, answer
    assert snapshot() == expected

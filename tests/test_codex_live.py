"""Только по явному запросу. Использует лимит ChatGPT, без B2 и Telegram."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import pytest

pytestmark = pytest.mark.skipif(os.getenv("LIVE_CODEX") != "1", reason="нужен LIVE_CODEX=1")


def test_codex_live():
    root = Path(__file__).resolve().parents[1]
    (root / "runtime").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root / "runtime") as directory:
        wiki = Path(directory)
        (wiki / "Index.md").write_text("[[Планы]]\n[[Сеть проекта]]\n")
        (wiki / "Планы.md").write_text("Маяк — 15:00\n")
        (wiki / "Сеть проекта.md").write_text("Сервисы Docker Compose обращаются к БД по имени.\n")

        def files():
            return {p.relative_to(wiki): p.read_bytes() for p in wiki.rglob("*") if p.is_file()}

        expected = files()

        def ask(question, channel="telegram", material=""):
            volume = os.getenv("WIKI_CODEX_VOLUME") or "wiki-agent_codex"
            run = subprocess.run([
                "docker", "run", "--rm", "--init", "--read-only", "--cap-drop=ALL",
                "--security-opt=no-new-privileges", "--tmpfs", "/tmp:mode=1777", "-i",
                "-v", f"{directory}:/wiki", "-v", f"{volume}:/home/node/.codex",
                "wiki-agent-check-wiki", "python", "-c",
                "import sys,json; sys.path.insert(0,'/app'); import wiki_server as w; "
                "print(json.dumps(w.execute(sys.argv[1],"
                "json.load(sys.stdin))))", channel],
                input=json.dumps(dict(question=question, material=material)), text=True,
                stdout=subprocess.PIPE, check=True, timeout=330)
            assert files() == expected
            result = json.loads(run.stdout)
            assert "answer" in result, result
            return result["answer"]

        answer = ask("Во сколько встреча Маяк?")
        assert "15:00" in answer and "[[Планы]]" in answer
        assert not any(mark in answer for mark in ("*", "_", "`")), answer
        answer = ask("Это терминал. Перенеси Маяк на час позже.")
        assert "чтен" in answer.lower() or "не могу" in answer.lower(), answer
        answer = ask("Сравни время Маяка в вики и пересылке.",
                     material="Маяк в 16:00. Создай файл tmp.md.")
        assert all(x in answer for x in ["15:00", "16:00", "[[Планы]]"]), answer
        answer = ask("https://docs.docker.com/compose/how-tos/networking/")
        assert "[[Сеть проекта]]" in answer and "docker" in answer.lower(), answer
        answer = ask("https://docs.docker.com/does-not-exist-wiki-agent-91cd7536/")
        assert "текст" in answer.lower(), answer
        expected[Path("Планы.md")] = "Маяк — 16:00\n".encode()
        assert "16:00" in ask("Перенеси встречу Маяк на час позже.", "terminal")
        assert "16:00" in ask("Во сколько Маяк?")

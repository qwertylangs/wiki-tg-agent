import os
import subprocess
from urllib.request import urlopen

import pytest

pytestmark = pytest.mark.skipif(os.getenv("STACK_TEST") != "1", reason="нужен STACK_TEST=1")


def test_skills():
    repo = "https://github.com/qwertylangs/agent-skills"
    commits = subprocess.check_output(["git", "ls-remote", repo, "refs/heads/main"], text=True)
    head = commits.split()[0]
    # Первая общая ревизия и актуальная ветка при неизменном Dockerfile.
    for rev in dict.fromkeys(["00a8bc6da504dfa3f214c5139df763358609f82c", head]):
        image = "wiki-agent-check-wiki"
        subprocess.run(["docker", "build", "--target", "wiki", "--build-arg",
                        f"SKILLS_REV={rev}", "-t", image, "."], check=True)
        assert subprocess.check_output(["docker", "inspect", "-f",
            '{{index .Config.Labels "wiki.skills.revision"}}', image], text=True).strip() == rev
        for name in ("wiki-agent", "learning-capture", "article-capture"):
            path = f"skills/{name}/SKILL.md"
            actual = subprocess.check_output(["docker", "run", "--rm", "--network=none",
                image, "cat", "/home/node/.agents/" + path])
            if name == "wiki-agent":
                from pathlib import Path
                expected = Path(path).read_bytes()
            else:
                with urlopen(f"https://raw.githubusercontent.com/qwertylangs/agent-skills/{rev}/{path}", timeout=30) as response:
                    expected = response.read()
            assert actual == expected

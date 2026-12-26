"""Загрузка двух доверенных скиллов при сборке Docker."""
import os, re, urllib.request
from pathlib import Path
rev = os.environ["SKILLS_REV"]
if not re.fullmatch("[0-9a-f]{40}", rev):
    raise ValueError("Invalid SKILLS_REV")
for name in ("article-capture", "learning-capture"):
    path = Path(name, "SKILL.md")
    url = f"https://raw.githubusercontent.com/qwertylangs/agent-skills/{rev}/skills/{path}"
    with urllib.request.urlopen(url, timeout=30) as response:
        content = response.read().decode()
    header, sep, body = content.partition("\n---\n")
    if not header.startswith("---\n") or f"name: {name}" not in header.splitlines() or not body.strip():
        raise ValueError(f"Invalid skill {name}")
    path.parent.mkdir()
    path.write_text(content)

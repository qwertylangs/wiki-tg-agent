"""Фильтр команд Codex. Не подменяет ограничения Docker."""
import json
from pathlib import Path
import re
import shlex
import sys

ROOT = Path("/wiki")
SKILLS = Path("/home/node/.agents/skills")


def inside(value, *, write=False):
    path = (ROOT / value).resolve()
    if not write and path.is_relative_to(SKILLS):
        return True
    return path.is_relative_to(ROOT) and not any(
        p.startswith(".") for p in path.relative_to(ROOT).parts)


def permitted(event):
    tool = event["tool_name"]
    data = event["tool_input"]
    cmd = data.get("command") or data.get("cmd") or data.get("input")
    if not isinstance(cmd, str) or not cmd.strip():
        return False
    if not inside(data.get("workdir") or event.get("cwd") or "/wiki", write=True):
        return False
    heredoc = re.fullmatch(r"apply_patch +<< *'([A-Z_]+)'\n(.+)\n\1\n?", cmd, re.S)
    if heredoc and heredoc[1] not in heredoc[2].splitlines():
        cmd = heredoc[2]
        tool = "apply_patch"
    if tool in ("apply_patch", "Edit", "Write"):
        paths = re.findall(r"^\s*\*\*\* (?:Add File|Update File|Move to): (.+)$", cmd, re.M)
        return bool(paths) and "*** Delete File:" not in cmd and all(
            path.endswith(".md") and inside(path.strip(), write=True) for path in paths)
    if tool not in ("Bash", "shell", "exec_command", "shell_command"):
        return False
    if re.search(r'[;&|<>$`\\\n\r~{}!]|\.\.|\.codex|auth\.json|/proc|/run/secrets|://', cmd, re.I):
        return False
    args = shlex.split(cmd)
    if not args or args[0] not in {"ls", "cat", "pwd", "head", "tail", "wc", "grep", "rg", "date", "mkdir"}:
        return False
    # Не разрешаем опции с исполняемыми командами или путями в значениях.
    for arg in args[1:]:
        if arg.startswith("-"):
            if arg not in ("--files", "--hidden", "--") and not re.fullmatch(r"-[alhRirnsEpF]+", arg):
                return False
        elif not inside(arg, write=args[0] == "mkdir"):
            return False
    return True


if __name__ == "__main__":
    try:
        ok = permitted(json.load(sys.stdin))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, AttributeError):
        ok = False
    if not ok:
        print("WIKI_GUARD_DENIED: use simple reads in /wiki or apply_patch for Markdown.", file=sys.stderr)
        sys.exit(2)
    print("{}")

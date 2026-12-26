"""Одноразовое дерево Markdown. Постоянный том доступен только оркестратору."""
from pathlib import Path
import re
import shutil
import stat
import unicodedata


def allowed(path):
    return not any(part.startswith(".") or part.casefold() in
                   {"english", "personalpreferences", "profile.md"} for part in path.parts)


def snapshot(root, *, strict=False):
    result = {}
    for entry in root.iterdir():
        mode = entry.lstat()
        if not allowed(Path(entry.name)):
            if strict:
                raise ValueError("Закрытый путь")
        elif stat.S_ISDIR(mode.st_mode):
            for name, body in snapshot(entry, strict=strict).items():
                result[Path(entry.name) / name] = body
        elif stat.S_ISREG(mode.st_mode) and mode.st_nlink == 1 and entry.suffix == ".md":
            result[Path(entry.name)] = entry.read_bytes()
        elif strict:
            raise ValueError("Недопустимый файл")
    return result


class Workspace:
    def __init__(self, notes, work):
        self.notes = notes
        self.work = work

    def prepare(self):
        for entry in self.work.iterdir():
            if entry.is_symlink() or not entry.is_dir():
                entry.unlink()
            else:
                shutil.rmtree(entry)
        self.before = snapshot(self.notes)
        for name, body in self.before.items():
            dest = self.work / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(body)

    def changes(self, request):
        after = snapshot(self.work, strict=True)
        changed = {p: after.get(p) for p in self.before.keys() | after.keys()
                   if self.before.get(p) != after.get(p)}
        if not changed:
            return {}
        if snapshot(self.notes) != self.before:
            raise ValueError("Исходные заметки изменились")
        occupied = {key(p.relative_to(self.notes)) for p in self.notes.rglob("*")}
        for name, body in changed.items():
            dest = self.notes / name
            if body is not None and (not body.strip() or b"\0" in body):
                raise ValueError("Пустая или двоичная заметка")
            if body is not None:
                body.decode("utf-8")
            if any(p.is_symlink() for p in (dest, *dest.parents)):
                raise ValueError("Недопустимый путь")
            if name not in self.before:
                if key(name) in occupied or any(c in str(name) for c in "\n\r\\"):
                    raise ValueError("Конфликт имён")
                occupied.add(key(name))
        removed = self.before.keys() - after.keys()
        if removed:
            created = after.keys() - self.before.keys()
            if len(removed) != 1 or request.get("forwarded"):
                raise ValueError("Удаление запрещено")
            old = next(iter(removed))
            new = [p for p in created if after[p] == self.before[old]]
            if len(new) != 1 or not requested_move(request["question"], old, new[0]):
                raise ValueError("Уточните исходный и новый путь для переноса")
            for path in changed.keys() - {old, new[0]}:
                if path.name != "Index.md" and (
                    path not in self.before or b"[[" not in self.before[path]
                    or old.stem.encode() not in self.before[path]
                ):
                    raise ValueError("Перенос затрагивает посторонние заметки")
        return changed

    def apply(self, changed):
        applied = []
        try:
            for path, data in sorted(changed.items(), key=lambda item: item[1] is None):
                write(self.notes / path, data)
                applied.append(path)
        except OSError:
            try:
                for path in reversed(applied):
                    write(self.notes / path, self.before.get(path))
            except OSError as exc:
                raise RollbackFailed from exc
            raise


class RollbackFailed(Exception):
    pass


def key(path):
    return unicodedata.normalize("NFC", str(path)).casefold()


def requested_move(question, old, new):
    q = key(question).strip()
    match = re.fullmatch(
        r"(?:пожалуйста,? +)?(?:переименуй|перенеси|перемести|move|rename) "
        r"(?:(?:заметку|файл|note|file) )?(.+?) (?:в|на|to) (.+?)\s*[.!]?", q)
    if not match:
        return False
    source, target = (part.strip(' «»"\'`[]').removesuffix(".md") for part in match.groups())
    if source != key(old.with_suffix("")):
        return False
    if target == key(new.with_suffix("")):
        return True
    if old.parent == new.parent:
        return target == key(new.stem)
    return old.name == new.name and target.rstrip("/") == key(new.parent)


def write(target, data):
    from tempfile import NamedTemporaryFile
    if data is None:
        target.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.close()
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)

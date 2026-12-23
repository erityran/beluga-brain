"""Record file batches, inspect them, and reverse them in last-in-first-out order."""

import argparse
import codecs
import io
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from brainery import inside, root, state
from brainery.privacy import mask, sensitive


def native(path):
    # Deeply nested notes exceeded the traditional Windows path limit.
    name = str(path)
    if os.name != "nt" or name.startswith("\\\\?\\"):
        return path
    if name.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + name[2:])
    return Path("\\\\?\\" + name)


def relative(path):
    p = inside(path)
    rel = p.relative_to(root())
    if "private" in (part.lower() for part in rel.parts):
        raise ValueError("Private files must never be copied")
    if not rel.parts or rel.parts[0].lower() == ".brainery":
        raise ValueError("Expected a vault item outside the ledger")
    if any(part.endswith((" ", ".")) or ":" in part for part in rel.parts) and os.name == "nt":
        raise ValueError("Ambiguous Windows path")
    base = root()
    for parent in [p, *p.parents]:
        if parent == base:
            break
        if native(parent).is_symlink():
            raise ValueError("Linked paths are unsupported")
    return rel.as_posix()


SETUP_RECORDS = {".brainery/manifest.json", ".brainery/check.json", ".brainery/retention.json"}


def item(name):
    return native(root() / relative(name))


def storage(batch):
    if not re.fullmatch(r"[\w-]+", batch):
        raise ValueError("Invalid batch identifier")
    return native(inside(state() / "undo" / batch))


@contextmanager
def locked():
    # Two batches running together used to cut each other's JSON lines.
    # All processes lock the same byte, including on an empty ledger.
    state().mkdir(parents=True, exist_ok=True)
    with inside(state() / "ledger.lock").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            deadline = time.monotonic() + 30
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield  # Closing the descriptor releases the lock on either platform.


@contextmanager
def writer():
    with locked(), inside(".brainery/ledger.jsonl").open("a+b") as log:
        log.seek(0, os.SEEK_END)
        if log.tell():
            log.seek(-1, os.SEEK_END)
            if log.read(1) != b"\n":
                log.write(b"\n")
        yield log


def _append(record, log):
    log.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
    log.flush()


def _read():
    path = inside(state() / "ledger.jsonl")
    if not path.exists():
        return []
    result = []
    with path.open("rb") as log:
        for number, line in enumerate(log, 1):
            try:
                row = json.loads(line)
                if not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in ("batch", "op")):
                    raise ValueError
                op = row["op"]
                if op not in {"start", "edit", "move", "new", "prepend", "reversed"}:
                    raise ValueError
                if op != "start" and not isinstance(row.get("step"), str):
                    raise ValueError
                if op not in ("start", "reversed") and not isinstance(row.get("path"), str):
                    raise ValueError
                if op == "move" and not isinstance(row.get("target"), str):
                    raise ValueError
                if any(not isinstance(row[key], str) for key in ("path", "target", "step") if key in row):
                    raise ValueError
                if op == "prepend" and not isinstance(row.get("line"), str):
                    raise ValueError
                result.append(row)
            except (ValueError, RecursionError):
                print(f"Skipping invalid ledger line {number}", file=sys.stderr)
    return result


def records():
    with locked():
        return _read()


def snapshot(batch, path, prefix="original"):
    # Each edit needs its own copy. Reusing a name lost the earliest version.
    # A non-Markdown suffix keeps backup copies out of other note scanners.
    name = f"{prefix}-{uuid4().hex}.bak"
    shutil.copy2(path, storage(batch) / name)
    return name


class Batch:
    def __init__(self, name, description=""):
        label = re.sub(r"[^\w-]+", "-", name)[:40] or "batch"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        # Same name and timestamp used to merge two independent undo histories.
        self.id = f"{stamp}-{label}-{uuid4().hex}"
        self.log = None
        with writer() as log:
            storage(self.id).mkdir(parents=True)
            _append(dict(batch=self.id, op="start", description=description), log)

    @classmethod
    def resume(cls, batch):
        if not storage(batch).is_dir() or not any(
                row["batch"] == batch and row["op"] == "start" for row in records()):
            raise ValueError("Unknown or expired batch")
        obj = cls.__new__(cls)
        obj.id = batch
        obj.log = None
        return obj

    def _step(self, op, **fields):
        row = dict(batch=self.id, op=op, step=uuid4().hex, **fields)
        if self.log:
            _append(row, self.log)
        else:
            with writer() as log:
                _append(row, log)

    @contextmanager
    def edit(self, path):
        """Wrap a manual edit so its result can be checked at undo time."""
        name = relative(path)
        target = item(name)
        backup = snapshot(self.id, target)
        yield
        self._step("edit", path=name, backup=backup, result=fingerprint(target))

    def new(self, path):
        if not item(path).is_file():
            raise ValueError("Expected a new regular file")
        self._step("new", path=relative(path), result=fingerprint(item(path)))

    def prepend(self, path, line):
        if "\n" in line or "\r" in line:
            raise ValueError("Expected one line")
        target = item(path)
        data = target.read_bytes()
        # Text-mode rewriting changed line endings. Keep the BOM at byte zero.
        bom = codecs.BOM_UTF8 if data.startswith(codecs.BOM_UTF8) else b""
        end = b"\r\n" if b"\r\n" in data else b"\n"
        target.write_bytes(bom + line.encode("utf-8") + end + data[len(bom):])
        self._step("prepend", path=relative(path), line=line, result=fingerprint(target))

    def record_move(self, source, target):
        """Log an external move to a previously unused exact destination."""
        self._step("move", path=relative(source), target=relative(target), result=fingerprint(item(target)))

    def move(self, source, target):
        # Remember the source spelling before a case-only rename.
        old, new = relative(source), relative(target)
        src, dest = item(old), item(new)
        if not src.is_file():
            raise ValueError("Move individual files only.")
        same = dest.exists() and src.samefile(dest)
        if dest.is_dir() and not same:
            # Logging just the directory once caused undo to move the whole folder.
            new = relative(Path(new) / src.name)
            dest = item(new)
            same = dest.exists() and src.samefile(dest)
        if same and (old == new or old.casefold() != new.casefold()):
            raise ValueError("Source and target refer to the same item")
        backup = None
        if dest.exists() and not same:
            if not src.is_file() or not dest.is_file():
                raise FileExistsError(new)
            backup = snapshot(self.id, dest)
        created = [p.relative_to(native(root())).as_posix() for p in dest.parents
                   if p != native(root()) and native(root()) in p.parents and not p.exists()]
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, dest)
        self._step("move", path=old, target=new, backup=backup, created=created, result=fingerprint(dest))


def fingerprint(path):
    if path.is_dir():
        raise ValueError("Record individual files, not folders.")
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def available(path):
    if os.name == "nt":
        import ctypes
        kernel = ctypes.windll.kernel32
        handle = kernel.CreateFileW
        handle.restype = ctypes.c_void_p
        value = handle(str(path), 0x80000000, 0, None, 3, 0, None)
        if value == ctypes.c_void_p(-1).value:
            raise ValueError("open or inaccessible")
        kernel.CloseHandle(ctypes.c_void_p(value))
    else:
        import fcntl
        with path.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


def reverse(row, preview, force, seen):
    op, batch, name = row["op"], row["batch"], row["path"]
    path = inside(name) if name in SETUP_RECORDS else item(name)
    dest = item(row["target"]) if op == "move" else path
    if path.is_symlink():
        raise ValueError("linked file")
    if not storage(batch).is_dir():
        raise ValueError("backup folder missing")
    backup = row.get("backup")
    if op == "edit" or backup:
        if not backup or not re.fullmatch(r"original-[a-f0-9]{32}\.bak", backup):
            raise ValueError("invalid backup")
        copy = storage(batch) / backup
        if not copy.is_file() or copy.is_symlink():
            raise ValueError("backup missing")
        data = copy.read_bytes()
    if preview and dest in seen:
        return
    actual = fingerprint(dest)
    if "result" not in row:
        raise ValueError("no verified result")
    if actual is None and (row["result"] is not None or op != "edit"):
        raise ValueError("file gone")
    if actual is not None:
        available(dest)
        if not dest.stat().st_mode & stat.S_IWRITE:
            raise ValueError("read-only")
    if force == name and row.get("chat") and actual and sensitive(dest.read_bytes().decode("utf-8-sig", "replace")):
        raise ValueError("possible credentials in the current file")
    if actual != row["result"] and (force != name or op not in ("edit", "new")):
        raise ValueError("changed since this edit")
    if preview:
        seen.update((path, dest))
        return
    if op == "edit":
        path.parent.mkdir(parents=True, exist_ok=True)
        recovery = snapshot(batch, path, "before") if actual is not None else None
        temp = path.with_name("." + uuid4().hex + ".tmp")
        try:
            temp.write_bytes(data)
            shutil.copymode(copy, temp)
            if fingerprint(path) != actual:
                raise ValueError("changed during undo")
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        return recovery
    if op == "new":
        removed = f"removed-{uuid4().hex}.bak"
        path.rename(storage(batch) / removed)
        return removed
    elif op == "prepend":
        data = path.read_bytes()
        bom = codecs.BOM_UTF8 if data.startswith(codecs.BOM_UTF8) else b""
        first, sep, rest = data[len(bom):].partition(b"\n")
        if not sep or first.removesuffix(b"\r") != row["line"].encode("utf-8"):
            raise ValueError("First line changed")
        path.write_bytes(bom + rest)
    elif op == "move":
        dest = item(row["target"])
        if not dest.exists():
            raise FileNotFoundError(row["target"])
        if path.exists() and not (path.samefile(dest) and row["path"].casefold() == row["target"].casefold()):
            raise FileExistsError("Original path occupied")
        path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(dest, path)
        if row.get("backup"):
            try:
                shutil.copy2(copy, dest)
            except (OSError, ValueError):
                os.replace(path, dest)
                raise
        for folder in row.get("created", []):
            try:
                directory = item(folder)
                if directory in dest.parents:
                    directory.rmdir()
            except OSError:
                pass
    else:
        raise ValueError("Unknown operation")


def undo(batch, dry_run=False, force=None):
    """Return 0 on success, 1 for no work, 2 for unresolved conflicts."""
    with (locked() if dry_run else writer()) as stream:
        log = _read()
        done = {r.get("step") for r in log if r["op"] == "reversed"}
        steps = [(i, r) for i, r in enumerate(log) if r["batch"] == batch
                 and r["op"] not in ("start", "reversed") and r.get("step") not in done]
        if not steps:
            print("Unknown, empty or already reversed batch")
            return 1
        print("Batch", batch)
        seen = set()
        # Track the nearest later batch per path in one pass over the log.
        warnings, later = {}, {}
        for index in range(len(log) - 1, -1, -1):
            change = log[index]
            if change["op"] in ("start", "reversed") or change.get("step") in done:
                continue
            for field in ("path", "target"):
                if field not in change:
                    continue
                name = os.path.normcase(change[field])
                if change["batch"] != batch:
                    later[name] = change["batch"]
                elif name in later:
                    warnings[index] = later[name]
        created_dirs = []
        if any(r["path"] == ".brainery/manifest.json" and r["op"] == "new" for _, r in steps):
            try:
                created_dirs = json.loads(inside(".brainery/manifest.json").read_bytes()).get("dirs", [])
            except (OSError, ValueError):
                pass
        blocked = set()
        for index, row in reversed(steps):
            try:
                paths = {row["path"]}
                if "target" in row:
                    paths.add(row["target"])
                if index in warnings and force != row["path"]:
                    raise ValueError("later change in " + warnings[index])
                if any(a == b or a in b.parents or b in a.parents
                       for a in map(Path, paths) for b in blocked):
                    raise ValueError("Depends on a skipped step")
                recovery = reverse(row, dry_run, force, seen)
                print(row["op"], mask(row["path"]), mask(row.get("target", "")))
                if dry_run:
                    continue
            except (OSError, ValueError, KeyError, TypeError) as error:
                reason = "open or inaccessible" if isinstance(error, OSError) else str(error)
                backup = row.get("backup") or row.get("target") or "no older file"
                where = f".brainery/undo/{batch}/{backup}" if row.get("backup") else backup
                print("Skipped", mask(row["path"]), "-", reason, "-", where)
                # Keep going on unrelated files, but never overwrite a conflict.
                blocked.update(Path(row[k]) for k in ("path", "target") if isinstance(row.get(k), str))
                continue
            _append(dict(batch=batch, op="reversed", step=row["step"], recovery=recovery), stream)
        if not dry_run and created_dirs:
            for name in sorted(created_dirs, key=lambda n: n.count("/"), reverse=True):
                if name == "knowledge/private" or any(r["path"].startswith(name + "/") for _, r in steps):
                    try:
                        inside(name).rmdir()
                    except (ValueError, OSError):
                        pass
        return 2 if blocked else 0


def expire():
    """Expire automatic snapshots by batch time, never by the source file's mtime."""
    cutoff = time.time() - 14 * 86400
    folder = inside(".brainery/undo")
    for session_file in inside(".brainery/hooks").glob("answer-*.json"):
        if session_file.stat().st_mtime < time.time() - 86400 and not session_file.is_symlink():
            with locked():
                discard(json.loads(session_file.read_bytes()))
                session_file.unlink(missing_ok=True)
    for path in folder.glob("*-answer-*"):
        if (re.fullmatch(r"\d{8}-\d{6}-answer-[a-f0-9]{32}", path.name)
                and not path.is_symlink() and path.is_dir() and path.stat().st_mtime < cutoff):
            for copy in path.glob("*.bak"):
                copy.unlink()
            try:
                path.rmdir()
            except OSError:
                pass


def last(dry_run=False, chat=None):
    log = records() if inside(".brainery/ledger.jsonl").is_file() else []
    done = {r["step"] for r in log if r["op"] == "reversed"}
    answers = {}
    for row in reversed(log):
        if row.get("chat") and row.get("step") not in done:
            answers.setdefault(row["batch"], (row["chat"], []))[1].append(row["path"])
    if chat:
        for batch, (owner, _) in answers.items():
            if owner == chat:
                return undo(batch, dry_run)
        print("No recorded answer for this chat.")
        return 1
    print("Choose a batch. Nothing changed.")
    for batch, (_, paths) in list(answers.items())[:3]:
        print(datetime.strptime(batch[:15], "%Y%m%d-%H%M%S"), batch, mask(", ".join(dict.fromkeys(paths))))
    return 0


def discard(status):
    for record in status.get("pending", {}).values():
        name = record.get("backup", "")
        if re.fullmatch(r"original-[a-f0-9]{32}\.bak", name):
            (storage(status["id"]) / name).unlink(missing_ok=True)
    if status.get("id") and not status.get("started"):
        try:
            storage(status["id"]).rmdir()
        except OSError:
            pass
    status.clear()


def tool(data, post=False):
    from brainery.hooks import session, tool_file, chat_id
    chat, key = chat_id(data), data.get("tool_use_id")
    if not chat or not isinstance(key, str) or not key or data.get("tool_name") not in ("Write", "Edit"):
        return
    path = tool_file(data)
    if not path or not path.parts or path.parts[0].lower() in (".git", ".brainery", ".brainery-removed"):
        return
    target = item(path)
    with writer() as log, session(data, "answer") as status:
        pending = status.setdefault("pending", {})
        fields = dict(path=relative(path), tool=data["tool_name"])
        if post:
            row = pending.get(key)
            if not row or any(row[k] != v for k, v in fields.items()):
                return
            pending.pop(key)
            result = data.get("tool_response")
            if (data.get("error") or data.get("is_error") or isinstance(result, dict) and
                    (result.get("error") or result.get("is_error") or result.get("success") is False)):
                discard(dict(id=status["id"], started=True, pending={key: row}))
                return
            result = target.read_bytes() if target.is_file() else None
            if result is None or sensitive(result.decode("utf-8-sig", "replace")):
                discard(dict(id=status["id"], started=True, pending={key: row}))
                return "Undo skipped. The result is missing or may contain credentials."
            if not status.get("started"):
                _append(dict(batch=status["id"], op="start"), log)
                status["started"] = True
            _append(dict(batch=status["id"], step=uuid4().hex, result=hashlib.sha256(result).hexdigest(), chat=chat, **row), log)
            return
        if key in pending or not target.is_file() and (target.exists() or data["tool_name"] != "Write"):
            return
        old = target.read_bytes() if target.is_file() else None
        if path.name.lower().startswith(".env") or old is not None and sensitive(old.decode("utf-8-sig", "replace")):
            return "Undo skipped for a possible credential file. Keep it private."
        if "id" not in status:
            status["id"] = datetime.now().strftime("%Y%m%d-%H%M%S-answer-") + uuid4().hex
            storage(status["id"]).mkdir(parents=True)
        if old is not None:
            fields["backup"] = "original-" + uuid4().hex + ".bak"
            (storage(status["id"]) / fields["backup"]).write_bytes(old)
            if os.name != "nt":
                shutil.copymode(target, storage(status["id"]) / fields["backup"])
        pending[key] = dict(op="new" if old is None else "edit", **fields)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("list")
    recent = commands.add_parser("last")
    recent.add_argument("--chat")
    recent.add_argument("--dry-run", action="store_true")
    commands.add_parser("show").add_argument("batch")
    action = commands.add_parser("undo")
    action.add_argument("batch")
    action.add_argument("--force", metavar="FILE")
    action.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.root:
        os.environ["BRAINERY_ROOT"] = args.root
    if args.command == "last":
        return last(args.dry_run, args.chat)
    if args.command == "undo":
        return undo(args.batch, args.dry_run, args.force)
    log = records()
    if args.command == "show":
        for row in log:
            if row["batch"] == args.batch:
                public = {key: mask(value) if key in ("path", "target", "description", "line") and
                          isinstance(value, str) else value for key, value in row.items()}
                print(json.dumps(public, ensure_ascii=False))
    else:
        remaining = {}
        for row in log:
            name = row["batch"]
            remaining.setdefault(name, 0)
            if row["op"] != "start":
                remaining[name] += -1 if row["op"] == "reversed" else 1
        for name, count in remaining.items():
            if "-answer-" in name and not count:
                continue
            print(name, count, "pending")


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.detach(), encoding="utf-8", errors="replace")
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(f"Ledger error: {error}")

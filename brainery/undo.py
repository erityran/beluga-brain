"""Record file batches, inspect them, and reverse them in last-in-first-out order."""

import argparse
import codecs
import io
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
from brainery.privacy import mask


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
    state().mkdir(exist_ok=True)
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


def _append(record):
    with inside(state() / "ledger.jsonl").open("a+b") as log:
        # A torn last record must not swallow the next complete operation.
        log.seek(0, os.SEEK_END)
        if log.tell():
            log.seek(-1, os.SEEK_END)
            if log.read(1) != b"\n":
                log.write(b"\n")
        log.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))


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
        storage(self.id).mkdir(parents=True)
        with locked():
            _append(dict(batch=self.id, op="start", description=description))

    @classmethod
    def resume(cls, batch):
        if not storage(batch).is_dir() or not any(
                row["batch"] == batch and row["op"] == "start" for row in records()):
            raise ValueError("Unknown or expired batch")
        obj = cls.__new__(cls)
        obj.id = batch
        return obj

    def _step(self, op, **fields):
        with locked():
            _append(dict(batch=self.id, op=op, step=uuid4().hex, **fields))

    def edit(self, path):
        """Call before changing or deleting an existing file."""
        self._step("edit", path=relative(path), backup=snapshot(self.id, item(path)))

    def new(self, path):
        """Call immediately after creating a file."""
        if not item(path).is_file():
            raise ValueError("Expected a new regular file")
        self._step("new", path=relative(path))

    def setup_record(self, name):
        """Snapshot only setup metadata, never ledger files or hook state."""
        if name not in SETUP_RECORDS:
            raise ValueError("Unknown setup record")
        path = inside(name)
        if path.is_symlink():
            raise ValueError("Linked record")
        if path.exists():
            self._step("edit", path=name, backup=snapshot(self.id, path))
        else:
            self._step("new", path=name)

    def prepend(self, path, line):
        if "\n" in line or "\r" in line:
            raise ValueError("Expected one line")
        target = item(path)
        data = target.read_bytes()
        # Text-mode rewriting changed line endings. Keep the BOM at byte zero.
        bom = codecs.BOM_UTF8 if data.startswith(codecs.BOM_UTF8) else b""
        end = b"\r\n" if b"\r\n" in data else b"\n"
        target.write_bytes(bom + line.encode("utf-8") + end + data[len(bom):])
        self._step("prepend", path=relative(path), line=line)

    def record_move(self, source, target):
        """Log an external move to a previously unused exact destination."""
        self._step("move", path=relative(source), target=relative(target))

    def move(self, source, target):
        # Remember the source spelling before a case-only rename.
        old, new = relative(source), relative(target)
        src, dest = item(old), item(new)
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
        self._step("move", path=old, target=new, backup=backup, created=created)


def restore(batch, backup, path):
    if not re.fullmatch(r"original-[a-f0-9]{32}\.bak", backup):
        raise ValueError("Invalid backup name")
    copy = storage(batch) / backup
    if not copy.is_file() or copy.is_symlink():
        raise FileNotFoundError(backup)
    # Both the file and its parent can be gone by the time undo runs.
    path.parent.mkdir(parents=True, exist_ok=True)
    recovery = None
    if path.exists():
        if not path.is_file():
            raise IsADirectoryError(path)
        recovery = snapshot(batch, path, "before")
        if not path.stat().st_mode & stat.S_IWRITE:
            path.chmod(path.stat().st_mode | stat.S_IWRITE)
    shutil.copy2(copy, path)
    return recovery


def reverse(row):
    op, batch = row["op"], row["batch"]
    if row["path"] in SETUP_RECORDS and op in ("edit", "new"):
        path = inside(row["path"])
        if path.is_symlink():
            raise ValueError("Linked record")
    else:
        path = item(row["path"])
    if op == "edit":
        return restore(batch, row["backup"], path)
    elif op == "new":
        if path.exists():
            if not path.is_file():
                raise IsADirectoryError(path)
            name = f"removed-{uuid4().hex}.bak"
            path.rename(storage(batch) / name)
            return name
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
                restore(batch, row["backup"], dest)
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


def undo(batch, dry_run=False):
    """Return 0 on success, 1 for no work, 2 for unresolved conflicts."""
    with locked():
        log = _read()
        done = {r.get("step") for r in log if r["op"] == "reversed"}
        steps = [(i, r) for i, r in enumerate(log) if r["batch"] == batch
                 and r["op"] not in ("start", "reversed") and r.get("step") not in done]
        if not steps:
            print("Unknown, empty or already reversed batch")
            return 1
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
                print(row["op"], mask(row["path"]), mask(row.get("target", "")))
                if index in warnings:
                    print("Warning: later changes in", warnings[index])
                if dry_run:
                    continue
                if any(a == b or a in b.parents or b in a.parents
                       for a in map(Path, paths) for b in blocked):
                    raise ValueError("Depends on a skipped step")
                recovery = reverse(row)
            except (OSError, ValueError, KeyError, TypeError) as error:
                print("Skipped:", mask(str(error)))
                # Keep going on unrelated files, but never overwrite a conflict.
                blocked.update(Path(row[k]) for k in ("path", "target") if isinstance(row.get(k), str))
                continue
            _append(dict(batch=batch, op="reversed", step=row["step"], recovery=recovery))
        if not dry_run and created_dirs:
            for name in sorted(created_dirs, key=lambda n: n.count("/"), reverse=True):
                if name == "knowledge/private" or any(r["path"].startswith(name + "/") for _, r in steps):
                    try:
                        inside(name).rmdir()
                    except (ValueError, OSError):
                        pass
        if not dry_run and any(r["path"].startswith("brain/Threads/") for _, r in steps):
            try:
                from brainery.hooks.threads import maintain
                if inside("brain/Threads.md").is_file():
                    maintain(write=True)
            except (ImportError, OSError, ValueError):
                print("NOTE Refresh the topic index when the engine is available.")
        return 2 if blocked else 0


def expire():
    """Expire automatic snapshots by batch time, never by the source file's mtime."""
    cutoff = time.time() - 14 * 86400
    folder = inside(".brainery/undo")
    for path in folder.glob("*-answer-*"):
        if (re.fullmatch(r"\d{8}-\d{6}-answer-[a-f0-9]{32}", path.name)
                and not path.is_symlink() and path.is_dir() and path.stat().st_mtime < cutoff):
            for copy in path.glob("*.bak"):
                copy.unlink()
            try:
                path.rmdir()
            except OSError:
                pass


def last(dry_run=False):
    log = records()
    done = {r["step"] for r in log if r["op"] == "reversed"}
    for row in reversed(log):
        batch = row["batch"]
        if ("-answer-" in batch and row["op"] in ("edit", "new", "move", "prepend")
                and row["step"] not in done and storage(batch).is_dir()):
            return undo(batch, dry_run)
    print("No recent answer to undo.")
    return 1


def before_tool(data):
    from brainery.hooks import session, tool_file
    if data.get("tool_name") not in ("Write", "Edit"):
        return
    path = tool_file(data)
    if not path or not path.parts or path.parts[0].lower() in (".git", ".brainery", ".brainery-removed"):
        return
    target = item(path)
    if not target.is_file() and (target.exists() or data["tool_name"] != "Write"):
        return
    with session(data, "answer") as status:
        batch = None
        if status.get("id"):
            try:
                batch = Batch.resume(status["id"])
            except ValueError:
                pass
        if batch is None:
            batch = Batch("answer")
            status["id"] = batch.id
        if target.is_file():
            batch.edit(path)
        else:
            batch._step("new", path=relative(path))
        return batch.id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("list")
    commands.add_parser("last").add_argument("--dry-run", action="store_true")
    commands.add_parser("show").add_argument("batch")
    action = commands.add_parser("undo")
    action.add_argument("batch")
    action.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.root:
        os.environ["BRAINERY_ROOT"] = args.root
    if args.command == "last":
        return last(args.dry_run)
    if args.command == "undo":
        return undo(args.batch, args.dry_run)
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
            if "-answer-" in name and not storage(name).exists():
                continue
            print(name, count, "pending")


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.detach(), encoding="utf-8", errors="replace")
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(f"Ledger error: {error}")

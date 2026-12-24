"""Read selected old material locally. Keep the preview in memory only."""

import fnmatch
import json
import os
import re
import stat
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from brainery.privacy import mask

CAP = 8000


def names(path):
    """Folder names to judge. On a Mac /tmp and /var lead into /private, which is the system's, not the person's."""
    found = [p.lower() for p in path.parts]
    return found[2:] if sys.platform == "darwin" and found[:2] == ["/", "private"] else found


class Scan(list):
    def __init__(self):
        super().__init__()
        self.private = self.helpers = self.unsupported = 0
        self.unreadable = []

    def skip(self, path):
        if any(p in ("private", ".brainery") for p in names(path)):
            self.private += 1
        else:
            self.helpers += 1


def when(value):
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, timezone.utc).isoformat()
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        return "unknown"


def config():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def allowed(path):
    return not any(p in {"private", "subagents", "helpers", ".brainery"} or
                   p.startswith(("agent-", "subagent-", "helper-")) for p in names(path))


def linked(path):
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0)
                                     & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def files(path, stats, recursive=True):
    try:
        if not allowed(path) or linked(path):
            return
        if path.is_file():
            yield path
        elif recursive:
            for child in sorted(path.iterdir()):
                if not allowed(child):
                    stats.skip(child)
                elif not child.name.startswith("."):
                    yield from files(child, stats)
        else:
            for child in sorted(path.iterdir()):
                if not allowed(child):
                    stats.skip(child)
                elif not child.name.startswith(".") and child.is_file() and not linked(child):
                    yield child
    except OSError:
        stats.unreadable.append(mask(path.name))


@dataclass
class Group:
    title: str
    count: int = 0
    unknown: int = 0
    skipped: int = 0
    omitted: int = 0
    rows: list = field(default_factory=list)

    @property
    def hidden(self):
        return self.title.count("[masked]") + sum(r[3].count("[masked]") for r in self.rows)

    def add(self, time, text, priority=3, kind="you said this"):
        self.omitted += max(0, len(text) - CAP * 3)
        text = text[:CAP * 3]
        if text.strip():
            self.rows.append((priority, when(time), kind, mask(text.strip())))

    def summary(self):
        times = sorted(t[:10] for _, t, _, _ in self.rows if t != "unknown")
        span = f"{times[0]} to {times[-1]}" if times else "unknown dates"
        tokens = (sum(len(row[3]) for row in self.rows) + 2) // 3
        return (f"{self.title} | {self.count} chats/files | {span} | about {tokens} tokens | "
                f"{len(self.rows)} excerpts | {self.hidden} possible secrets hidden | {self.unknown} unknown lines | {self.skipped} skipped")


def transcript(path, group):
    group.count += 1
    with path.open("rb") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):
                row = None
            if not isinstance(row, dict):
                group.unknown += 1
                continue
            if row.get("type") in ("assistant", "system", "summary", "progress", "file-history-snapshot"):
                group.skipped += 1
                continue
            if row.get("type") != "user" or not isinstance(row.get("message"), dict):
                group.unknown += 1
                continue
            msg = row["message"]
            if (msg.get("role", "user") != "user" or row.get("isMeta") or row.get("isSidechain")
                    or row.get("agentId") or row.get("toolUseResult") or row.get("isCompactSummary")):
                group.skipped += 1
                continue
            text = msg.get("content")
            if isinstance(text, list):
                if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in text):
                    group.skipped += 1
                    continue
                text = "\n".join(b["text"] for b in text if isinstance(b, dict)
                                 and b.get("type") == "text" and isinstance(b.get("text"), str))
            if not isinstance(text, str) or not text.strip():
                group.unknown += 1
            elif text.lstrip().startswith(("<local-command", "<command-", "<task-notification",
                                           "<system-reminder", "<teammate-message")):
                group.skipped += 1
            else:
                group.add(row.get("timestamp"), text)


def claude(path, stats):
    if not path.is_dir():
        raise ValueError("No Claude Code projects here. Check the selected folder.")
    for project in sorted(path.iterdir()):
        if not allowed(project):
            stats.skip(project)
            continue
        if linked(project) or not project.is_dir():
            continue
        group = Group(mask(project.name).replace("\n", " "))
        for chat in files(project, stats, recursive=False):
            if chat.suffix == ".jsonl":
                try:
                    transcript(chat, group)
                except OSError:
                    stats.unreadable.append(mask(chat.name))
        if group.count:
            yield group


def exports(path, stats):
    if path.is_file() and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            for entry in archive.infolist():
                name = PurePosixPath(entry.filename.replace("\\", "/"))
                if not allowed(name):
                    stats.skip(name)
                    continue
                if fnmatch.fnmatch(name.name, "conversations*.json"):
                    with archive.open(entry) as stream:
                        yield json.load(stream)
    else:
        for file in files(path, stats):
            if fnmatch.fnmatch(file.name, "conversations*.json"):
                yield json.loads(file.read_bytes())


def chatgpt(path, stats):
    for data in exports(path, stats):
        if isinstance(data, dict):
            data = data.get("conversations", [data])
        if not isinstance(data, list):
            raise ValueError("Unknown conversation layout.")
        for chat in data:
            if not isinstance(chat, dict):
                continue
            group = Group(" ".join(mask(str(chat.get("title") or "Untitled")).split()), count=1)
            nodes = chat.get("mapping", {})
            if not isinstance(nodes, dict):
                group.unknown += 1
                yield group
                continue
            for node in nodes.values():
                msg = node.get("message") if isinstance(node, dict) else None
                if msg is None and isinstance(node, dict) and not node.get("parent"):
                    continue
                if not isinstance(msg, dict) or not isinstance(msg.get("author"), dict):
                    group.unknown += 1
                    continue
                meta = msg.get("metadata")
                if (msg["author"].get("role") != "user" or
                        isinstance(meta, dict) and meta.get("is_visually_hidden_from_conversation")):
                    group.skipped += 1
                    continue
                content = msg.get("content")
                parts = content.get("parts") if isinstance(content, dict) else None
                if not isinstance(parts, list):
                    group.unknown += 1
                    continue
                group.add(msg.get("create_time") or chat.get("create_time"),
                          "\n".join(s for s in parts if isinstance(s, str)))
            yield group


def notes(path, stats):
    for file in files(path, stats):
        if file.suffix.lower() not in (".md", ".txt"):
            stats.unsupported += 1
            continue
        group = Group(mask(file.name if file == path else file.relative_to(path).as_posix()), count=1)
        try:
            text = file.read_text(encoding=stats.encoding)
            stamp = file.stat().st_mtime
        except (OSError, UnicodeError):
            stats.unreadable.append(group.title)
            continue
        text = mask(text)
        first = file.stem.lower() in {"agents", "claude", "index", "readme"}
        if not first:
            group.add(stamp, "\n".join(s for s in text.splitlines() if s.startswith("#")), 2, "your note")
        group.add(stamp, text, 0 if first else 3, "your note")
        yield group


def scan(source, path=None, encoding="utf-8-sig"):
    from brainery.undo import native
    if path is None and source != "claude":
        raise ValueError("Choose a source path first.")
    path = Path(path) if path is not None else config() / "projects"
    path = native(path.absolute())
    if not path.exists() or not allowed(path) or not allowed(path.resolve()) or linked(path):
        raise ValueError("Choose an existing non-private source without links.")
    stats = Scan()
    stats.encoding = encoding
    stats.extend({"claude": claude, "chatgpt": chatgpt, "notes": notes}[source](path, stats))
    return stats


def choose(selection, length):
    selection = selection.strip()
    if not selection or selection.lower() in {"none", "ok", "stop", "cancel", "skip", "later"}:
        return []
    if selection.lower() == "all":
        return list(range(length))
    indexes = list(dict.fromkeys(int(n) - 1 for n in re.split(r"[,\s]+", selection.strip())))
    if any(i < 0 or i >= length for i in indexes):
        raise ValueError("Choose numbers from the list.")
    return indexes


def extract(groups, selection, cap=CAP):
    if cap <= 0:
        raise ValueError("The token cap must be positive.")
    selected = choose(selection, len(groups))
    budget = cap * 3 // max(1, len(selected))
    result, omitted = [], 0
    for i in selected:
        group = groups[i]
        omitted += bool(group.omitted)
        label = mask(group.title).replace("[", "(").replace("]", ")").replace("|", "/")[:160]
        left = budget
        rows = sorted(group.rows, key=lambda r: "" if r[1] == "unknown" else r[1], reverse=True)
        rows.sort(key=lambda r: r[0])
        # A title must never displace the only message from a short chat.
        if group.title:
            rows.append((4, rows[0][1] if rows else "unknown", "my guess", group.title))
        for _, time, kind, text in rows:
            prefix = f"[{i + 1}. {label} | {time[:10]} | {kind}] "
            take = max(0, left - len(prefix) - 1)
            if take:
                result.append(prefix + text[:take])
                left -= len(result[-1]) + 1
            if take < len(text):
                omitted += 1
    return result, omitted

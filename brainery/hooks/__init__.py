"""Shared Claude Code hook input, output, and per-chat state."""

import hashlib
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from brainery.privacy import mask
from brainery import inside, root, state

LIMIT = 9499


def location(data):
    cwd = data.get("cwd", str(root()))
    if not isinstance(cwd, str) or not cwd:
        return None
    return inside(cwd).resolve()


def tool_file(data):
    args = data.get("tool_input")
    if not isinstance(args, dict):
        return None
    name = args.get("file_path")
    if not isinstance(name, str) or not name or not location(data):
        return None
    path = inside(location(data) / name).relative_to(root())
    if "private" not in (p.lower() for p in path.parts):
        return path


def chat_id(data):
    key = data.get("session_id")
    if isinstance(key, str) and key:
        return hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:12]


@contextmanager
def session(data, kind):
    # Never use an untrusted chat or agent identifier as a filename.
    key = data.get("session_id")
    if not isinstance(key, str) or not key:
        yield {}
        return
    digest = hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:16]
    folder = inside(state() / "hooks")
    path = inside(folder / f"{kind}-{digest}.json")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        value = {}
    value = value if isinstance(value, dict) else {}
    yield value
    try:
        folder.mkdir(exist_ok=True, parents=True)
        temporary = folder / (uuid4().hex[:12] + ".tmp")
        try:
            temporary.write_text(json.dumps(value), encoding="utf-8")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError:
        pass  # Missing state may repeat a reminder. It must not block a prompt.


def handle(raw, event, callback):
    try:
        data = json.loads(raw.decode("utf-8-sig", "replace"))
        if not isinstance(data, dict) or data.get("hook_event_name", event) != event:
            return None
        text = callback(data)
        if text:
            text = mask(text)[:LIMIT]
            if event == "SessionStart":
                text = text[:{"context": 2700, "rules": 1800, "base": 950}.get(callback.__name__, 950)]
                if callback.__name__ == "context":
                    text = (f"PY = {sys.executable}\nUndo ID = {chat_id(data) or 'unavailable'}\n" + text)[:3000]
            return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        # Bad JSON, stale files, broken links and invalid paths must leave chat usable.
        return None


def run(event, callback):
    raw = sys.stdin.buffer.read()
    output = handle(raw, event, callback)
    if output:
        if event == "SessionStart":
            try:
                data = json.loads(raw.decode("utf-8-sig", "replace"))
                if location(data) != root() or data.get("source", "startup") not in ("startup", "clear", "resume"):
                    raise ValueError("Only a new root chat counts as setup proof")
                generation = json.loads(inside(".brainery/manifest.json").read_bytes())["generation"]
                marker = inside(state() / ("startup-" + callback.__name__ + ".json"))
                marker.write_text(json.dumps({"generation": generation, "root": str(root())}),
                                  encoding="utf-8")
            except (ValueError, KeyError, OSError, TypeError):
                pass
        # Pipe encodings on Windows can corrupt non-ASCII paths.
        sys.stdout.buffer.write(json.dumps(output, ensure_ascii=False).encode("utf-8", "replace"))

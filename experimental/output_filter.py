"""EXPERIMENT, not proven. Shorten long command output before the agent reads it.

The whole output goes to a file. The agent sees the start, the end, lines that look like errors, and the file's path.
Commands that read a file stay whole unless the hook gets --all. On any doubt or error the output stays as it was.
"""

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

LIMIT, EDGE, NOTES = 8000, 1500, 20  # characters, characters at each end, error lines
ALARM = re.compile(r"\b(error|errors|failed|failure|fatal|exception|traceback|warning|denied|hata|uyarı)\b", re.I)
READER = re.compile(r"(^|[;&|(\n]\s*)(cat|sed -n|head|tail|less|more|type|bat|jq|git (show|diff)|Get-Content)\b", re.I)


def folder(data):
    state = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".") / ".brainery"
    return (state if state.is_dir() else Path(tempfile.gettempdir()) / "brainery") / "outputs"


def shorten(text, path):
    """None when nothing would be gained."""
    if len(text) <= LIMIT:
        return None
    start = text[:EDGE].rpartition("\n")[0] or text[:EDGE]
    end = text[-EDGE:].partition("\n")[2] or text[-EDGE:]
    first = start.count("\n") + 1
    middle = text[len(start):len(text) - len(end)].split("\n")
    alarms = [f"{first + i}: {line[:200]}" for i, line in enumerate(middle) if ALARM.search(line)]
    parts = [start, f"[{len(middle)} lines hidden. Whole output: {path}]"]
    if alarms:
        parts += alarms[:NOTES]
        if len(alarms) > NOTES:
            parts.append(f"[{len(alarms) - NOTES} more lines like these]")
        parts.append("[end of the output]")
    short = "\n".join([*parts, end])
    return short if len(short) < len(text) * 0.8 else None


def run(data):
    result = data.get("tool_response")
    command = (data.get("tool_input") or {}).get("command") or ""
    if (data.get("tool_name") not in ("Bash", "PowerShell") or not isinstance(result, dict) or result.get("isImage")
            or not isinstance(result.get("stdout"), str) or ("--all" not in sys.argv and READER.search(command))):
        return None
    where = folder(data)
    path = where / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.txt"
    short = shorten(result["stdout"], path)
    if short is None:
        return None
    where.mkdir(parents=True, exist_ok=True)
    path.write_text(result["stdout"], encoding="utf-8")
    for old in where.glob("*.txt"):
        if time.time() - old.stat().st_mtime > 2 * 86400:
            old.unlink(missing_ok=True)
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": {**result, "stdout": short}}}


if __name__ == "__main__":
    try:
        answer = run(json.loads(sys.stdin.buffer.read().decode("utf-8-sig")))
        if answer:
            sys.stdout.buffer.write(json.dumps(answer).encode("ascii"))
    except Exception:  # the agent then reads the original output
        pass

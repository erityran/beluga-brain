"""File-based context and recovery tools for coding agents."""

import os
import sys
from functools import lru_cache
from pathlib import Path

# Bare -m may have cached this first module before our code got control.
# The documented -B commands and hook runner prevent even that first write.
if not sys.dont_write_bytecode and __cached__:
    cached = Path(__cached__)
    if cached.parent == Path(__file__).parent / "__pycache__":
        try:
            cached.unlink(missing_ok=True)
            cached.parent.rmdir()
        except OSError:
            pass
sys.dont_write_bytecode = True


def root() -> Path:
    """The only vault setting. Resolve it at call time for isolated clients."""
    return resolved(os.path.abspath(os.environ.get("BRAINERY_ROOT") or Path(__file__).parent.parent))


@lru_cache(maxsize=8)
def resolved(name):
    return Path(name).resolve()


def inside(path) -> Path:
    """Keep the spelling of a rename target even on case-insensitive disks."""
    base = root()
    candidate = Path(os.path.abspath(base / path))
    if not candidate.is_relative_to(base) or not candidate.resolve().is_relative_to(base):
        raise ValueError("Outside the selected folder")
    return candidate


def state() -> Path:
    return inside(".brainery")


def markers(data):
    """Split only one freestanding pair outside Markdown fences."""
    found, fence, offset = [], b"", 0
    begin, end = b"<!-- brainery:begin -->", b"<!-- brainery:end -->"
    for line in data.splitlines(True):
        raw = line.rstrip(b"\r\n")
        text = raw.strip()
        if fence:
            if text.startswith(fence) and not text.strip(fence[:1]):
                fence = b""
        elif text.startswith((b"~~~", b"\x60" * 3)):
            fence = text[:len(text) - len(text.lstrip(text[:1]))]
        elif raw in (begin, end):
            found.append((raw, offset))
        offset += len(line)
    if [m for m, _ in found] == [begin, end]:
        left, right = (pos for _, pos in found)
        return data[:left], data[left+len(begin):right], data[right+len(end):]

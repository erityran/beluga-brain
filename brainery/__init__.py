"""File-based context and recovery tools for coding agents."""

import os
import sys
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
    return Path(os.environ.get("BRAINERY_ROOT") or Path(__file__).resolve().parent.parent).resolve()


def inside(path) -> Path:
    """Keep the spelling of a rename target even on case-insensitive disks."""
    base = root()
    candidate = Path(os.path.abspath(base / path))
    candidate.relative_to(base)
    candidate.resolve().relative_to(base)
    return candidate


def state() -> Path:
    return inside(".brainery")

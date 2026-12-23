"""File-based context and recovery tools for coding agents."""

import os
from pathlib import Path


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

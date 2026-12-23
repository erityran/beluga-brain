"""Relative-path entry point for the project hook commands."""

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from brainery.hooks import run
from brainery.hooks.context import context
from brainery.hooks.parent import parent
from brainery.hooks.remind import remind
from brainery.hooks.route import route
from brainery.hooks.rules import rules

HANDLERS = {
    "context": ("SessionStart", context),
    "rules": ("SessionStart", rules),
    "route": ("UserPromptSubmit", route),
    "remind": ("PreToolUse", remind),
    "parent": ("PostToolUse", parent),
}

if __name__ == "__main__":
    run(*HANDLERS[sys.argv[1]])

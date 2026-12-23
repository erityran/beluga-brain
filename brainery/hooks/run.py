"""Relative-path entry point for the project hook commands."""

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from brainery.hooks import run
from brainery.hooks.base import base
from brainery.hooks.context import context
from brainery.hooks.parent import parent
from brainery.hooks.remind import remind
from brainery.hooks.route import route
from brainery.hooks.rules import rules

HANDLERS = {
    "base": ("SessionStart", base),
    "context": ("SessionStart", context),
    "rules": ("SessionStart", rules),
    "route": ("UserPromptSubmit", route),
    "remind": ("PreToolUse", remind),
    "parent": ("PostToolUse", parent),
}

if __name__ == "__main__":
    if "--brainery" in sys.argv:
        os.environ["BRAINERY_ROOT"] = str(Path(__file__).resolve().parents[2])
    run(*HANDLERS[sys.argv[1]])

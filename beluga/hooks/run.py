"""Relative-path entry point for the project hook commands."""

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from beluga.hooks import run
from beluga.hooks.base import base
from beluga.hooks.context import context
from beluga.hooks.parent import parent
from beluga.hooks.remind import remind
from beluga.hooks.route import route
from beluga.hooks.rules import rules

HANDLERS = {
    "base": ("SessionStart", base),
    "context": ("SessionStart", context),
    "rules": ("SessionStart", rules),
    "route": ("UserPromptSubmit", route),
    "remind": ("PreToolUse", remind),
    "parent": ("PostToolUse", parent),
}

if __name__ == "__main__":
    if "--beluga" in sys.argv:
        os.environ["BELUGA_ROOT"] = str(Path(__file__).resolve().parents[2])
    run(*HANDLERS[sys.argv[1]])

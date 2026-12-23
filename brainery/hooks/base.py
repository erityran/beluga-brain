"""A separate budget for the defaults. Personal overrides cannot disable B1."""

import re

from brainery import inside, root
from brainery.hooks import location


def base(data):
    if location(data) != root():
        return
    try:
        personal = inside("brain/Rules.md").read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        personal = ""
    off = set(re.findall(r"(?im)^[ \t]*Off:[ \t]*B([2-9])[ \t]*$", personal))
    text = inside("brainery/rules-base.md").read_text(encoding="utf-8-sig")
    lines = [line for line in text.splitlines()
             if not (line.startswith("B") and line[1:2] in off and line[2:3] == ".")]
    return "[brainery/rules-base.md]\n" + "\n".join(lines)

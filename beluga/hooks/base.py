"""A separate budget for the defaults. Personal overrides cannot disable B1."""

import re

from beluga import inside, root
from beluga.hooks import location


def base(data):
    if location(data) != root():
        return
    try:
        personal = inside("brain/Rules.md").read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        personal = ""
    off = set(re.findall(r"(?im)^[ \t]*Off:[ \t]*B([2-9])[ \t]*$", personal))
    text = inside("beluga/rules-base.md").read_text(encoding="utf-8-sig")
    lines = [line for line in text.splitlines()
             if not (line.startswith("B") and line[1:2] in off and line[2:3] == ".")]
    return "[beluga/rules-base.md]\n" + "\n".join(lines)

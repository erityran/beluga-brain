"""Check newly written knowledge notes for an early parent link."""

import re
from itertools import islice

from brainery import inside
from brainery.hooks import tool_file


def parent(data):
    from brainery.undo import tool
    warning = tool(data, post=True)
    if warning:
        return warning
    if data.get("tool_name") != "Write":
        return
    path = tool_file(data)
    if not path or path.suffix.lower() != ".md" or path.parts[0].lower() != "knowledge":
        return
    if path.stem.lower() in ("index", "readme", path.parent.name.lower()):
        return
    with inside(path).open(encoding="utf-8-sig", errors="replace") as stream:
        for line in islice(stream, 15):
            if re.match(r"^\s*>?\s*Parent\s*:\s*\[.+?\]\([^)]+\)", line, re.I):
                return
    return (f"{path.as_posix()} needs a Parent link under the title. "
            "Link to the nearest index and add the note to that index.")

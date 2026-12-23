"""Refresh a marked region of the thread index. Leave handwritten text alone."""

import argparse
import os
import json
import sys
from brainery.privacy import mask
import re
from urllib.parse import quote
from uuid import uuid4

from brainery import inside, markers

START = "<!-- brainery:begin -->"
END = "<!-- brainery:end -->"


def maintain(write=False, brief=False):
    folder = inside("brain/Threads")
    if not folder.is_dir():
        return []
    manifest = inside(".brainery/manifest.json")
    owned = manifest.exists() and "brain/Threads.md" in json.loads(manifest.read_bytes()).get("starters", {})
    lines, warnings = [], []
    for area in sorted(folder.glob("*.md")):
        if area.is_symlink():
            continue
        topics = []
        start = len(warnings)
        try:
            text = mask(area.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError):
            warnings.append("NOTE Skipped unreadable file " + mask(area.name))
            continue
        for line in text.splitlines():
            match = re.match(r"^- \*\*(.+?)\*\*", line)
            if not match:
                continue
            topics.append(match[1])
            visible = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", line)
            if len(visible) > 300:
                warnings.append(f"Shorten the topic in {area.name}: {match[1][:80]}")
            if re.search(r"\(done\b|next:\s*none\b", line, re.I):
                warnings.append(f"Review completed topic in {area.name}: {match[1][:80]}")
        if brief and len(warnings) > start:
            warnings[start:] = [f"{len(warnings)-start} warnings. Example: {warnings[start]}"]
        if topics:
            # Hand-written indexes drifted. Derive one entry per area instead.
            more = f" (+{len(topics) - 1})" if len(topics) > 1 else ""
            lines.append(f"- {topics[0][:110]}{more} [area](Threads/{quote(area.name)})")
    path = inside("brain/Threads.md")
    if not owned and (manifest.exists() or path.exists()):
        return warnings
    old = path.read_bytes().decode("utf-8") if path.exists() else ""
    newline = "\r\n" if "\r\n" in old else "\n"
    section = newline.join([START, *lines, END])
    if not old:
        new = "# Threads" + newline * 2 + section + newline
    elif pair := markers(old.encode()):
        left, body, tail = (part.decode() for part in pair)
        if any(line.strip() and not re.fullmatch(r"- .* \[area\]\(Threads/[^)]+\.md\)", line)
               for line in body.splitlines()):
            # An agent may have added a topic directly to the index. Do not erase it.
            return warnings + ["Move handwritten text out of the generated section in brain/Threads.md."]
        new = left + section + tail
    else:
        return warnings + ["Check the generated section markers in brain/Threads.md."]
    if new != old:
        if write:
            temporary = path.with_suffix("." + uuid4().hex + ".tmp")
            try:
                temporary.write_bytes(new.encode("utf-8"))
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
        else:
            warnings.append("Thread index needs a refresh. Run with --write.")
    return warnings


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    print("\n".join(maintain(parser.parse_args().write)) or "Thread index is current.")

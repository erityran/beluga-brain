"""Keep session context short in subprojects. Never send vault text elsewhere."""

import json

from brainery import inside, root
from brainery.hooks import location

LIMIT = 1800


def document(name):
    try:
        text = inside("brain/" + name).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return "NOTE Skipped unreadable file brain/" + name
    heading = f"[brain/{name}]\n"
    if len(heading + text) > LIMIT:
        end = text.rfind("\n", 0, LIMIT - 150)
        text = text[:end if end > 0 else LIMIT - 150] + f"\n[Truncated. Read the rest in brain/{name}.]"
    return heading + text


def context(data):
    cwd = location(data)
    if cwd is None:
        return
    text = document("Core.md")
    if cwd == root():
        proof = inside(".brainery/check.json")
        if proof.is_file():
            word = json.loads(proof.read_bytes())["word"]
            text = f"Check word: {word}\n" + text
        from brainery.hooks.threads import maintain
        try:
            warnings = maintain(write=True, brief=True)
            if warnings:
                text += "\n" + "\n".join(warnings)
        except (OSError, ValueError):
            text += "\nCheck the thread index manually."
        from brainery.hooks.daily import startup
        from brainery.undo import expire
        try:
            expire()
        except (OSError, ValueError, TypeError, AttributeError):
            text += "\nNOTE Could not clear old answer copies."
        tail = startup()
        if tail:
            text = text[:max(0, 2700 - len(tail) - 1)] + "\n" + tail
    return text[:2700]

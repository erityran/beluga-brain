"""Keep session context short in subprojects. Never send vault text elsewhere."""

import json

from brainery import inside, root
from brainery.hooks import LIMIT, location


def document(name):
    text = inside("brain/" + name).read_text(encoding="utf-8-sig")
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
            warnings = maintain(write=True)
            if warnings:
                text += "\n" + "\n".join(warnings)
        except (OSError, ValueError):
            text += "\nCheck the thread index manually."
    return text

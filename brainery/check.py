"""Run the startup, navigation and rule checks from the vault root."""

import re
import sqlite3
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from brainery import ask, inside, root
from brainery.hooks import LIMIT
from brainery.hooks.base import base
from brainery.hooks.route import branches, matches
from brainery.setup import AREAS, LOCAL, MANAGED, MANIFEST, SHARED, read_json, settings
from brainery.triggers import CASES


def doctor():
    errors = []
    record = read_json(inside(MANIFEST))
    if not record or Path(record.get("root", "")) != root():
        errors.append("Open the installed folder or rerun setup after a move")
    if Path.cwd().resolve() != root():
        errors.append(f"Start in {root()}")
    local = settings(inside(LOCAL))
    shared = settings(inside(SHARED))
    if any(obj.get("disableAllHooks") for obj in (shared, local)):
        errors.append("Enable hooks in project settings")
    saved = record.get("hooks", {})
    if not saved or any(group not in local.get("hooks", {}).get(event, [])
                        for event, group in saved.items()):
        errors.append("Restore the local Brainery hooks by rerunning setup")
    for handler in ("context", "rules", "base"):
        marker = read_json(inside(f".brainery/startup-{handler}.json"))
        if (not marker or marker.get("generation") != record.get("generation")
                or marker.get("root") != str(root())):
            errors.append(f"{handler} startup missing")
    if any("startup missing" in e for e in errors):
        errors.append("Trust the folder, check hook policy, update Claude Code for args and start a new chat")
    if not inside(".brainery/check.json").is_file():
        errors.append("Run setup again to reset the check word")
    for name in ("Core.md", "Rules.md"):
        text = inside("brain/" + name).read_text(encoding="utf-8-sig")
        if not text.strip() or len(text) + len(name) + 64 > LIMIT:
            errors.append(f"Keep brain/{name} nonempty and under {LIMIT - 80} characters")
    defaults = base({})
    if not defaults or "B1." not in defaults or len(defaults) > LIMIT:
        errors.append("Restore the short base rules including B1")
    if not any(path == "knowledge/setup-check.md" for path, _, _ in ask.search("quartzpinewheel")):
        errors.append("Restore knowledge/setup-check.md and refresh search")
    for name in MANAGED:
        if not inside(name).is_file():
            errors.append(f"Restore {name} with update")
            break
    return not errors, ". ".join(errors) or f"Startup, Core, own and base rules, size and search verified in {root()}"


LINK = re.compile(r"\[[^]\n]*\]\(([^)\n]+)\)")
PARENT = re.compile(r"^\s*>?\s*Parent:\s*\[[^]]+\]\(([^)]+)\)", re.I | re.M)


def documents():
    for name, _ in ask.notes():
        if name.split("/")[0] in {"knowledge", "brain", "projects", "sources", "archive", "AGENTS.md", "CLAUDE.md"}:
            text = inside(name).read_text(encoding="utf-8-sig")
            yield name, re.sub(r"(?ms)^\x60{3}.*?^\x60{3}|\x60[^\x60\n]*\x60", "", text)


def destination(name, raw):
    url = urlsplit(raw.strip("<>"))
    if url.scheme or url.netloc or not url.path:
        return None
    path = Path(name).parent / unquote(url.path)
    if "private" in (x.lower() for x in path.parts):
        raise ValueError("Private links are unsupported")
    return inside(path)


def links():
    for name, text in documents():
        for link in LINK.findall(text):
            path = destination(name, link)
            if path is not None and not path.exists():
                return False, f"Repair {link} in {name}"
    return True, "Local Markdown targets exist"


def parents():
    graph = {}
    for name, text in documents():
        if not name.startswith("knowledge/") or name == "knowledge/index.md":
            continue
        found = PARENT.findall(text)
        if len(found) != 1 or not PARENT.search("\n".join(text.splitlines()[:15])):
            return False, f"Give {name} one Parent link near the title"
        path = destination(name, found[0])
        if path is None or not path.is_file():
            return False, f"Fix the parent in {name}"
        graph[name] = path.relative_to(root()).as_posix()
    for name in graph:
        seen = set()
        current = name
        while current != "knowledge/index.md":
            if current in seen or current not in graph:
                return False, f"Reconnect {name} to knowledge/index.md without cycles"
            seen.add(current)
            current = graph[current]
    return True, f"{len(graph)} notes have one path to the index"


def sizes():
    for name, branch in branches().items():
        if name.startswith("brainery/rules/") and not 5 <= len(branch.text.splitlines()) <= 12:
            return False, f"Keep {name} at 5–12 lines"
        if "/Rules/" in name or "/rules/" in name:
            if len(branch.text) + len(name) + 5 > LIMIT - 1000:
                return False, f"Split {name} into smaller branches"
    return True, "Rule branches fit the routing budget"


def triggers():
    catalog = branches()
    cases = CASES.copy()
    for area in AREAS.values():
        if area != "general" and f"brain/Threads/{area}.md" in catalog:
            phrase = "personal projects" if area == "personal-projects" else area + " topics"
            cases[area] = ([phrase, "show " + phrase, "review " + phrase], ["advice", "topics", "list"])
    for key, (yes, no) in cases.items():
        if key == "general" and "brain/Threads/general.md" not in catalog:
            continue
        folder = "brain/Threads" if key == "backlog" or key in AREAS.values() else "brainery/rules"
        name = f"{folder}/{key}.md"
        for prompt in yes + no:
            if bool(matches(prompt, catalog).get(name)) != (prompt in yes):
                return False, f"Check {name} for '{prompt}'"
    return True, "Positive and negative trigger examples pass"


def main():
    failed = False
    for label, test in (("doctor", doctor), ("links", links), ("parents", parents),
                        ("rule sizes", sizes), ("triggers", triggers)):
        try:
            ok, detail = test()
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, sqlite3.Error) as error:
            ok, detail = False, f"Check the affected file or restore it with setup. {error}"
        print(label, "OK" if ok else "FAIL", " ".join(detail.splitlines()))
        failed |= not ok
    return int(failed)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

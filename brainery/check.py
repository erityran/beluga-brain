"""Run the startup, navigation and rule checks from the vault root."""

import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from brainery import ask, imports, inside, root
from brainery.privacy import mask, sensitive
from brainery.hooks import LIMIT
from brainery.hooks.context import LIMIT as DOCUMENT_LIMIT
from brainery.hooks.base import base
from brainery.hooks.route import branches, matches
from brainery.setup import digest, LOCAL, MANAGED, MANIFEST, SHARED, read_json, settings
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
        try:
            text = inside("brain/" + name).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            note("Skipped unreadable file brain/" + name)
            continue
        if not text.strip() or len(text) + len(name) + 64 > DOCUMENT_LIMIT:
            detail = f"Keep brain/{name} nonempty and under {DOCUMENT_LIMIT - 80} characters"
            if problem("brain/" + name, detail):
                errors.append(detail)
    defaults = base({})
    if not defaults or "B1." not in defaults or len(defaults) > LIMIT:
        errors.append("Restore the short base rules including B1")
    if owned("knowledge/setup-check.md") and not any(
            path == "knowledge/setup-check.md" for path, _, _ in ask.search("quartzpinewheel")):
        errors.append("Restore knowledge/setup-check.md and refresh search")
    for name in MANAGED:
        if not inside(name).is_file():
            errors.append(f"Restore {name} with update")
            break
    return not errors, ". ".join(errors) or "Startup, rules and search checked"


LINK = re.compile(r"\[[^]\n]*\]\(([^)\n]+)\)")
PARENT = re.compile(r"^\s*>?\s*Parent:\s*\[[^]]+\]\(([^)]+)\)", re.I | re.M)


def owned(name):
    record = read_json(inside(MANIFEST))
    return name in record.get("starters", {}) or name in record.get("files", {})


def note(detail):
    print("NOTE", mask(detail))


def problem(name, detail):
    if owned(name):
        return True
    note(detail)
    return False


def documents():
    for name, _ in ask.notes():
        if name.startswith("brainery/"):
            continue
        try:
            text = inside(name).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError, ValueError):
            note("Skipped unreadable file " + name)
            continue
        yield name, re.sub(r"(?ms)^`{3}.*?^`{3}|`[^`\n]*`", "", text)


def destination(name, raw):
    raw = re.sub(r"""\s+(?:"[^"]*"|'[^']*')\s*$""", "", raw.strip())
    url = urlsplit(raw.strip("<>"))
    if url.scheme or url.netloc or not url.path:
        return None
    path = Path(name).parent / unquote(url.path)
    if "private" in (x.lower() for x in path.parts):
        raise ValueError("Private link")
    return inside(path)


def links():
    for name, text in documents():
        for link in LINK.findall(text):
            try:
                path = destination(name, link)
                missing = path is not None and not path.exists()
            except (OSError, ValueError, RuntimeError):
                missing = True
            if missing:
                detail = f"Check a local link in {name}"
                if problem(name, detail):
                    return False, detail
    return True, "Starter links checked"


def parents():
    graph = {}
    for name, text in documents():
        if not name.startswith("knowledge/") or name == "knowledge/index.md":
            continue
        found = PARENT.findall(text)
        try:
            path = destination(name, found[0]) if len(found) == 1 else None
            if path is None or not path.is_file() or not PARENT.search("\n".join(text.splitlines()[:15])):
                raise ValueError
            graph[name] = path.relative_to(root()).as_posix()
        except (OSError, ValueError, RuntimeError):
            detail = f"No single working Parent link near the title of {name}"
            if problem(name, detail):
                return False, detail
    for name in graph:
        seen = set()
        current = name
        while current != "knowledge/index.md":
            if current in seen or current not in graph:
                detail = f"No path from {name} to knowledge/index.md"
                if problem(name, detail):
                    return False, detail
                break
            seen.add(current)
            current = graph[current]
    return True, "Starter parents checked"


def sizes():
    for name, branch in branches().items():
        if ((name.startswith("brainery/rules/") and not 5 <= len(branch.text.splitlines()) <= 12)
                or ("/rules/" in name.lower() and len(branch.text) + len(name) + 5 > LIMIT - 1000)):
            detail = f"Check the size of {name}"
            if problem(name, detail):
                return False, detail
    return True, "Rule branches checked"


def triggers():
    catalog = branches()
    for key, (yes, no) in CASES.items():
        if key in ("general", "backlog"):
            continue
        name = f"brainery/rules/{key}.md"
        for prompt in yes + no:
            if bool(matches(prompt, catalog).get(name)) != (prompt in yes):
                detail = f"Check {name} for '{prompt}'"
                if problem(name, detail):
                    return False, detail
                break
    return True, "Shipped rule examples checked"


def git_files():
    """Read all staged text in a single local Git process, including cleaned files."""
    try:
        result = subprocess.run(["git", "-C", str(root()), "grep", "--cached", "--no-color",
                                 "-I", "-z", "-e", "^", "--", "."], capture_output=True, timeout=30)
        if result.returncode not in (0, 1):
            raise OSError
        blobs = {}
        for row in result.stdout.split(b"\n"):
            name, sep, line = row.partition(b"\0")
            if sep:
                blobs.setdefault(os.fsdecode(name), bytearray()).extend(line + b"\n")
        for name, data in blobs.items():
            yield name, bytes(data)
    except (OSError, subprocess.SubprocessError):
        if any((p / ".git").exists() for p in [root(), *root().parents]):
            raise ValueError("Could not check staged files. Check Git before sharing.")


def secrets():
    shipped = read_json(inside(MANIFEST)).get("files", {})
    flagged = set()
    paths = {}
    for folder, dirs, files in os.walk(root(), followlinks=False):
        dirs[:] = [d for d in dirs if d.lower() not in ask.SKIP | {".git", ".brainery", ".brainery-removed"}
                   and not imports.linked(Path(folder) / d)]
        for file in files:
            p = Path(folder) / file
            name = p.relative_to(root()).as_posix()
            if not p.is_symlink():
                paths[name] = None
    staged = []
    for name, data in git_files():
        if data is None:
            paths[name] = None
        else:
            staged.append((name, data))
    for name, data in [*paths.items(), *staged]:
        if Path(name).name.lower().startswith(".env"):
            flagged.add(name)
            continue
        if "private" in (p.lower() for p in Path(name).parts):
            flagged.add(name)
            continue
        try:
            if data is None:
                p = inside(name)
                if not p.is_file() or p.is_symlink():
                    continue
                data = p.read_bytes()
            # The installed detector and parser contain their own example patterns.
            # Scan local edits and staged differences, never exempt a whole directory.
            if name.endswith((".py", ".txt")) and name in MANAGED and shipped.get(name) == digest(data):
                continue
            if b"\0" in data[:4096]:
                continue
            if name == LOCAL:
                import json
                for group in read_json(inside(MANIFEST)).get("hooks", {}).values():
                    for hook in group["hooks"]:
                        for part in (hook["command"], hook["args"][0]):
                            data = data.replace(json.dumps(part, ensure_ascii=False).encode(), b'""')
            if sensitive(data.decode("utf-8-sig", "replace")):
                flagged.add(name)
        except (OSError, ValueError, UnicodeError):
            note("Skipped unreadable file " + name)
    if flagged:
        return False, "Review possible credentials or private files in " + ", ".join(sorted(flagged))
    return True, "Local and staged files checked"


def main():
    failed = False
    for label, test in (("doctor", doctor), ("links", links), ("parents", parents),
                        ("rule sizes", sizes), ("triggers", triggers), ("secrets", secrets)):
        try:
            ok, detail = test()
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, sqlite3.Error) as error:
            ok, detail = False, f"Check the affected file or restore it with setup. {error}"
        print(label, "OK" if ok else "FAIL", mask(" ".join(detail.splitlines())))
        failed |= not ok
    return int(failed)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

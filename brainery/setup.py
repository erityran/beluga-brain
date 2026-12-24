"""Install or maintain a Brainery folder with a standard-library Python."""

import argparse
import hashlib
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date
from pathlib import Path
from uuid import uuid4

SOURCE = Path(__file__).resolve().parent.parent
if __package__ in (None, ""):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(SOURCE))

from brainery import imports, inside, root, undo, privacy
from brainery.triggers import CASES

MANIFEST = ".brainery/manifest.json"
CHECK = ".brainery/check.json"
LOCAL = ".claude/settings.local.json"
SHARED = ".claude/settings.json"
AGENT_FILES = (".claude/agents/lean.md", ".claude/skills/brainery/SKILL.md")
PACKAGE = """
__init__.py ask.py undo.py setup.py check.py imports.py triggers.py privacy.py tips.md hooks/daily.py maintenance.py
hooks/__init__.py hooks/context.py hooks/base.py hooks/parent.py hooks/remind.py
hooks/route.py hooks/rules.py hooks/run.py hooks/threads.py
dictionary.tr-en.txt rules-base.md guide.md VERSION
""".split()
BRANCHES = set(CASES) - {"general", "backlog"}
MANAGED = sorted(["brainery/" + p for p in PACKAGE] +
                 [f"brainery/rules/{name}.md" for name in BRANCHES] + list(AGENT_FILES))
STARTERS = """
brain/Core.md brain/Rules.md brain/Rules/README.md brain/Threads.md
brain/Threads/general.md brain/Threads/backlog.md brain/Journal.md
knowledge/index.md knowledge/general.md knowledge/decisions/index.md
knowledge/problems.md knowledge/setup-check.md projects/README.md
sources/raw/README.md sources/clean/README.md archive/README.md
""".split()
AREAS = {"A bit of everything": "general", "Study": "study", "Work": "work",
         "Personal projects": "personal-projects", "Home": "home"}
QUESTIONS = [
    ("language", "Which language should I use with you and in your notes?",
     ["English", "Türkçe"]),
    ("name", "What should I call you?", ["No name needed", "I will type it"]),
    ("use", "What will you mostly use me for?", list(AREAS)),
    ("answers", "How should my answers be?", ["Short, in plain words", "Detailed, with reasons", "Technical"]),
    ("action", "When a job is clear, should I just do it?",
     ["Yes, then tell me what changed", "Show me the plan first"]),
    ("topic", "What is one thing you are working on now? One line is enough.", ["Skip", "I will type it"]),
    ("sources", "Should I learn from older material? I only count files first.",
     ["Not now", "Claude Code chats on this computer", "ChatGPT export", "A folder of notes"]),
]
PROOF = 'Open a new chat in this folder and type: "What do you know about me, and what is the check word?"'


def check_path():
    if len(str(root())) > 150:
        raise ValueError("This folder path is over 150 characters. Choose a shorter folder path.")


def detect(light=False):
    check_path()
    if light:
        return
    if sys.version_info < (3, 9):
        raise ValueError("This Python is too old. Try Python 3.9 or newer.")
    if not Path(sys.executable).is_file() or subprocess.run(
            [sys.executable, "--version"], capture_output=True, timeout=5).returncode:
        raise ValueError("This Python path cannot run. Try the next one.")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
    print("Python", sys.version.split()[0], "with SQLite FTS5:", sys.executable)
    print("Folder:", privacy.mask(str(root())))
    if any(x in str(root()).lower() for x in ("onedrive", "icloud", "mobile documents", "dropbox")):
        print("Synced folder: keep files available offline and pause conflicting edits.")


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def read_json(path):
    if not path.exists():
        return {}
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate key")
        return obj

    def invalid(value):
        raise ValueError(value)

    try:
        value = json.loads(path.read_bytes().decode("utf-8-sig"), object_pairs_hook=unique,
                           parse_constant=invalid)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError as error:
        raise ValueError(f"{path.name}, line {error.lineno}, column {error.colno}. "
                         "Run repair to preview the smallest fix.") from error
    except ValueError:
        pass
    raise ValueError(f"Invalid JSON object in {path}. Restore a valid copy and retry.")


def settings(path):
    obj = read_json(path)
    hooks = obj.get("hooks", {})
    if not isinstance(hooks, dict) or any(
        not isinstance(groups, list) or any(not isinstance(g, dict) or
            not isinstance(g.get("hooks"), list) for g in groups) for groups in hooks.values()
    ):
        raise ValueError(f"Invalid hooks in {path}. Restore valid settings and retry.")
    return obj


def commands():
    script = str(root() / "brainery/hooks/run.py")
    for event, matcher, handlers in (
        ("SessionStart", "", ["context", "rules", "base"]),
        ("UserPromptSubmit", "", ["route"]),
        ("PreToolUse", "Write|Edit", ["remind"]),
        ("PostToolUse", "Write|Edit", ["parent"]),
    ):
        group = {"hooks": [{"type": "command", "command": sys.executable,
                            "args": [script, handler, "--brainery"]} for handler in handlers]}
        if matcher:
            group["matcher"] = matcher
        yield event, group


def configure(obj, old, remove):
    hooks = obj.setdefault("hooks", {})
    fresh = {} if remove else dict(commands())
    for event, group in old.items():
        groups = hooks.get(event, [])
        for g in groups[:]:
            kept = []
            for hook in g["hooks"]:
                if not any(hook.get("args") == h["args"] and hook.get("command") == h["command"]
                           for h in group["hooks"]):
                    kept.append(hook)
                    continue
                for new in fresh.get(event, {}).get("hooks", []):
                    if new["args"][1] == hook["args"][1]:
                        new.update({k: v for k, v in hook.items() if k not in new})
            if kept:
                g["hooks"] = kept
            elif g["hooks"]:
                groups.remove(g)
        if not groups:
            hooks.pop(event, None)
    for event, group in fresh.items():
        hooks.setdefault(event, []).append(group)
    if not hooks:
        obj.pop("hooks", None)
    return fresh


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source(name):
    return (SOURCE / ("template" if name in AGENT_FILES else "") / name).read_bytes()


def existing(name):
    path = inside(name)
    if path.is_symlink():
        raise ValueError(f"Linked file: {name}")
    return path.read_bytes() if path.exists() else None


class Changes:
    """Prepare every destination before opening a batch, including dry runs."""

    def __init__(self):
        self.files = {}
        self.moves = {}
        self.dirs = []
        self.kept = []
        self.messages = []
        self.cleanup = []
        self.protect = None

    def write(self, name, data):
        if name not in undo.SETUP_RECORDS:
            undo.relative(name)
        before = existing(name)
        if data != before:
            self.files[name] = (before, data)

    def preview(self, full=False):
        added = sum(before is None for before, _ in self.files.values())
        changed = len(self.files) - added + len(self.moves)
        untouched = 0
        for folder, dirs, files in os.walk(root()):
            dirs[:] = [d for d in dirs if d not in (".git", ".brainery", ".brainery-removed", "private")
                       and not imports.linked(Path(folder) / d)]
            untouched += sum((Path(folder) / f).relative_to(root()).as_posix() not in self.files
                             and (Path(folder) / f).relative_to(root()).as_posix() not in self.moves
                             for f in files)
        print(f"{added} new files, {changed} changed or moved, {untouched} left alone (visible files).")
        for message in self.messages:
            print(privacy.mask(message))
        if not full:
            print("Use --full for the full list.")
            return
        for name, (before, data) in self.files.items():
            print("Remove" if data is None else "Create" if before is None else "Back up and change", name)
        for name, dest in self.moves.items():
            print("Move", name, "to", dest)
        for name in self.dirs:
            print("Create folder", name)
        for name in self.kept:
            print("Keep existing", privacy.mask(name))

    def commit(self, label):
        if self.protect:
            self.protect()
        if not (self.files or self.moves or self.dirs):
            print("Nothing to change.")
            return
        batch = undo.Batch(label)
        try:
            with undo.writer() as batch.log:
                for name in self.dirs:
                    inside(name).mkdir(parents=True, exist_ok=True)
                for name, (before, data) in self.files.items():
                    path = inside(name)
                    if existing(name) != before:
                        raise ValueError(f"{name} changed during setup. Try again.")
                    backup = undo.snapshot(batch.id, path) if before is not None else None
                    if data is None:
                        path.unlink()
                    else:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        temp = path.with_name("." + uuid4().hex + ".tmp")
                        try:
                            temp.write_bytes(data)
                            os.replace(temp, path)
                        finally:
                            temp.unlink(missing_ok=True)
                    batch._step("new" if before is None else "edit", path=name, backup=backup,
                                result=digest(data) if data is not None else None)
                for name, dest in self.moves.items():
                    batch.move(name, dest)
        except Exception:
            undo.undo(batch.id)
            raise
        for name in sorted(self.cleanup, key=lambda x: x.count("/"), reverse=True):
            try:
                inside(name).rmdir()
            except OSError:
                pass
        print("Undo batch", batch.id)
        return batch.id


def prepare(action, answers=None, light=False):
    from brainery.maintenance import plan
    return plan(action, answers, light)


def stdin_json():
    return json.loads(sys.stdin.read().lstrip("\ufeff"))


def ask(prompt):
    answer = input(prompt + " ").strip()
    if answer.lower() in ("stop", "cancel"):
        raise SystemExit("Stopped.")
    return "" if answer.casefold() in ("ok", "skip", "later", "i don't know") else answer


def folder(text):
    """Git Bash leaves /c/Users/... as it is when the path holds an apostrophe. Windows would read C:\\c\\Users."""
    if os.name == "nt" and re.match(r"/[A-Za-z](/|$)", text):
        text = text[1] + ":" + (text[2:] or "/")
    return Path(text)


def valid_day(value):
    try:
        return date.fromisoformat(value).isoformat() == value
    except (TypeError, ValueError):
        return False


def interview():
    result = {}
    print("Use a nickname if you like. Omit secrets and sensitive personal details.")
    for key, question, options in QUESTIONS:
        print(question)
        for i, option in enumerate(options, 1):
            print(i, option)
        value = ask("Enter for the first option, or type an answer.")
        if key == "sources":
            choices = imports.choose(value, len(options)) if value.lower() != "not now" else []
            result[key] = [] if 0 in choices and value != "all" else [
                ("claude", "chatgpt", "notes")[i - 1] for i in choices if i]
            continue
        if value.isdigit() and int(value) in range(1, len(options) + 1):
            value = options[int(value) - 1]
        if value == "I will type it":
            value = ask("One line:")
        if key in ("action", "use") and value and value not in options:
            raise ValueError("Choose one of the listed options.")
        if key == "topic" and value and value != "Skip":
            if privacy.sensitive(value) or "@" in value:
                raise ValueError("Omit sensitive details. Nothing saved.")
            if ask(f"Save exactly this line? {value} [y/N]").lower() not in ("yes", "y"):
                value = ""
            if value:
                due = ask("Does it have a date? Type YYYY-MM-DD, or Enter for none.")
                result["due"] = due if valid_day(due) else ""
                if due and not result["due"]:
                    print("No date saved. Write it like 2027-03-05.")
        result[key] = value or options[0]
    return result


def retain(days, yes):
    if not yes:
        raise ValueError("Changing user settings requires a separate --yes.")
    path = imports.config() / "settings.json"
    obj = read_json(path)
    record = inside(".brainery/retention.json")
    key = "cleanupPeriodDays"
    if days == "restore":
        saved = read_json(record)
        if saved.get("path") != str(path) or obj.get(key) != saved.get("set"):
            raise ValueError("Retention was not changed here or has since changed. Left alone.")
        if saved["old"] is None:
            obj.pop(key, None)
        else:
            obj[key] = saved["old"]
    else:
        days = int(days)
        if days <= obj.get(key, 30) or record.exists():
            raise ValueError("Choose a longer period or restore the previous setting first.")
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_bytes(encode(dict(path=str(path), old=obj.get(key), set=days)))
        obj[key] = days
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + uuid4().hex + ".tmp")
    try:
        temp.write_bytes(encode(obj))
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    if days == "restore":
        record.unlink()
    print("Updated only the chat retention setting.")


def save_items(items, selection):
    if not isinstance(items, list) or len(items) > 15 or any(
            not isinstance(s, str) or not re.match(r"^\[[^\n]+\s\| (?:\d{4}-\d\d-\d\d|unknown)\s\| (you said this|your note|my guess)\] .+", s)
            for s in items):
        raise ValueError("Provide at most 15 labelled preview lines.")
    indexes = ([i for i, s in enumerate(items) if "| you said this]" in s.split("] ", 1)[0] + "]"]
               if selection == "said" else imports.choose(selection, len(items)))
    if not indexes:
        print("Nothing saved.")
        return
    name = f"knowledge/imported/{date.today()}.md"
    old = existing(name) or b"# Imported\nParent: [Knowledge](../index.md)\n"
    lines = ["", "## from old material, not checked", ""]
    for i in indexes:
        lines.append("> " + privacy.plain(" ".join(items[i].splitlines())))
    changes = Changes()
    changes.write(name, old + ("\n".join(lines) + "\n").encode())
    index = "knowledge/index.md"
    link = f"- [Imported {date.today()}](imported/{date.today()}.md)\n".encode()
    text = existing(index) or b"# Knowledge\n"
    if link not in text:
        changes.write(index, text + b"\n" + link)
    from brainery.maintenance import repository
    repository(changes)
    changes.commit("import")


def material(source, path=None, action="review", selection="", cap=imports.CAP, encoding="utf-8-sig"):
    print("What I read goes to the AI provider.")
    if source == "claude":
        print("Terminal chats normally expire after 30 days. Desktop chats are kept separately.")
    if action == "review":
        if source != "claude" and not path:
            path = ask("Source path (Enter to skip):")
            if not path:
                return
        if ask("Count this material? [y/N]").lower() not in ("yes", "y"):
            return
    groups = imports.scan(source, path, encoding)
    print(groups.unsupported, "unsupported files,", sum(g.omitted for g in groups), "characters omitted.")
    if action != "extract":
        print(sum(g.hidden for g in groups), "possible secrets hidden,", groups.private,
              "private folders skipped,", groups.helpers, "helper entries skipped.")
        if action == "count":
            print(len(groups), "groups,", sum(g.count for g in groups), "chats or files,",
                  sum(g.unknown + g.skipped for g in groups), "other records skipped,",
                  len(groups.unreadable), "unreadable files skipped.")
            return
        for name in groups.unreadable:
            print("NOTE Skipped unreadable file", name)
        for i, group in enumerate(groups, 1):
            print(i, group.summary())
    if action == "scan" or not groups:
        if not groups:
            print("No supported files. Check the source and format.")
        return
    if action == "review":
        selection = ask("Which numbers should I read? [none]")
    rows, omitted = imports.extract(groups, selection, cap)
    chosen = imports.choose(selection, len(groups))
    print(omitted, "items shortened or left out by the cap.",
          sum(groups[i].unknown for i in chosen), "unknown lines,",
          sum(groups[i].skipped for i in chosen), "non-user records skipped.")
    for i in chosen:
        if not any(row.startswith(f"[{i+1}. ") for row in rows):
            print("No room for group", i+1)
    if action == "extract":
        for row in rows:
            print(row)
        return
    for start in range(0, len(rows), 5):
        items = [" ".join(row.splitlines())[:500] for row in rows[start:start + 5]]
        for i, item in enumerate(items, 1):
            print(i, item)
        print("Leave out commands and sensitive details. Notes are guesses.")
        choice = ask("Which should I keep? [said/all/numbers/none, default none]")
        if not choice or choice.lower() == "none":
            print("Nothing saved from this page.")
            return
        save_items(items, choice)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=["detect", "plan", "apply", "doctor", "import",
                                                       "update", "remove", "retention", "repair"])
    parser.add_argument("action_arg", nargs="?")
    parser.add_argument("--target", type=folder, default=Path.cwd())
    parser.add_argument("--answers-json", choices=["-"])
    parser.add_argument("--due", default="", help="date of the topic, YYYY-MM-DD")
    parser.add_argument("--build-index", action="store_true")
    parser.add_argument("--share-notes", action="store_true")
    parser.add_argument("--light", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true")
    for key, _, options in QUESTIONS[:-1]:
        parser.add_argument("--" + key, default=options[0],
                            choices=options if key in ("use", "action") else None)
    parser.add_argument("--source", choices=["claude", "chatgpt", "notes"], default="claude")
    parser.add_argument("--path", type=folder)
    parser.add_argument("--select", default="")
    parser.add_argument("--encoding", choices=["utf-8-sig", "cp1254"], default="utf-8-sig")
    parser.add_argument("--cap", type=int, default=imports.CAP)
    args = parser.parse_args(argv)
    os.environ["BRAINERY_ROOT"] = str(args.target.resolve())
    action = args.command
    check_path()
    if action == "repair":
        from brainery.maintenance import repair
        repair(args.yes and not args.dry_run)
        return
    if action == "import":
        if args.action_arg == "save":
            if not args.yes:
                raise ValueError("Saving requires a second yes.")
            save_items(stdin_json(), args.select)
        elif args.action_arg in ("count", "scan", "extract", "review"):
            material(args.source, args.path, args.action_arg, args.select, args.cap, args.encoding)
        else:
            parser.error("Choose import count, scan, extract, review or save.")
        return
    if action == "retention":
        return retain(args.action_arg or "", args.yes)
    if action == "doctor":
        from brainery.check import doctor
        ok, message = doctor()
        print("OK" if ok else "FAIL", privacy.mask(message))
        return int(not ok)
    if action == "detect":
        detect(args.light)
        if not args.light:
            settings(inside(SHARED))
            settings(inside(LOCAL))
        return
    if action is None and not args.light and not args.answers_json:
        try:
            for name in (SHARED, LOCAL):
                settings(inside(name))
        except ValueError as error:
            if not isinstance(error.__cause__, json.JSONDecodeError):
                raise
            from brainery.maintenance import repair
            repair(False)
            if ask("Keep a copy, repair and continue? [y/N]").lower() not in ("yes", "y"):
                print("Nothing was changed.")
                return
            repair(True)
    answers = vars(args) if action or args.answers_json else interview()
    if args.answers_json:
        supplied = stdin_json()
        if not isinstance(supplied, dict) or set(supplied) - {k for k, _, _ in QUESTIONS[:-1]} - {"due"}:
            raise ValueError("Use only the documented answer fields.")
        answers.update(supplied)
    if action is None and args.answers_json:
        action = "plan"
    if action is None:
        while True:
            changes = prepare("apply", answers, args.light)
            changes.preview(args.full)
            choice = ask("This is what I will create and change. Go ahead? [Yes/Change something/Cancel/List]")
            if choice.lower() in ("", "yes", "y", "1"):
                break
            if choice.lower() == "list":
                changes.preview(True)
                continue
            if choice.lower() not in ("2", "change something", "change"):
                print("Nothing was changed.")
                return
            answers = interview()
        action = "apply"
    else:
        changes = prepare("apply" if action == "plan" else action, answers, args.light)
        changes.preview(args.full)
        if action == "plan" or args.dry_run:
            return
        if action in ("remove", "update") and not args.yes and ask("Go ahead? [y/N]").lower() not in ("yes", "y"):
            print("Nothing was changed.")
            return
    batch_id = changes.commit(action)
    if action == "remove" and batch_id:
        from brainery.maintenance import restore_help
        restore_help(changes, batch_id)
    if action == "apply":
        if args.build_index and not args.light:
            from brainery.ask import main as index
            index(["--refresh"])
        print("Notes ready. Run full setup later to add the engine." if args.light else PROOF)
        for source_name in ([] if args.light else answers.get("sources", [])):
            material(source_name)
    if action == "remove" and inside(".brainery/retention.json").exists():
        print("To restore previous chat retention separately, run retention restore --yes from the release.")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stdin, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError, EOFError, KeyError, TypeError) as error:
        sys.exit("Brainery stopped: " + privacy.mask(str(error)))

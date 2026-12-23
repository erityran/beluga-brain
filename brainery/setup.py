"""Install or maintain a Brainery folder with a standard-library Python."""

import argparse
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
from contextlib import closing
from datetime import date
from pathlib import Path
from uuid import uuid4

SOURCE = Path(__file__).resolve().parent.parent
if __package__ in (None, ""):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(SOURCE))

from brainery import imports, inside, root, undo
from brainery.triggers import CASES

MANIFEST = ".brainery/manifest.json"
CHECK = ".brainery/check.json"
LOCAL = ".claude/settings.local.json"
SHARED = ".claude/settings.json"
AGENT_FILES = (".claude/agents/lean.md", ".claude/skills/brainery/SKILL.md")
PACKAGE = """
__init__.py ask.py undo.py setup.py check.py imports.py triggers.py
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
         "Personal projects": "personal-projects"}
QUESTIONS = [
    ("language", "Which language should I use with you and in your notes?",
     ["The one you are writing in", "English"]),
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


def detect():
    if sys.version_info < (3, 9):
        raise ValueError("Use Python 3.9 or newer.")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
    print("Python", sys.version.split()[0], "with SQLite FTS5:", sys.executable)
    print("Folder:", root())
    if any(x in str(root()).lower() for x in ("onedrive", "icloud", "mobile documents")):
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
        ("PostToolUse", "Write", ["parent"]),
    ):
        group = {"hooks": [{"type": "command", "command": sys.executable,
                            "args": [script, handler, "--brainery"]} for handler in handlers]}
        if matcher:
            group["matcher"] = matcher
        yield event, group


def configure(obj, old, remove):
    hooks = obj.setdefault("hooks", {})
    for event, group in old.items():
        groups = hooks.get(event, [])
        for g in groups[:]:
            kept = [h for h in g["hooks"] if h not in group["hooks"]]
            if len(kept) != len(g["hooks"]):
                g["hooks"] = kept
                if not kept:
                    groups.remove(g)
        if not groups:
            hooks.pop(event, None)
    if not remove:
        for event, group in commands():
            hooks.setdefault(event, []).append(group)
    if not hooks:
        obj.pop("hooks", None)


def marked(old, content, remove=False):
    begin, end = b"<!-- brainery:begin -->", b"<!-- brainery:end -->"
    if begin in old or end in old:
        if old.count(begin) != 1 or old.count(end) != 1 or old.index(begin) > old.index(end):
            raise ValueError("Repair mismatched Brainery markers before continuing.")
        if not remove:
            return old
        head, rest = old.split(begin)
        tail = rest.split(end)[1]
        return head.removesuffix(b"\n") + tail.removeprefix(b"\n")
    if remove:
        return old
    return old + (b"\n" if old else b"") + begin + b"\n" + content.strip() + b"\n" + end + b"\n"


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

    def write(self, name, data):
        if name not in undo.SETUP_RECORDS:
            undo.relative(name)
        before = existing(name)
        if data != before:
            self.files[name] = (before, data)

    def preview(self):
        for name, (before, data) in self.files.items():
            print("Remove" if data is None else "Create" if before is None else "Back up and change", name)
        for name, dest in self.moves.items():
            print("Move", name, "to", dest)
        for name in self.dirs:
            print("Create folder", name)
        for name in self.kept:
            print("Keep existing", name)

    def commit(self, label):
        if not (self.files or self.moves or self.dirs):
            print("Nothing to change.")
            return
        batch = undo.Batch(label)
        try:
            for name in self.dirs:
                inside(name).mkdir(parents=True, exist_ok=True)
            for name, (before, data) in self.files.items():
                path = inside(name)
                if existing(name) != before:
                    raise ValueError(f"{name} changed during setup. Try again.")
                if name in undo.SETUP_RECORDS:
                    batch.setup_record(name)
                elif before is not None:
                    batch.edit(name)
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
                    if before is None and name not in undo.SETUP_RECORDS:
                        batch.new(name)
            for name, dest in self.moves.items():
                batch.move(name, dest)
        except Exception:
            undo.undo(batch.id)
            raise
        print("Undo batch", batch.id)
        return batch.id


def starters(changes, answers):
    area = AREAS[answers["use"]]
    topic = answers["topic"]
    for key, value in answers.items():
        if key != "sources" and (not value.strip() or len(value.splitlines()) > 1 or len(value) > 240 or
                                 re.search(r"(?i)@|\d{7}|password\s*[:=]|api[-_ ]?key\s*[:=]", value)):
            raise ValueError("Omit sensitive or multiline answers. Nothing was saved.")
    for name in STARTERS:
        text = (SOURCE / "template" / name).read_text(encoding="utf-8")
        if name == "brain/Core.md":
            text = "# Core\n\nLanguage: {language}\nName: {name}\nAnswers: {answers}\n".format(**answers)
        elif name == "brain/Rules.md" and answers["action"] == QUESTIONS[4][2][1]:
            text = "When a job is clear, show me the plan first. B1 always applies.\n" + text.partition("\n")[2]
        elif name in ("knowledge/index.md", "knowledge/general.md", "brain/Threads/general.md"):
            name = name.replace("general.md", area + ".md")
            text = text.replace("General", area.replace("-", " ").title()).replace("general", area)
            text = text.replace("personal-projects topics", "personal projects")
            if name.startswith("brain/") and topic != "Skip":
                text += f"\n- **{topic}** Open. What remains? [Topic](../../knowledge/{area}.md)\n"
        if existing(name) is None:
            changes.write(name, text.encode())
        else:
            changes.kept.append(name)
    private = "knowledge/private"
    if inside(private).exists() and not inside(private).is_dir():
        raise ValueError("The private folder path is occupied by a file.")
    if not inside(private).exists():
        changes.dirs.append(private)
    for name, lines in (("knowledge/.gitignore", ["/private/"]),
                        (".gitignore", [".brainery/", ".brainery-removed/", ".claude/settings.local.json"])):
        old = existing(name) or b""
        extra = [line.encode() for line in lines if line.encode() not in old.splitlines()]
        if extra:
            changes.write(name, old + (b"\n" if old and not old.endswith(b"\n") else b"") +
                          b"\n".join(extra) + b"\n")


def prepare(action, answers=None):
    changes = Changes()
    settings(inside(SHARED))
    local = settings(inside(LOCAL))
    manifest = read_json(inside(MANIFEST))
    if action != "apply" and not manifest:
        raise ValueError("No installation found. Check the folder or run setup first.")
    hashes = manifest.get("files", {}).copy()
    remove = action == "remove"
    if action != "update":
        previous = manifest.get("hooks", {})
        for event, group in previous.items():
            for hook in group["hooks"]:
                args = hook.get("args", [])
                if (len(args) != 3 or args[-1] != "--brainery" or
                        Path(args[0]).parts[-3:] != ("brainery", "hooks", "run.py")):
                    raise ValueError("Unrecognized hook in the installation record.")
        configure(local, previous, remove)
        if not remove or existing(LOCAL) is not None:
            changes.write(LOCAL, encode(local))
        for name in ("CLAUDE.md", "AGENTS.md"):
            old = existing(name) or b""
            content = b"" if remove else (SOURCE / "template" / name).read_bytes()
            if name == "CLAUDE.md" and b"@AGENTS.md" in old and not remove:
                continue
            if not remove or old:
                changes.write(name, marked(old, content, remove))
    if action == "apply":
        starters(changes, answers)
    for name in MANAGED:
        old = existing(name)
        if remove:
            if old is not None and digest(old) == hashes.get(name):
                dest = f".brainery-removed/{date.today()}/{name}"
                if inside(dest).exists():
                    dest += "." + uuid4().hex[:8]
                undo.relative(dest)
                changes.moves[name] = dest
            elif old is not None:
                changes.kept.append(name)
            continue
        data = source(name)
        if old is not None and old != data and digest(old) != hashes.get(name):
            changes.kept.append(name)
            candidate = name + ".new"
            if existing(candidate) not in (None, data):
                raise ValueError(f"Keep or rename your existing {candidate} before updating.")
            changes.write(candidate, data)
            continue
        changes.write(name, data)
        hashes[name] = digest(data)
    if remove:
        changes.write(CHECK, None)
        changes.write(MANIFEST, None)
    else:
        if action == "apply":
            words = "amber brook cedar cloud coral dawn fern frost glow lake moon moss oak rain reed sky star tide".split()
            word = " ".join(secrets.SystemRandom().sample(words, 2))
            changes.write(CHECK, encode({"word": word}))
            manifest.update(root=str(root()), hooks=dict(commands()), generation=uuid4().hex)
        manifest.update(files=hashes, version=source("brainery/VERSION").decode().strip())
        changes.write(MANIFEST, encode(manifest))
    return changes


def ask(prompt):
    answer = input(prompt + " ").strip()
    if answer.lower() in ("stop", "cancel"):
        raise SystemExit("Stopped.")
    return answer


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
            not isinstance(s, str) or not re.match(r"^\[[^\n]+\s\| (?:\d{4}-\d\d-\d\d|unknown)\s\| (you said this|my guess)\] .+", s)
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
        lines.append("> " + imports.mask(" ".join(items[i].splitlines())))
    changes = Changes()
    changes.write(name, old + ("\n".join(lines) + "\n").encode())
    index = "knowledge/index.md"
    link = f"- [Imported {date.today()}](imported/{date.today()}.md)\n".encode()
    text = existing(index) or b"# Knowledge\n"
    if link not in text:
        changes.write(index, text + b"\n" + link)
    changes.commit("import")


def material(source, path=None, action="review", selection="", cap=imports.CAP):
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
    groups = imports.scan(source, path)
    if action != "extract":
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
    if action == "extract":
        for row in rows:
            print(row)
        return
    items = [" ".join(row.splitlines())[:500] for row in rows[:15]]
    if items:
        for i, item in enumerate(items, 1):
            print(i, item)
        print(len(rows) - len(items), "additional items omitted. Check the excerpts for sensitive data.")
        save_items(items, ask("Which should I keep? [said/all/none/numbers]") or "said")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=["detect", "plan", "apply", "doctor", "import",
                                                       "update", "remove", "retention"])
    parser.add_argument("action_arg", nargs="?")
    parser.add_argument("--target", type=Path, default=Path.cwd())
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true")
    for key, _, options in QUESTIONS[:-1]:
        parser.add_argument("--" + key, default=options[0],
                            choices=options if key in ("use", "action") else None)
    parser.add_argument("--source", choices=["claude", "chatgpt", "notes"], default="claude")
    parser.add_argument("--path", type=Path)
    parser.add_argument("--select", default="")
    parser.add_argument("--cap", type=int, default=imports.CAP)
    args = parser.parse_args(argv)
    os.environ["BRAINERY_ROOT"] = str(args.target.resolve())
    action = args.command
    if action == "import":
        if args.action_arg == "save":
            if not args.yes:
                raise ValueError("Saving requires a second yes.")
            save_items(json.load(sys.stdin), args.select)
        elif args.action_arg in ("scan", "extract", "review"):
            material(args.source, args.path, args.action_arg, args.select, args.cap)
        else:
            parser.error("Choose import scan, extract, review or save.")
        return
    if action == "retention":
        return retain(args.action_arg or "", args.yes)
    if action == "doctor":
        from brainery.check import doctor
        ok, message = doctor()
        print("OK" if ok else "FAIL", message)
        return int(not ok)
    detect()
    if action == "detect":
        settings(inside(SHARED))
        settings(inside(LOCAL))
        return
    answers = vars(args) if action else interview()
    if action is None:
        while True:
            changes = prepare("apply", answers)
            changes.preview()
            choice = ask("This is what I will create and change. Go ahead? [Yes/Change something/Cancel]")
            if choice.lower() in ("", "yes", "y", "1"):
                break
            if choice.lower() not in ("2", "change something", "change"):
                return
            answers = interview()
        action = "apply"
    else:
        changes = prepare("apply" if action == "plan" else action,
                          {k: answers[k] for k, _, _ in QUESTIONS[:-1]})
        changes.preview()
        if action == "plan" or args.dry_run:
            return
        if action in ("remove", "update") and not args.yes and ask("Go ahead? [y/N]").lower() not in ("yes", "y"):
            return
    changes.commit(action)
    if action == "apply":
        print(PROOF)
        for source_name in answers.get("sources", []):
            material(source_name)
    if action == "remove" and inside(".brainery/retention.json").exists():
        print("To restore previous chat retention separately, run retention restore --yes from the release.")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stdin, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, sqlite3.Error, EOFError, KeyError, TypeError) as error:
        sys.exit(f"Brainery stopped: {error}")

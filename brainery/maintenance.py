"""Plan reversible changes. Only the commit step writes to the destination."""

import base64
import json
import os
import re
import secrets
import shlex
import sqlite3
import sys
import subprocess
from contextlib import closing
from datetime import date
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from brainery import inside, root, privacy, undo
from brainery import setup as api

INDEX = "knowledge/index.md"
BEGIN = b"<!-- brainery:begin -->"
END = b"<!-- brainery:end -->"
IGNORE = {"knowledge/.gitignore": ["/private/"],
          ".gitignore": [".brainery/", ".brainery-removed/", ".claude/settings.local.json",
                         "__pycache__/", "*.py[cod]"]}
TURKISH = {"study": "Ders", "work": "İş", "personal-projects": "Kişisel projeler",
           "home": "Ev", "general": "Genel"}


def repair(yes):
    """Offer a single local punctuation edit, never guess a missing value."""
    changes = api.Changes()
    for name in (api.SHARED, api.LOCAL):
        old = api.existing(name)
        if old is None:
            continue
        try:
            api.settings(inside(name))
            continue
        except ValueError as error:
            exc = error.__cause__
            if not isinstance(exc, json.JSONDecodeError):
                raise
            print(error)
        raw = exc.doc
        pos = exc.pos
        prev = len(raw[:pos].rstrip()) - 1
        options = [(pos, pos, c) for c in (",", ":", "}", "]", '"')]
        if prev >= 0 and raw[prev] == ",":
            options.insert(0, (prev, prev + 1, ""))
        if raw[pos:pos+1] in (",", "}", "]"):
            options.append((pos, pos + 1, ""))
        for start, end, addition in options:
            candidate = raw[:start] + addition + raw[end:]
            try:
                obj = json.loads(candidate)
            except ValueError:
                continue
            if isinstance(obj, dict):
                break
        else:
            raise ValueError("No safe one-character fix. Offer a known good copy or review a small diff together.")
        backup = name + ".broken"
        if api.existing(backup) is not None:
            raise ValueError(f"Keep the existing {backup} safe before repair.")
        print("Insert" if addition else "Remove", repr(addition or raw[start]),
              "at character", start + 1, "and keep the original in", backup)
        changes.write(backup, old)
        changes.write(name, (b"\xef\xbb\xbf" if old.startswith(b"\xef\xbb\xbf") else b"") + candidate.encode())
    if yes:
        repository(changes)
        changes.commit("repair")
    elif changes.files:
        print("Run repair --yes to accept.")


def validate(answers):
    for key, _, choices in api.QUESTIONS[:-1]:
        value = answers[key]
        if (not isinstance(value, str) or not value.strip() or len(value.splitlines()) != 1
                or len(value) > 240 or "@" in value or privacy.sensitive(value)):
            raise ValueError(f"Omit sensitive or multiline answers ({key}). Nothing was saved.")
        if key in ("action", "use") and value not in choices:
            raise ValueError(f"Choose a listed {key}.")
    if answers.get("due") and not api.valid_day(answers["due"]):
        raise ValueError("Write the date as YYYY-MM-DD. Nothing was saved.")


def folder_map():
    from brainery.ask import SKIP
    if not root().is_dir():
        return []
    lines = []
    for p in sorted(root().iterdir()):
        if (p.name.startswith(".") or p.name.lower() in SKIP | {"brainery", "brain", "knowledge",
                "projects", "archive", "sources", "agents.md", "claude.md"} or api.imports.linked(p)
                or privacy.sensitive(p.name) or any(c in p.name for c in "[]\r\n")):
            continue
        if p.is_dir() or p.suffix.lower() == ".md":
            lines.append(f"- [{p.name}](../{quote(p.name)})")
        if len(lines) == 12:
            break
    return lines


def remember_original(record, name, before, after, extra=b""):
    saved = record.setdefault("originals", {})
    if name not in saved:
        saved[name] = {"bytes": None if before is None else base64.b64encode(before).decode(),
                       "extra": extra.decode()}
    if name == api.LOCAL and saved[name].get("written") and api.digest(before or b"") != saved[name]["written"]:
        saved[name]["changed"] = True
    saved[name]["written"] = api.digest(after)


def unmerge(changes, record, name, fallback):
    old = api.existing(name)
    if old is None:
        return
    info = record.get("originals", {}).get(name, {})
    if not info:
        return
    if api.digest(old) == info.get("written") and not info.get("changed"):
        fallback = base64.b64decode(info["bytes"]) if info["bytes"] is not None else None
    elif name in IGNORE and info.get("extra"):
        fallback = old.replace(info["extra"].encode(), b"", 1)
    if not fallback and info.get("bytes") is None and not info.get("changed"):
        fallback = None
    changes.write(name, fallback)


def starters(changes, answers, record):
    validate(answers)
    area = api.AREAS[answers["use"]]
    topic = answers["topic"]
    tr = answers["language"].casefold() in {"tr", "turkish", "türkçe"}
    title = area.replace("-", " ").title()
    if tr:
        answers = answers.copy()
        answers["answers"] = {"Short, in plain words": "Kısa ve sade", "Detailed, with reasons":
                              "Ayrıntılı, gerekçeleriyle", "Technical": "Teknik"}.get(answers["answers"], answers["answers"])
    translated = TURKISH[area]
    created = record.setdefault("starters", {})
    not_applied = []
    for template in api.STARTERS:
        if template == INDEX or (record.get("light") and template == "knowledge/setup-check.md"):
            continue
        name = template.replace("/general.md", "/" + area + ".md")
        text = (api.SOURCE / "template" / template).read_text(encoding="utf-8")
        fields = {}
        if name == "brain/Core.md":
            fields = {k: answers[k] for k in ("language", "name", "answers")}
            text = "# Core\n\nLanguage: {language}\nName: {name}\nAnswers: {answers}\n".format(**answers)
        elif name == "brain/Rules.md":
            if answers["action"] == api.QUESTIONS[4][2][1]:
                text = "When a job is clear, show me the plan first. B1 always applies.\n" + text.partition("\n")[2]
            fields = {"action": text.splitlines()[0]}
        elif name == "brain/Journal.md" and answers.get("due") and topic != "Skip":
            # A date that lives only in the topic never became a reminder.
            fields = {"due": answers["due"]}
            text += f"\n{answers['due']} {topic} [{'Konu' if tr else 'Topic'}](../knowledge/{area}.md)\n"
        elif template.endswith("/general.md"):
            text = text.replace("General", translated if tr else title)
            phrase = "personal projects" if area == "personal-projects" else area + " topics"
            text = text.replace("general topics, genel konular", phrase + ", " +
                                ("kişisel projeler" if area == "personal-projects" else
                                 translated.replace("İ", "i").lower() + " konuları"))
            if name.startswith("brain/") and topic != "Skip":
                fields = {"topic": topic}
                status = "Açık. Sırada ne var? [Konu]" if tr else "Open. What comes next? [Topic]"
                text += f"\n- **{topic}** {status}(../../knowledge/{area}.md)\n"
        if tr:
            for en, local in (("Core", "Temel bilgiler"), ("Journal", "Günlük"), ("Threads", "Konular"),
                              ("Backlog", "Bekleyenler"), ("Personal rules", "Kişisel kurallar"),
                              ("Open problems", "Açık sorunlar"), ("Decisions", "Kararlar"),
                              ("Raw", "Özgün kaynaklar"), ("Clean", "Okunabilir kopyalar"),
                              ("Projects", "Projeler"), ("Archive", "Arşiv"), ("Search check", "Arama denetimi"),
                              ("Your own rules", "Kendi kuralların")):
                text = text.replace("# " + en + "\n", "# " + local + "\n")
        old = api.existing(name)
        if old is None:
            changes.write(name, text.encode())
            created[name] = api.digest(text.encode())
            changes.messages.extend(f"Remember {k}: {v}" for k, v in fields.items())
        else:
            changes.kept.append(name)
            if name == "brain/Threads.md" and name not in created and (BEGIN in old or END in old):
                changes.messages.append(f"Foreign markers in {name}. Leave this file alone.")
            for k, v in fields.items():
                if v.encode() not in old:
                    not_applied.append(f"{k} ({v})")
    if not_applied:
        changes.messages.append("Not applied because your files already exist: " + ", ".join(not_applied)
                                + ". Would you like to add any of these separately?")
    areas = record.setdefault("areas", [])
    if area not in areas:
        areas.append(area)
    index = (api.SOURCE / "template" / INDEX).read_text(encoding="utf-8")
    if record.get("light"):
        index = index.replace("- [Search check](setup-check.md)\n", "")
    links = "\n".join(f"- [{TURKISH[a] if tr else a.replace('-', ' ').title()}]({a}.md)" for a in areas)
    index = index.replace("- [General](general.md)", links)
    if tr:
        index = index.replace("# Knowledge", "# Bilgi").replace("## What goes where", "## Neyi nereye yazmalı")
    mapping = folder_map()
    if mapping:
        index += "\n## " + ("Klasörler" if tr else "Already here") + "\n\n" + "\n".join(mapping) + "\n"
        changes.messages.append(f"Map {len(mapping)} existing folders or notes in the index.")
    block(changes, record, INDEX, index.encode(), False)
    if INDEX in changes.files and (INDEX in created or changes.files[INDEX][0] is None):
        created[INDEX] = api.digest(changes.files[INDEX][1])
    if not inside("knowledge/private").is_dir():
        if inside("knowledge/private").exists():
            raise ValueError("The private folder path is occupied by a file.")
        changes.dirs.append("knowledge/private")
    if changes.protect:
        return
    for name, lines in IGNORE.items():
        before = api.existing(name)
        old = before or b""
        extra = [line.encode() for line in lines if line.encode() not in old.splitlines()]
        if extra:
            suffix = (b"\n" if old and not old.endswith(b"\n") else b"") + b"\n".join(extra) + b"\n"
            remember_original(record, name, before, old + suffix, suffix)
            changes.write(name, old + suffix)


def candidate(changes, record, name, data):
    pending = record.setdefault("pending", {})
    path = name + ".new"
    old = api.existing(path)
    if old == data and path not in pending:
        return
    if old is not None and api.digest(old) != pending.get(path) and old != data:
        path += "." + api.digest(data)[:8]
        if api.existing(path) not in (None, data):
            changes.messages.append("Keep your edited suggestions for " + name + ". Compare the release manually.")
            return
    changes.write(path, data)
    pending[path] = api.digest(data)
    changes.messages.append("Review " + path + ". Your edits stay in place.")


def block(changes, record, name, content, remove):
    before = api.existing(name)
    old = before or b""
    blocks = record.setdefault("blocks", {})
    from brainery import markers
    pair = markers(old)
    last = blocks.get(name)
    if BEGIN in old or END in old:
        if not pair or not last:
            changes.messages.append(f"Foreign markers in {name}. Leave this file alone.")
            changes.kept.append(name)
            return
        head, body, tail = pair
        current = api.digest(body.strip().replace(b"\r\n", b"\n"))
        if current != last:
            changes.messages.append(f"Edited block in {name}. Keep your changes.")
            if not remove and api.digest(content.strip()) != last:
                candidate(changes, record, name, head + BEGIN + b"\n" + content.strip() + b"\n" + END + tail)
            return
        if remove:
            data = head.removesuffix(b"\n") + (tail[2:] if tail.startswith(b"\r\n") else tail.removeprefix(b"\n"))
            changes.write(name, data if data or name in record.get("empty", []) else None)
            return
    elif remove or (name == "CLAUDE.md" and b"@AGENTS.md" in old):
        return
    else:
        if before == b"" and name not in record.setdefault("empty", []):
            record["empty"].append(name)
        head, tail = old + (b"\n" if old else b""), b"\n"
    if name == INDEX and name not in record.get("starters", {}) and re.search(rb"(?m)^# (Knowledge|Bilgi)\s*$", head):
        content = b"- [Search check](setup-check.md)" if not record["light"] and b"(setup-check.md)" not in head else b""
        if not content:
            return
    updated = head + BEGIN + b"\n" + content.strip() + b"\n" + END + tail
    if not markers(updated):
        changes.messages.append(f"Unclosed code fence in {name}. Leave it alone.")
        return
    changes.write(name, updated)
    blocks[name] = api.digest(content.strip().replace(b"\r\n", b"\n"))


def instructions(changes, record, remove, light):
    for name in ("CLAUDE.md", "AGENTS.md"):
        content = b"" if remove else (api.SOURCE / "template" / name).read_bytes()
        if name == "AGENTS.md" and light and not remove:
            content = content.split(b"## Engine")[0] + b"\nNotes only. Read and edit by hand. Ask to add the engine later.\n"
        block(changes, record, name, content, remove)


def configure(changes, record, remove):
    if not remove:
        api.settings(inside(api.SHARED))
    before = api.existing(api.LOCAL)
    local = api.settings(inside(api.LOCAL))
    previous = record.get("hooks", {})
    for group in previous.values():
        for hook in group["hooks"]:
            args = hook.get("args", [])
            if (len(args) != 3 or args[-1] != "--brainery" or
                    Path(args[0]).parts[-3:] != ("brainery", "hooks", "run.py")):
                raise ValueError("Unrecognized hook in the installation record.")
    hooks = api.configure(local, previous, remove)
    data = api.encode(local)
    if remove:
        unmerge(changes, record, api.LOCAL, data if local else None)
    else:
        remember_original(record, api.LOCAL, before, data)
        changes.write(api.LOCAL, data)
        if hooks != previous or before != data or not record.get("generation"):
            record["generation"] = uuid4().hex
        record.update(root=str(root()), hooks=hooks)


def engine(changes, record, remove):
    files = record.setdefault("files", {})
    releases = record.setdefault("releases", files.copy())
    for name in api.MANAGED:
        old = api.existing(name)
        actual = api.digest(old) if old is not None else None
        if remove:
            if old is not None and actual == files.get(name):
                dest = f".brainery-removed/{date.today()}/{name}"
                if inside(dest).exists():
                    dest += "." + uuid4().hex[:8]
                changes.moves[name] = dest
            elif old is not None:
                changes.kept.append(name)
            continue
        data = api.source(name)
        new = api.digest(data)
        last = releases.get(name)
        if old is not None and name not in files and last is None and actual == new:
            record.setdefault("preexisting", []).append(name)
        if name in record.get("preexisting", []):
            changes.kept.append(name)
            if new not in (last, actual):
                candidate(changes, record, name, data)
        elif old is not None and actual not in (new, files.get(name), last):
            changes.kept.append(name)
            if last != new:
                candidate(changes, record, name, data)
        else:
            changes.write(name, data)
            files[name] = new
        releases[name] = new
    for path, expected in list(record.get("pending", {}).items()):
        name = path.split(".new")[0]
        if name not in api.MANAGED + ["AGENTS.md", "CLAUDE.md", INDEX]:
            continue
        if remove or (name in releases and api.digest(api.existing(name) or b"") == releases[name]):
            if api.digest(api.existing(path) or b"") == expected:
                changes.write(path, None)
            record["pending"].pop(path)


def cleanup(changes, record):
    for name in IGNORE:
        unmerge(changes, record, name, api.existing(name))
    created = record.get("starters", {})
    # A new index is a personal note after setup. Only detach the map from
    # a pre-existing index. Keep hand-written additions in either case.
    if INDEX not in created:
        block(changes, record, INDEX, b"", True)
    for name in record.get("dirs", []):
        if name in allowed_dirs():
            changes.cleanup.append(name)
    for folder in ("brainery", "brainery/hooks"):
        cache = inside(folder + "/__pycache__")
        if folder not in record.get("dirs", []) or not cache.is_dir() or cache.is_symlink():
            continue
        for path in cache.glob("*.pyc"):
            if folder + "/" + path.name.split(".")[0] + ".py" in api.MANAGED:
                changes.write(path.relative_to(root()).as_posix(), None)
        changes.cleanup.append(folder + "/__pycache__")
    proof = "knowledge/setup-check.md"
    old = api.existing(proof)
    if old is not None and api.digest(old) == created.get(proof):
        changes.write(proof, None)
        index = api.existing(INDEX)
        if index and api.digest(index) == created.get(INDEX):
            changes.write(INDEX, index.replace(b"- [Search check](setup-check.md)\n", b""))
    if not record.get("light") and record.get("proof", True):
        changes.write(api.CHECK, None)
    changes.write(api.MANIFEST, None)
    # Keep a self-contained restore entry point even if installed code was edited.
    recovery = ".brainery-removed/" + uuid4().hex[:8] + "/brainery/"
    for module in ("undo.py", "__init__.py", "privacy.py"):
        changes.write(recovery + module, api.source("brainery/" + module))
    changes.restore = recovery + "undo.py"
    changes.messages.append("Keep personal notes, edited files and private recovery data in .brainery/ and .brainery-removed/.")


def restore_help(changes, batch):
    args = [sys.executable, "-B", str(inside(changes.restore)), "--root", str(root()), "undo", batch]
    command = ("& " + " ".join("'" + a.replace("'", "''") + "'" for a in args)
               if os.name == "nt" else shlex.join(args))
    print("Keep both recovery folders private. Check Git exclusions before sharing.")
    print("Restore with", command)


def allowed_dirs():
    return {p.as_posix() for name in api.MANAGED + api.STARTERS + [api.LOCAL, "knowledge/private/x"]
            for p in Path(name).parents if p.parts}


def migrate(record):
    """0.2 logged ownership and original bytes in its first apply batch."""
    if not str(record.get("version", "")).startswith("0.2."):
        return
    history = undo._read()  # A preview must not create a lock or an empty ledger.
    done = {r["step"] for r in history if r["op"] == "reversed"}
    batch = next((r["batch"] for r in reversed(history) if r.get("path") == api.MANIFEST
                  and r["op"] == "new" and r["step"] not in done), None)
    if not batch:
        return
    initial = {r["path"]: r for r in history if r["batch"] == batch and "path" in r}
    record["dirs"] = sorted({p.as_posix() for name, row in initial.items() if row["op"] == "new"
                             for p in Path(name).parents if p.as_posix() in allowed_dirs()})
    record["blocks"] = {
        "AGENTS.md": "bf36a85af8160a751a366814cd62ece37e52446ebeaa9b72e1fcc1432d54dc02",
        "CLAUDE.md": "918b1c90559355ef78f33fdf3562f2b021ef8bdfd8a5c8415e5decd44934de55",
    }
    for name, row in initial.items():
        if name in api.STARTERS and row["op"] == "new":
            record.setdefault("starters", {})[name] = "legacy"
        if name not in (*IGNORE, api.LOCAL):
            continue
        current = api.existing(name)
        if current is None:
            continue
        original = None
        if row["op"] == "edit":
            backup = row.get("backup", "")
            if not re.fullmatch(r"original-[a-f0-9]{32}\.bak", backup):
                continue
            path = undo.storage(batch) / backup
            if not path.is_file() or path.is_symlink():
                continue
            original = path.read_bytes()
        if name == api.LOCAL:
            local = json.loads((original or b"{}").decode("utf-8-sig"))
            for event, group in record.get("hooks", {}).items():
                local.setdefault("hooks", {}).setdefault(event, []).append(group)
            if current == api.encode(local):
                remember_original(record, name, original, current)
            else:
                # Later changes belong to the person. Strip only our hooks.
                record.setdefault("originals", {})[name] = {"changed": True}
        elif current.startswith(original or b""):
            extra = current[len(original or b""):]
            if all(line.decode("utf-8", "replace") in IGNORE[name] for line in extra.splitlines() if line):
                remember_original(record, name, original, current, extra)
    for name in record.get("files", {}):
        if name not in api.MANAGED:
            continue
        suggestion = name + ".new"
        old = api.existing(suggestion)
        if old is not None and api.digest(old) == record["files"][name]:
            record.setdefault("pending", {})[suggestion] = api.digest(old)


def repository(changes, share=False):
    base = next((p for p in (root(), *root().parents) if (p / ".git").exists()), None)
    if base is None:
        return

    def git(*args, valid=(0,), data=None):
        result = subprocess.run(["git", "-C", str(base), *args], input=data, capture_output=True, timeout=15)
        if result.returncode not in valid:
            raise ValueError("Cannot verify Git privacy. Choose a folder outside this project.")
        return result.stdout

    prefix = root().relative_to(base).as_posix()
    prefix = "" if prefix == "." else prefix + "/"
    exclude = base / os.fsdecode(git("rev-parse", "--git-path", "info/exclude").rstrip())
    if exclude.is_symlink() or exclude.parent.is_symlink() or "\n" in prefix:
        raise ValueError("Unsafe Git exclusions. Choose a separate folder.")
    remote = git("config", "--local", "--get-regexp", r"^remote\..*\.url$", valid=(0, 1))
    changes.messages.append("Git work tree " + ("with a remote." if remote else "without a remote.") +
                            " Prefer a folder outside this project.")
    personal = ["brain/", "knowledge/", "projects/", "archive/", "sources/"]
    private = [".brainery/", ".brainery-removed/", api.LOCAL, api.LOCAL + ".broken",
               api.SHARED + ".broken", "knowledge/private/"]
    names = private + personal
    tracked = git("ls-files", "-z", "--", *[":(literal)" + prefix + n for n in names])
    unsafe = False
    for name in tracked.rstrip(b"\0").split(b"\0"):
        if name:
            if os.fsdecode(name)[len(prefix):].startswith((".brainery/", ".brainery-removed/", api.LOCAL)):
                unsafe = True
            changes.messages.append("Already tracked by Git. Exclusions cannot hide " + os.fsdecode(name))
    paths = private if share else names
    changes.messages.append("Local .git/info/exclude will keep these private even after removal: " + ", ".join(paths))
    if share:
        changes.messages.append("Sharing chosen. Git may take notes, projects, sources and archives.")
    escaped = re.sub(r"([*?\\\[])", r"\\\1", prefix)
    rules = [("/" + escaped + n).encode() for n in paths + [".env*", "**/.env*", "**/*.new*"]]

    def protect():
        if unsafe:
            raise ValueError("Git tracks private settings or recovery files. Choose another folder or untrack them first.")
        exclude.parent.mkdir(exist_ok=True)
        old = exclude.read_bytes() if exclude.exists() else b""
        missing = [line for line in rules if line not in old.splitlines()]
        if missing:
            with exclude.open("ab") as stream:
                stream.write(b"\n" + b"\n".join(missing) + b"\n")
        probes = b"".join(os.fsencode(prefix + n + ("probe" if n.endswith("/") else "")) + b"\0" for n in paths)
        if git("check-ignore", "--no-index", "--stdin", "-z", data=probes) != probes:
            raise ValueError("Git rules override local privacy. Choose a folder outside this project.")

    changes.protect = protect


def plan(action, answers, light):
    api.check_path()
    changes = api.Changes()
    record = api.read_json(inside(api.MANIFEST))
    migrate(record)
    remove = action == "remove"
    if action != "apply" and not record:
        raise ValueError("No installation found. Check the folder or run setup first.")
    if light and record.get("hooks"):
        raise ValueError("This folder already has the engine. Run setup without --light.")
    if remove:
        light = record.get("light", False)
    if action == "apply" and answers.get("build_index") and not light:
        changes.messages.append("Build the local search index after setup. This can take a few seconds.")
    if action == "apply" and answers.get("share_notes"):
        record["share"] = True
    repository(changes, not remove and record.get("share"))
    if not light and not remove:
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
    if action == "apply":
        record["light"] = light
        starters(changes, answers, record)
    instructions(changes, record, remove, light)
    if not light:
        configure(changes, record, remove)
        engine(changes, record, remove)
    if remove:
        cleanup(changes, record)
    else:
        if not light and api.existing(api.CHECK) is None:
            words = "amber brook cedar cloud coral dawn fern frost glow lake moon moss oak rain reed sky star tide".split()
            changes.write(api.CHECK, api.encode({"word": " ".join(secrets.SystemRandom().sample(words, 2))}))
            record["proof"] = True
        elif action == "apply" and "proof" not in record and not record.get("version"):
            record["proof"] = False
        dirs = set(record.get("dirs", []))
        dirs.update(d for d in allowed_dirs() if not inside(d).exists() and
                    (d in changes.dirs or any(n.startswith(d + "/") for n in changes.files)))
        record.update(dirs=sorted(dirs), light=light, version=api.source("brainery/VERSION").decode().strip())
        changes.write(api.MANIFEST, api.encode(record))
    return changes

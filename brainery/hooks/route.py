"""Route each prompt to Markdown branches using their own trigger headers."""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath

from brainery import inside, root
from brainery.hooks import LIMIT, location, session

AUTO = re.compile(r"<task-notification>|\[SYSTEM NOTIFICATION|<agent-message\b[^>]*>\s*\[Subagent", re.I)
REMINDER = re.compile(r"<system-reminder>.*?(?:</system-reminder>|\Z)", re.S | re.I)


def normalize(text):
    text = unicodedata.normalize("NFC", text).replace("İ", "i").casefold()
    return re.sub(r"[\u064b-\u065f\u0670]", "", text)


@dataclass
class Branch:
    title: str
    text: str
    tags: dict


def branches():
    result = {}
    for area in ("brainery/rules", "brain/Rules", "brain/Threads"):
        folder = inside(area)
        for path in sorted(folder.rglob("*.md")):
            rel = path.relative_to(folder)
            if any(d.lower() in ("detail", "details", "private") or d.startswith(".") for d in rel.parts):
                continue
            if path.is_symlink():
                continue
            try:
                text = inside(path).read_text(encoding="utf-8-sig")
            except (ValueError, OSError):
                continue
            tags = {"trigger": [], "strong": [], "exact": [], "exclude": []}
            title = path.stem
            for line in text.splitlines()[:12]:
                if line.startswith("# "):
                    title = line[2:].strip()
                key, _, values = line.partition(":")
                if key.lower() in tags:
                    tags[key.lower()].extend(normalize(x.strip()) for x in values.split(",") if x.strip())
            result[path.relative_to(root()).as_posix()] = Branch(title, text, tags)
    return result


def pattern(term):
    # Short prefixes matched unrelated words. "api" must not match "apiculture".
    if re.search(r"[\u3400-\u9fff]", term):
        return re.escape(term)
    if re.match(r"[\u0600-\u06ff]", term):
        return r"(?<!\w)(?:ال)?" + re.escape(term) + r"(?!\w)"
    end = r"(?!\w)" if len(term) <= 3 else ""
    return r"(?<!\w)" + re.escape(term).replace(r"\ ", r"\s+") + end


def strength(message, branch):
    """Return priority 1 for strong, 2 for paired, 3 for hint, or None."""
    tags = branch.tags
    if message.strip().rstrip(".!?").strip() in tags["exact"]:
        return 1
    for term in tags["exclude"]:
        message = re.sub(pattern(term) + r"\w*", " ", message)
    positions = set()
    for term in tags["strong"] + tags["trigger"]:
        match = re.search(pattern(term), message)
        if match:
            if term in tags["strong"] or " " in term:
                return 1
            # Two overlapping prefixes of one word do not justify a full branch.
            positions.add(match.start())
    if positions:
        return 2 if len(positions) >= 2 else 3


def chain(path, catalog):
    name = PurePosixPath(path)
    for folder in reversed(name.parents):
        if len(folder.parts) > 2:
            parent = folder.as_posix() + ".md"
            if parent in catalog:
                yield parent
    yield path


def matches(message, catalog):
    if not isinstance(message, str) or AUTO.search(message[:1500]):
        return {}
    message = normalize(REMINDER.sub(" ", message))
    hits = []
    for path, branch in catalog.items():
        level = strength(message, branch)
        if level is not None:
            named = re.search(pattern(PurePosixPath(path).stem.casefold()), message)
            hits.append((level == 3, path.startswith("brain/Threads/"),
                         0 if named else level, len(branch.text), path))
    result = {}
    for weak, _, _, _, path in sorted(hits):
        if weak:
            result.setdefault(path, False)
        else:
            for part in chain(path, catalog):
                result[part] = True
    return result


def route(data):
    prompt = data.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip() or AUTO.search(prompt[:1500]) or not location(data):
        return
    from brainery.hooks.daily import prompt_tip
    from brainery.undo import discard, locked
    with locked(), session(data, "answer") as answer:
        discard(answer)
    tip = prompt_tip(prompt)
    catalog = branches()
    hits = matches(prompt, catalog)
    with session(data, "routing") as status:
        loaded = set(status.get("loaded", []))
        hinted = set(status.get("hinted", []))
        retry = set()
        if not any(hits.values()):
            for path in status.get("pending", []):
                if path in catalog and path not in loaded:
                    retry.add(path)
                    hits[path] = True
        pending, parts = [], [tip] if tip else []
        used = len(tip or "")
        for path, full in hits.items():
            branch = catalog[path]
            if path in loaded:
                part = f"Already loaded. Reopen {path} if needed."
            elif not full:
                if path in hinted:
                    continue
                part = f"Possible match: {branch.title[:120]} ({path})"
            else:
                part = f"[{path}]\n{branch.text}"
                # Large output was reduced to a preview. Reserve space for pointers,
                # and count those too: many pointers once exceeded the cap alone.
                if used + len(part) + 2 > LIMIT - 1000:
                    part = f"Matched but too large for this prompt. Read {path}."
                    if path not in retry:
                        pending.append(path)
            if used + len(part) + 2 > LIMIT:
                continue
            parts.append(part)
            used += len(part) + 2
            if not full:
                hinted.add(path)
            elif part.startswith("["):
                loaded.add(path)
        status.update(loaded=sorted(loaded), hinted=sorted(hinted), pending=pending)
        return "\n\n".join(parts)

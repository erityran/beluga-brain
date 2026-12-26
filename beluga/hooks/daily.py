"""Short startup reminders and a local, optional tip counter."""

import json
import re
from datetime import date, timedelta

from beluga import inside
from beluga.privacy import mask


def tip(first=False, stop=False):
    path = inside(".beluga/tips.json")
    source = inside("beluga/tips.md")
    if not source.is_file():
        return ""
    try:
        state = json.loads(path.read_bytes()) if path.exists() else {}
        today = date.today().isoformat()
        n = int(state.get("count", 0))
        if stop:
            state["off"] = True
        elif state.get("off") or state.get("day") == today or (n == 0) != first:
            return ""
        else:
            lines = [line for line in source.read_text("utf-8").splitlines() if re.match(r"^\d+\. ", line)]
            if not 0 <= n < len(lines):
                return ""
            state.update(count=n + 1, day=today)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
        return "Tips turned off." if stop else "Offer one short tip in the person's language. " + lines[n]
    except (OSError, ValueError, TypeError, AttributeError):
        return ""


def prompt_tip(prompt):
    text = prompt.replace("İ", "i").casefold()
    if re.search(r"\b(no more tips|stop tips|ipucu verme|ipuçlarını kapat)\b", text):
        return tip(stop=True)
    if re.search(r"check word|kontrol (kelimesi|sözcüğü)|doğrulama kelimesi", text):
        return tip(first=True)
    return ""


def lines(path):
    try:
        if not path.is_symlink():
            yield from mask(inside(path).read_text("utf-8-sig")).splitlines()
    except (OSError, ValueError):
        return


def startup():
    due, late, topics = [], [], []
    today = date.today()
    for line in lines(inside("brain/Journal.md")):
        match = re.match(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(?:\[ \]\s+)?(\d{4}-\d\d-\d\d)(?=\s|$)(.*)", line)
        if not match or re.match(r"\s+(?:done|bitti)\b", match[2], re.I):
            continue
        try:
            day = date.fromisoformat(match[1])
        except ValueError:
            continue
        if today <= day <= today + timedelta(days=14):
            due.append((day, "Due " + match[1] + match[2][:150]))
        elif today - timedelta(days=14) <= day < today:
            # An unfinished step used to vanish the morning after its date.
            late.append((day, "Past, not marked done " + match[1] + match[2][:150]))
    for path in sorted(inside("brain/Threads").glob("*.md")):
        for line in lines(path):
            if re.match(r"^- \*\*.+?\*\*", line) and not re.search(
                    r"\b(done|closed|bitti|kapalı|tamamlandı)\b|next:\s*none", line, re.I):
                topics.append("Open " + line[2:162])
    # The two latest past steps at most, so old lines cannot crowd out coming dates.
    late = sorted(late)[-2:]
    result = [line for _, line in late + sorted(due)[:(4 if topics else 5) - len(late)]]
    return "\n".join(filter(None, [tip(), *result, *topics[:5-len(result)]]))


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["stop"]:
        print(tip(stop=True))
    elif sys.argv[1:] == ["proof"]:
        print(tip(first=True))

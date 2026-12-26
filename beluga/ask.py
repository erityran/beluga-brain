"""Refresh a Markdown index and return passages with source line numbers."""

import io
import os
import re
import sqlite3
import stat
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from beluga.privacy import mask
from beluga import inside, root, state


INDEX_VERSION = 5  # Raise it when terms() or mask() changes, so old indexes are rebuilt.


def whole(word):
    return len(word) > 6 and word.isalpha()


def terms(text):
    # Five letters often survive Turkish suffixes. Keep numbers intact.
    folded = unicodedata.normalize("NFKD", text.casefold().replace("ı", "i"))
    plain = "".join(c for c in folded if not unicodedata.combining(c))
    for word in re.findall(r"[^\W_]+", plain):
        if re.search(r"[\u3400-\u9fff]", word):
            yield from word
            yield from (word[i:i+2] for i in range(len(word)-1))
            continue
        if word.startswith("ال") and len(word) > 3:
            yield word[2:][:5]
        yield word[:5] if word.isalpha() else word
        if word.isalpha():
            # Turkish softens a final consonant before a vowel suffix.
            for i in range(3, min(len(word) - 1, 5)):
                if word[i] in "gbd" and word[i+1] in "aeiou":
                    yield word[:i] + {"g": "k", "b": "p", "d": "t"}[word[i]]
            for suffix in ("ing", "ed", "es", "s"):
                if word.endswith(suffix) and len(word) >= len(suffix) + 3:
                    stem = word[:-len(suffix)]
                    yield stem[:5]
                    if suffix != "s":
                        yield (stem + "e")[:5]
                        if stem[-2] == stem[-1]:
                            yield stem[:-1][:5]
        if whole(word):
            yield word  # "humanizer" as "human" alone was lost among 200 notes.


STOP = set(terms("a an the to and for in of is on what how when where do i we "
                 "ve ile için gibi nasıl ne bir bu şu hangi mi de da nedir neydi"))
SKIP = {"__pycache__", "node_modules", "venv", "site-packages", "private", "logs", "backups"}


def dictionary():
    mapping = {}
    for file in sorted(Path(__file__).parent.glob("dictionary.*-en.txt")):
        for line in file.read_text(encoding="utf-8-sig").splitlines():
            keys, _, words = line.partition("#")[0].partition(":")
            for key in terms(keys):
                mapping.setdefault(key, []).extend(terms(words))
    return mapping


def notes():
    base = root()
    # Do not descend into symlinks or Windows junctions. Backup Markdown and
    # duplicate tool trees used to push live notes out of the first results.
    pending = [base]
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name.startswith(".") or entry.is_symlink():
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        if entry.name.lower() not in SKIP:
                            pending.append(Path(entry.path))
                    elif stat.S_ISREG(info.st_mode) and entry.name.lower().endswith(".md"):
                        name = Path(entry.path).relative_to(base).as_posix()
                        changed = change_time(entry.path) if os.name == "nt" else info.st_ctime_ns
                        yield name, (changed, info.st_size)
        except OSError:
            continue


def blocks(text):
    heading, lines, size = "", [], 0
    for line in text.splitlines():
        if size >= 2500 or (size >= 600 and line.startswith("#")):
            yield heading, "\n".join(lines)
            lines, size = [], 0
        if line.startswith("#"):
            heading = line.lstrip("# ")
        lines.append(line)
        size += len(line) + 1
    if lines:
        yield heading, "\n".join(lines)


def read_note(name):
    try:
        with inside(name).open(encoding="utf-8-sig") as stream:
            return mask(stream.read(400_000))
    except (OSError, ValueError, RuntimeError):
        return None


def change_time(path):
    # Windows st_ctime is creation time. FILE_BASIC_INFO also has a change time.
    import ctypes as c
    kernel = c.windll.kernel32
    create = kernel.CreateFileW
    create.restype = c.c_void_p
    handle = create(path, 0x80, 7, None, 3, 0x00200000, None)
    if handle == c.c_void_p(-1).value:
        return None
    try:
        info = (c.c_longlong * 5)()
        if kernel.GetFileInformationByHandleEx(c.c_void_p(handle), 0, info, c.sizeof(info)):
            return info[3]
    finally:
        kernel.CloseHandle(c.c_void_p(handle))


def refresh(db, force=False):
    # Serialize the scan and update. Two agents can discover the same new note.
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("PRAGMA user_version").fetchone()[0] != INDEX_VERSION:
            db.execute("DROP TABLE IF EXISTS passages")
            db.execute("DROP TABLE IF EXISTS notes")
            db.execute(f"PRAGMA user_version = {INDEX_VERSION}")
        db.execute("CREATE TABLE IF NOT EXISTS notes(path TEXT PRIMARY KEY, stamp INTEGER, size INTEGER)")
        # Ordinary FTS5 supports DELETE even on older Python 3.10 SQLite builds.
        db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS passages
                      USING fts5(path UNINDEXED, name, heading, body)""")
        old = {p: (stamp, size) for p, stamp, size in db.execute("SELECT * FROM notes")}
        current = dict(notes())
        changed = [p for p in current if force or current[p][0] is None or current[p] != old.get(p)]
        remove = (old.keys() - current.keys()) | (old.keys() & set(changed))
        # A single scan avoids one full FTS table scan per removed file.
        if remove:
            db.execute("CREATE TEMP TABLE IF NOT EXISTS obsolete(path TEXT PRIMARY KEY)")
            db.execute("DELETE FROM obsolete")
            db.executemany("INSERT INTO obsolete VALUES (?)", ((p,) for p in remove))
            db.execute("DELETE FROM passages WHERE path IN (SELECT path FROM obsolete)")
            db.execute("DELETE FROM notes WHERE path IN (SELECT path FROM obsolete)")
        with ThreadPoolExecutor(max_workers=8) as pool:
            for path, text in zip(changed, pool.map(read_note, changed)):
                if text is None:
                    print("NOTE Skipped unreadable file", mask(path), file=sys.stderr)
                    # Do not retry the same undecodable bytes on every query.
                    db.execute("INSERT INTO notes VALUES (?,?,?)", (path, *current[path]))
                    continue
                title = re.search(r"^# +(.+)$", text[:3000], re.M)
                name = " ".join(terms(path[:-3]))
                for heading, body in blocks(text):
                    aliases = " ".join(re.findall(r"(?im)^Aliases:\s*(.+)$", body))
                    label = aliases + " " + (title[1] if title else "") + " " + heading
                    db.execute("INSERT INTO passages VALUES (?,?,?,?)",
                               (path, name, " ".join(terms(label)), " ".join(terms(body))))
                db.execute("INSERT INTO notes VALUES (?,?,?)", (path, *current[path]))
    return len(current), len(changed)


def rank(db, *groups):
    scores = {}
    for words in groups:
        if not words:
            continue
        # Only quoted tokens reach MATCH. Pasted query syntax is plain text.
        query = " OR ".join(f'"{word}"' + ("*" if 2 <= len(word) < 5 and word.isalpha() else "") for word in words)
        rows = db.execute("""SELECT rowid, path, bm25(passages,0,3,2,1)
                             FROM passages WHERE passages MATCH ? ORDER BY 3 LIMIT 1500""", (query,))
        for row, path, weight in rows:
            scores[row, path] = scores.get((row, path), 0) - weight
    grouped = {}
    for (_, path), weight in scores.items():
        grouped.setdefault(path, []).append(weight)

    def score(path):
        # Old copies often repeat the same facts. Prefer the working note.
        factor = 0.5 if "archive" in path.lower().split("/") else 1.15 if path.startswith("knowledge/") else 1
        weights = sorted(grouped[path], reverse=True)
        return -factor * (weights[0] + 0.15 * sum(weights[1:3])), path

    return sorted(grouped, key=score)


def passage(text, words, path):
    lines = text.splitlines()
    hits = [set(terms(line[:800])) & words for line in lines]
    in_path = set(terms(path))

    def score(start):
        window = hits[start:start + 4]
        unique = set().union(*window)
        # A matching title alone hid the answer when it tied a later paragraph.
        body_hits = sum(len(hit) for line, hit in zip(lines[start:start + 4], window)
                        if not line.startswith(("#", "Parent:")))
        return len(unique) + 0.4 * len(unique - in_path), body_hits, sum(map(len, window))

    start = max(range(len(lines)), key=score, default=0)
    return start + 1, "\n".join(line[:220] for line in lines[start:start + 4])


def search(question, limit=6):
    """Return (relative path, line, excerpt) tuples. Refresh even on a warm index."""
    with closing(connect()) as db:
        refresh(db)
        tokens = list(dict.fromkeys(terms(question)))
        kept = [w for w in tokens if w not in STOP] or tokens
        long = [w for w in kept if whole(w)][:24]
        words = [w for w in kept if not whole(w)][:24]
        mapping = dictionary()
        extra = list(dict.fromkeys(v for w in words for v in mapping.get(w, ())
                                   if v not in words and not whole(v)))[:40]
        result = []
        for path in rank(db, words, extra, long)[:limit]:
            text = read_note(path)
            if text is not None:
                result.append((path, *passage(text, set(words + extra + long), path)))
        return result


def connect():
    state().mkdir(exist_ok=True)
    return sqlite3.connect(inside(".beluga/search.db"), timeout=20)


def main(args):
    if not args or args == ["--help"]:
        print(f'Usage: "{sys.executable}" -B -m beluga.ask WORDS... | --refresh')
    elif args == ["--refresh"]:
        with closing(connect()) as db:
            total, changed = refresh(db, force=True)
            print(f"{total} notes, {changed} read")
    else:
        found = search(" ".join(args), 10)
        print("\n".join(f"### {mask(p)}:{n}\n{s}" for p, n, s in found[:6]) or "No match")
        if found[6:]:
            print("Also: " + ", ".join(mask(p) for p, _, _ in found[6:]))


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.detach(), encoding="utf-8", errors="replace")
    try:
        main(sys.argv[1:])
    except (sqlite3.Error, OSError) as error:
        sys.exit(f"Search failed (requires SQLite FTS5 and a writable vault): {error}")

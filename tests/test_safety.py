"""Replays of the setup, privacy, recovery and search trials."""

import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date, timedelta
from unittest.mock import patch

from brainery import ask, check, imports, privacy, setup, undo
from brainery.hooks import chat_id, handle
from brainery.hooks.daily import startup
from brainery.hooks.parent import parent
from brainery.hooks.remind import remind
from brainery.hooks.route import branches, matches, route
from brainery.hooks.run import HANDLERS
from tests import REPO, Vault


class Safety(Vault):
    def command(self, *args):
        with redirect_stdout(io.StringIO()) as out:
            setup.main([*args, "--target", str(self.root)])
        return out.getvalue()

    def event(self, name, chat="a", key="one", kind="Write"):
        return dict(session_id=chat, tool_name=kind, tool_use_id=key, tool_input={"file_path": name})

    def write(self, name, data, chat="a", kind="Write"):
        route(dict(session_id=chat, prompt="write"))
        event = self.event(name, chat, kind=kind)
        remind(event)
        self.put(name, data)
        parent(event)
        return undo.records()[-1]["batch"]

    def last(self, expected, chat="a", preview=False):
        with redirect_stdout(io.StringIO()) as out:
            result = undo.last(preview, chat_id({"session_id": chat}))
        self.assertEqual(result, expected, out.getvalue())
        return out.getvalue()

    def test_other_chat_cannot_undo_newer_edit(self):
        note = self.put("work.md", "first")
        a = self.write("work.md", "second", kind="Edit")
        b = self.write("work.md", "third", "b")
        for preview in (True, False):
            report = self.last(2, preview=preview)
            self.assertIn(a, report)
            self.assertIn(b, report)
            self.assertIn(".bak", report)
        self.assertEqual(note.read_bytes(), b"third")
        self.last(0, "b")
        self.last(0)
        self.assertEqual(note.read_bytes(), b"first")

    def test_no_id_lists_three_and_preview_pins_batch(self):
        ids = [self.write(f"note{i}", "work") for i in range(4)]
        self.assertIn(ids[-1], self.last(0, preview=True))
        with redirect_stdout(io.StringIO()) as out:
            undo.last()
        self.assertNotIn(ids[0], out.getvalue())
        for i in range(1, 4):
            self.assertIn(ids[i], out.getvalue())
            self.assertIn(f"note{i}", out.getvalue())
            self.assertTrue((self.root / f"note{i}").exists())
        self.write("later", "keep")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(undo.undo(ids[-1]), 0)
        self.assertTrue((self.root / "later").exists())
        self.assertFalse((self.root / "note3").exists())

    def test_replacement_after_preview_and_force_only_named_file(self):
        self.put("edit", "first")
        for name in ("edit", "new"):
            event = self.event(name, key=name)
            remind(event)
            self.put(name, "second")
            parent(event)
        self.last(0, preview=True)
        for name in ("edit", "new"):
            self.put(name, "human")
        report = self.last(2)
        self.assertIn("no older file", report)
        self.assertIn(".bak", report)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(undo.undo(undo.records()[-1]["batch"], force="edit"), 2)
        self.assertEqual((self.root / "edit").read_bytes(), b"first")
        self.assertEqual((self.root / "new").read_bytes(), b"human")

    def test_missing_backup_does_not_redirect(self):
        self.write("old", "keep")
        self.put("latest", "start")
        batch = self.write("latest", "new")
        shutil.rmtree(undo.storage(batch))
        for preview in (True, False):
            self.assertIn("latest", self.last(2, preview=preview))
        self.assertEqual((self.root / "old").read_bytes(), b"keep")

    def test_missing_open_and_read_only(self):
        p = self.put("file", "first")
        self.write("file", "second")
        with p.open("rb") as stream:
            if os.name != "nt":
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX)
            self.assertIn("open", self.last(2, preview=True))
            self.assertIn(".bak", self.last(2))
        p.chmod(0o444)
        self.assertIn("read-only", self.last(2))
        p.chmod(0o666)
        p.unlink()
        self.assertIn("gone", self.last(2))
        self.assertFalse(p.exists())

    def test_mismatched_failed_and_abandoned_tools(self):
        for name in ("missing", "failed", "wrong"):
            event = self.event(name, key=name)
            remind(event)
            self.put(name, "person")
            if name == "failed":
                parent(dict(event, tool_response={"success": False}))
            elif name == "wrong":
                parent(dict(event, tool_use_id="different"))
                parent(dict(event, session_id="another"))
                parent(dict(event, tool_name="Edit"))
        self.last(1)
        remind(self.event("wrong", key="again"))
        self.assertTrue(list(self.root.rglob("*.bak")))
        route(dict(session_id="a", prompt="next"))
        self.assertFalse(list(self.root.rglob("*.bak")))
        self.assertTrue(all((self.root / n).exists() for n in ("missing", "failed", "wrong")))

    def test_unowned_thread_example_and_open_fence(self):
        from brainery.hooks.threads import maintain
        old = b"<!-- brainery:begin -->\n- keep [area](Threads/test.md)\n<!-- brainery:end -->\n"
        path = self.put("brain/Threads.md", old)
        self.put("brain/Threads/test.md", "- **Open** work")
        maintain(True)
        self.assertEqual(path.read_bytes(), old)
        self.assertIn("Foreign markers in brain/Threads.md", self.command("plan"))
        self.put("AGENTS.md", "~~~text\nunfinished")
        self.assertIn("Unclosed code fence", self.command("plan"))

    def test_markers_and_mixed_endings(self):
        markers = b"<!-- brainery:begin -->\r\nexample\r\n<!-- brainery:end -->"
        originals = {"AGENTS.md": b"~~~html\r\n" + markers + b"\r\n~~~\r\n",
                     "CLAUDE.md": markers, "knowledge/index.md": b"inline " + markers,
                     setup.LOCAL: b'\xef\xbb\xbf{\r\n "unknown":42\r\n}\r\n', ".gitignore": b"existing\r\n"}
        for path, raw in originals.items():
            self.put(path, raw)
        plan = self.command("plan")
        self.command("apply")
        for path in list(originals)[:3]:
            self.assertIn(path, plan)
            self.assertEqual((self.root / path).read_bytes(), originals[path])
        self.command("remove", "--yes")
        for path in originals:
            self.assertEqual((self.root / path).read_bytes(), originals[path])

    def test_retouched_hook_and_noop_update_keep_proof(self):
        self.command("apply")
        config = self.root / setup.LOCAL
        obj = json.loads(config.read_bytes())
        obj["hooks"]["UserPromptSubmit"][0]["hooks"][0]["timeout"] = 7
        config.write_bytes(setup.encode(obj))
        self.command("update", "--yes")
        record = self.root / setup.MANIFEST
        before = record.read_bytes()
        self.assertIn("Nothing to change", self.command("update", "--yes"))
        self.assertEqual(record.read_bytes(), before)
        self.assertEqual(obj, json.loads(config.read_bytes()))
        self.assertEqual(obj["hooks"]["PostToolUse"][0]["matcher"], "Write|Edit")

    def test_manual_light_index_and_generated_proof(self):
        raw = (REPO / "template/knowledge/index.md").read_bytes().replace(b"- [Search check](setup-check.md)\n", b"")
        path = self.put("knowledge/index.md", raw + b"\r\nHandwritten")
        before = path.read_bytes()
        self.command("apply", "--build-index")
        self.assertTrue((self.root / ".brainery/search.db").is_file())
        self.assertEqual(path.read_bytes().count(b"# Knowledge"), 1)
        self.assertEqual(path.read_bytes().count(b"(setup-check.md)"), 1)
        self.command("remove", "--yes")
        self.assertFalse((self.root / "knowledge/setup-check.md").exists())
        self.assertEqual(path.read_bytes(), before)

    def test_dates_and_completion_positions(self):
        d = date.today()
        self.put("brain/Journal.md", f"Archive {d}\n- [x] {d} shipped\n{d} Done now\n* {d} Bitti!\n"
                 f"- {d} Get it done\n+ {d} Check completed\n{d} [report](done.md)\n"
                 f"{d} Donegal\n{d} cancelled\n{d.year}-02-31 impossible")
        lines = startup()
        self.assertEqual(len(lines.splitlines()), 5)
        for word in ("done.md", "Get it", "completed", "Donegal", "cancelled"):
            self.assertIn(word, lines)

    def test_dated_first_topic_becomes_a_reminder(self):
        # Two live installs kept "exam on 14 January" only as topic text, so no chat ever reminded of it.
        def install(due):
            answers = {"language": "Türkçe", "use": "Study", "topic": "İstatistik sınavı", "due": due}
            return self.cli("-B", "brainery/setup.py", "apply", "--target", str(self.root), "--answers-json", "-",
                            raw=json.dumps(answers).encode())
        for wrong in ("2027-02-31", "14 Ocak 2027", "20270114", 5):
            with self.subTest(wrong=wrong), self.assertRaises(subprocess.CalledProcessError):
                install(wrong)
        self.assertFalse((self.root / "brain").exists())
        due = (date.today() + timedelta(days=9)).isoformat()
        self.assertIn(due, install(due))
        journal = (self.root / "brain/Journal.md").read_text("utf-8")
        self.assertIn(f"{due} İstatistik sınavı [Konu](../knowledge/study.md)", journal)
        self.assertIn(f"Due {due} İstatistik sınavı", startup())

    def test_aggregate_startup_and_local_identifiers(self):
        self.put("brain/Core.md", "a" * 10000)
        self.put("brain/Rules.md", "b" * 10000)
        self.put("brainery/rules-base.md", (REPO / "brainery/rules-base.md").read_bytes())
        self.put("brain/Threads/show.md", ("- **Example** " + "word " * 64 + "\n") * 150
                 + "- **Open** work\n" * 400)
        data = {"session_id": "synthetic"}
        text = "\n".join(handle(json.dumps(data).encode(), *HANDLERS[h])["hookSpecificOutput"]["additionalContext"]
                         for h in ("context", "rules", "base"))
        self.assertLess(len(text), 6000)
        self.assertIn(sys.executable, text)
        self.assertIn(chat_id(data), text)
        self.assertIn("150 warnings", text)
        self.assertEqual(text.count("show.md"), 1)
        self.assertIn("B1.", text)

    def test_secrets_at_all_boundaries(self):
        values = ["sk-" + "hidden" * 4, "ghp_" + "hidden" * 4, "AKIA" + "hidden" + "X" * 10,
                  "-----BEGIN PRIVATE KEY-----\nhidden\n-----END PRIVATE KEY-----",
                  "şifrem: hidden", "my wifi password is hidden", "\x60\x60\x60text\npassword=hidden\n\x60\x60\x60",
                  "eyJ" + "fake." + "eyJ" + "text." + "hidden", "postgres://" + "test:hidden@local/db",
                  "password: first\nhidden", "| api_key | hidden |", "parolam " + "hidden"]
        for i, value in enumerate(values):
            name = f"knowledge/{i}.md"
            self.put(name, "needle\n" + value)
            self.assertIn("skipped", remind(self.event(name, key=name, kind="Edit")))
        for name in (".env", ".env.local"):
            self.put(name, "hidden")
            self.assertIn("skipped", remind(self.event(name, key=name)))
        self.assertFalse(list(self.root.rglob("*.bak")))
        self.put("brain/Core.md", "\n\n".join(values))
        start = handle(b"{}", *HANDLERS["context"])
        groups = imports.scan("notes", self.root / "knowledge")
        for result in (start, ask.search("needle"), imports.extract(groups, "all"), check.secrets()):
            self.assertNotIn("hidden", str(result))
        ok, report = check.secrets()
        self.assertFalse(ok)
        for i in range(len(values)):
            self.assertIn(f"{i}.md", report)

    def test_missing_id_is_read_only_even_before_setup(self):
        with redirect_stdout(io.StringIO()):
            undo.last()
        self.assertFalse(list(self.root.iterdir()))

    def test_ordinary_prose(self):
        for text in ("The password field is empty.", "We discussed password length.", "The password guide is public.",
                     "The token is a grammar symbol.", "The token bucket smooths traffic.", "The key opens the door.",
                     "Press the key to continue.", "Şifre alanı boş.", "Şifre ekranı açıldı.", "Bu token bir sözcüktür."):
            self.assertEqual(privacy.mask(text), text)

    def test_scripts_and_identifiers(self):
        for i, (body, query) in enumerate([("Вот нужный блокнот здесь", "блокнот"),
                                           ("أين المفتاح الصغير؟", "مفتاح"), ("今天我们在办公室测试新方案。", "测试")]):
            name = f"knowledge/doc{i}.md"
            self.put(name, body)
            self.assertEqual(ask.search(query)[0][0], name)
        self.put("brain/Rules/extra.md", "Strong: مفتاح, 测试, grün")
        for prompt in ("أين المفتاح الصغير؟", "أين مِفْتاح الدرج؟", "请把测试结果发给我。", "gru\u0308n"):
            self.assertTrue(matches(prompt, branches()).get("brain/Rules/extra.md"))
        for i in range(7):
            self.put(f"week-{i+1}.md", f"zinniabloom{i}")
        self.assertEqual(ask.search("zinniabloom6")[0][0], "week-7.md")

    def test_timestamp_restored_and_forced_refresh(self):
        p = self.put("same.md", "zxaaa")
        self.assertTrue(ask.search("zxaaa"))
        stamp = p.stat().st_mtime_ns
        p.write_bytes(b"zyaaa")
        os.utime(p, ns=(stamp, stamp))
        self.assertTrue(ask.search("zyaaa"))
        with redirect_stdout(io.StringIO()) as out:
            ask.main(["--refresh"])
        self.assertIn("1 read", out.getvalue())
        self.assertFalse(ask.search("zxaaa"))

    def test_long_names_and_legacy_text(self):
        p = self.put("old/legacy.txt", "şişe".encode("cp1254"))
        self.put("old/skipped.pdf", b"nothing")
        self.put("old/skipped.docx", b"nothing")
        long = undo.native(p.parent / ("q" * 200 + ".txt"))
        long.write_bytes(b"note")
        self.addCleanup(long.unlink)
        groups = imports.scan("notes", p.parent)
        self.assertEqual((len(groups), groups.unsupported, groups.unreadable), (1, 2, ["legacy.txt"]))
        groups = imports.scan("notes", p.parent, "cp1254")
        self.assertIn("şişe", str(imports.extract(groups, "all")))

    def test_large_message_is_bounded(self):
        message = {"author": {"role": "user"}, "content": {"parts": ["word " * 100000]}}
        p = self.put("conversations.json", json.dumps([{"mapping": {"n": {"message": message}}}]))
        group = imports.scan("chatgpt", p)[0]
        self.assertEqual(group.omitted, 500000 - 3 * imports.CAP)
        self.assertLessEqual(len(group.rows[0][-1]), 3 * imports.CAP)

    def test_interpreter_gates_and_fallback_instructions(self):
        with patch.object(sys, "executable", str(self.root)), self.assertRaisesRegex(ValueError, "next"):
            self.command("detect")
        with patch.object(sys, "version_info", (3, 8)), self.assertRaisesRegex(ValueError, "old"):
            self.command("detect")
        talk = (REPO / "SETUP.md").read_text("utf-8")
        for phrase in ("where.exe", "which -a", "py -0p", "--version", "xcode-select -p"):
            self.assertIn(phrase, talk)

    @unittest.skipUnless(shutil.which("git"), "Local Git required")
    def test_nested_git_exclusions_survive_removal(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.base), *args], capture_output=True, check=True).stdout
        git("init", "-q")
        original = self.put("projects/tracked.md", "mine")
        git("add", "work/projects/tracked.md")
        before = (self.base / ".git/info/exclude").read_bytes()
        plan = self.command("plan")
        self.assertIn("without a remote", plan)
        self.assertIn("projects/tracked.md", plan)
        self.assertEqual((self.base / ".git/info/exclude").read_bytes(), before)
        original_run = subprocess.run
        with patch("brainery.maintenance.subprocess.run") as run:
            def fake(args, **kwargs):
                if "config" in args:
                    return subprocess.CompletedProcess(args, 0, b"remote.example.url local")
                return original_run(args, **kwargs)
            run.side_effect = fake
            self.assertIn("with a remote", self.command("plan"))
        self.command("apply")
        self.assertNotIn(sys.executable.encode(), (self.root / "AGENTS.md").read_bytes())
        for folder in ("brain", "knowledge/private", "knowledge", "projects", "archive", "sources/raw", "sources/clean"):
            self.put(folder + "/mine.txt", "keep")
        self.put(".brainery/search.db", "private")
        self.put("code.txt", "DB_PASSWORD=" + "hidden")
        git("add", "-A")
        self.put("code.txt", "clean")
        with patch("subprocess.run", wraps=subprocess.run) as run:
            self.assertFalse(check.secrets()[0])
            self.assertEqual(run.call_count, 1)
        self.assertIn("projects/tracked.md", self.command("remove", "--yes"))
        git("add", "-A")
        self.assertNotIn(b"setup-check.md", (self.root / "knowledge/index.md").read_bytes())
        self.assertEqual(original.read_bytes(), b"mine")
        self.assertEqual(set(git("ls-files").splitlines()), {b"work/projects/tracked.md", b"work/code.txt"})


    @unittest.skipUnless(shutil.which("git"), "Local Git required")
    def test_explicit_sharing_keeps_private_files_local(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, check=True).stdout
        git("init", "-q")
        self.assertIn("Sharing chosen", self.command("apply", "--share-notes"))
        self.put("knowledge/private/hidden.txt", "local")
        git("add", "-A")
        staged = git("ls-files")
        self.assertIn(b"brain/Core.md", staged)
        for name in (b".brainery/", b"knowledge/private/", setup.LOCAL.encode()):
            self.assertNotIn(name, staged)

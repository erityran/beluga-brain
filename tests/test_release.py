"""Regressions from the twenty setup trials and the new everyday workflows."""

import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from contextlib import redirect_stdout
from datetime import date, timedelta
from unittest.mock import patch

from beluga import ask, check, imports, privacy, setup, undo
from beluga.hooks import session, chat_id
from beluga.hooks.parent import parent
from beluga.hooks.context import context
from beluga.hooks.daily import prompt_tip, startup
from beluga.hooks.remind import remind
from beluga.hooks.route import branches, matches, route
from beluga.hooks.threads import maintain
from tests import REPO, Vault


class Release(Vault):
    def command(self, *args, stdin=""):
        with redirect_stdout(io.StringIO()) as out, patch.object(sys, "stdin", io.StringIO(stdin)):
            setup.main([*args, "--target", str(self.root)])
        return out.getvalue()

    def text(self, name):
        return (self.root / name).read_text("utf-8")

    def test_languages_and_named_fields(self):
        for key in ("DB_PASSWORD", "AWS_SECRET_ACCESS_KEY", "şifre", "Şifrem", "Parolam",
                    "Passwort", "Kennwort", "mot de passe", "contraseña", "clave", "token", "PIN"):
            for sep in ("=", ": ", " ", " is "):
                with self.subTest(key=key, sep=sep):
                    value = key + sep + "fiction42!"
                    self.assertNotIn("fiction", privacy.mask(value))
                    with self.assertRaises(ValueError):
                        self.command("plan", "--topic", value)
        for value in ("DB_PASSWORDfiction42", "DB_PASSWORDfiction", "Parolamfiction", "şifre: “a fiction”"):
            self.assertNotIn("fiction", privacy.mask(value))

    def test_key_shapes(self):
        for prefix in ("sk-", "sk-ant-", "sk-proj-", "AIza", "xoxb-", "xoxp-", "ghp_",
                       "github_pat_", "AKIA", "ASIA"):
            with self.subTest(prefix=prefix):
                value = prefix + "X" * (16 if prefix in ("AKIA", "ASIA") else 30)
                self.assertEqual(privacy.mask(value), "[masked]")
        value = "-----BEGIN RSA PRIVATE KEY-----\nfiction\n-----END RSA PRIVATE KEY-----"
        self.assertEqual(privacy.mask(value), "[masked]")

    def test_numbers_and_luhn(self):
        for value in ("4111 1111 1111 1111", "4111-1111-1111-1111", "4111111111111111",
                      "GB82 WEST 1234 5698 7654 32", "TR33 0006 1005 1978 6457 8413 26",
                      "+90 (532) 111 22 33", "0532 111 22 33", "12345678901", "123-45-6789"):
            with self.subTest(value=value):
                self.assertEqual(privacy.mask(value), "[masked]")
        self.assertFalse(privacy.sensitive("4111-1111-1111-1112"))
        self.assertFalse(privacy.sensitive("2026-12-23"))
        self.assertEqual(privacy.mask("4111 1111 1111 1111 123"), "[masked]")
        self.assertEqual(privacy.mask("2026-12-23 - 4111-1111-1111-1111"), "2026-12-23 - [masked]")

    def test_everyday_dates_hours_and_amounts_stay(self):
        # A note with one of these lost its undo copy, and search showed [masked].
        for value in ("Sınav 26.12.2026", "Sınav 26.12.2026.", "26-12-2026", "14.12.2026 - 28.12.2026",
                      "26.12.2026 09.30-11.30", "Saat 09.30 – 11.30", "1.500.000 TL", "€ 5, 1.500.000 €"):
            with self.subTest(value=value):
                self.assertEqual(privacy.mask(value), value)
        for value in ("01.12.20.30.40", "123.456.789-09", "123.456.789", "+1.500.000", "0532.111.22.33",
                      "26.12.2026.1234", "99.99.2026"):
            with self.subTest(value=value):
                self.assertEqual(privacy.mask(value), "[masked]")
        self.assertEqual(privacy.mask("26.12.2026 4111 1111 1111 1111"), "26.12.2026 [masked]")

    def test_claims_are_inert_and_filtered(self):
        claim = "[note | unknown | my guess] [day](missing.md) <https://example.org> şifrem: fiction"
        self.command("import", "save", "--yes", "--select", "all", stdin="\ufeff" + json.dumps([claim]))
        note = next((self.root / "knowledge/imported").glob("*.md")).read_text("utf-8")
        self.assertIn("day", note)
        for bad in ("fiction", "missing.md", "https://"):
            self.assertNotIn(bad, note)

    def test_enter_or_ok_keeps_none(self):
        self.put("in/n.md", "Do something\nDB_PASSWORD=fiction")
        for answer in ("", "ok"):
            with patch("builtins.input", side_effect=["yes", "1", answer]):
                out = self.command("import", "review", "--source", "notes", "--path", str(self.root / "in"))
            self.assertNotIn("fiction", out)
            self.assertFalse((self.root / "knowledge").exists())

    def test_empty_export_root_and_fair_budget(self):
        def chat(n):
            nodes = {"root": {"message": None, "parent": None}}
            nodes.update({str(i): {"message": {"author": {"role": "user"}, "create_time": n,
                                               "content": {"parts": ["word " * 200]}}} for i in range(n)})
            return {"mapping": nodes}
        path = self.put("conversations.json", json.dumps([chat(1), chat(100)]))
        groups = imports.scan("chatgpt", path)
        self.assertFalse(any(g.unknown for g in groups))
        rows, omitted = imports.extract(groups, "all")
        self.assertTrue(omitted)
        self.assertLess(sum(map(len, rows)), 24001)
        for i in (1, 2):
            self.assertTrue(any(r.startswith(f"[{i}.") and "you said this" in r for r in rows))

    def test_local_totals_before_titles(self):
        self.put("in/private/hide.md", "hidden")
        self.put("in/helpers/skip.md", "hidden")
        self.put("in/unreadable.md", b"\xde")
        self.put("in/visible.md", "şifre: fiction")
        out = self.command("import", "count", "--source", "notes", "--path", str(self.root / "in"))
        self.assertIn("1 private", out)
        self.assertIn("1 helper", out)
        self.assertIn("1 possible", out)
        self.assertNotIn("visible", out)
        self.assertNotIn("unreadable.md", out)
        self.assertIn("unreadable.md", self.command("import", "scan", "--source", "notes",
                                                    "--path", str(self.root / "in")))

    def test_bad_encoding_title_and_personal_notes(self):
        self.put("knowledge/owner.md", "[gone](lost.md)")
        self.put("knowledge/old.md", b"\xde")
        self.put("brain/Threads/work.md", "Strong: iş konuları")
        self.put("brain/Threads.md", "custom")
        self.command("apply", "--use", "Work")
        self.assertEqual(maintain(True), [])
        self.assertEqual(self.text("brain/Threads.md"), "custom")
        name = "knowledge/work.md"
        self.put(name, 'Parent: [index](index.md "Home")')
        self.assertIsNone(ask.read_note("knowledge/old.md"))
        with redirect_stdout(io.StringIO()) as output:
            self.assertTrue(check.links()[0])
            self.assertTrue(check.parents()[0])
            self.assertTrue(check.triggers()[0])
        self.assertIn("NOTE", output.getvalue())
        self.assertIn("old.md", output.getvalue())
        self.assertIn("owner.md", output.getvalue())
        self.put(name, "[gone](lost.md)")
        with redirect_stdout(io.StringIO()):
            self.assertFalse(check.links()[0])

    def test_check_git_staged_and_personal_env(self):
        self.put("brain/.env", "value")
        self.put("brain/old.md", "Parolam fiction")
        with patch("beluga.check.git_files", return_value=[("src/app.py", b"DB_PASSWORD=fiction")]), \
                redirect_stdout(io.StringIO()) as out:
            ok, detail = check.secrets()
            self.assertFalse(ok)
            print(detail)
        for path in (".env", "old.md", "src/app.py"):
            self.assertIn(path, out.getvalue())
        self.assertNotIn("fiction", out.getvalue())
        self.put(setup.MANIFEST, setup.encode({"starters": {"brain/old.md": "hash"}}))
        with redirect_stdout(io.StringIO()), patch("beluga.check.git_files", return_value=[]):
            self.assertFalse(check.secrets()[0])

    def test_path_guard_precedes_all_writes(self):
        self.root = self.root / ("a" * (151 - len(str(self.root)) - 1))
        for command in ("detect", "plan", "apply"):
            with self.assertRaisesRegex(ValueError, "150"):
                self.command(command)
        self.assertFalse(self.root.exists())

    def test_state_and_failed_replace(self):
        with session({"session_id": "a"*1000}, "routing") as data:
            data["ok"] = True
        path = next((self.root / ".beluga/hooks").iterdir())
        self.assertLess(len(path.name), 35)
        with patch("os.replace", side_effect=OSError):
            with session({"session_id": "other"}, "routing"):
                pass
            self.put("brain/Threads/general.md", "- **Topic**")
            with self.assertRaises(OSError):
                maintain(True)
        self.assertFalse(list(self.root.rglob("*.tmp")))

    def test_branch_languages_and_wrong_loads(self):
        shutil.copytree(REPO / "beluga/rules", self.root / "beluga/rules")
        catalog = branches()
        examples = {"writing": "geri al", "checking": "sonucu kontrol et ve testleri çalıştır",
                    "finding": "bir notu bul", "helpers": "yardımcı ajan kullan", "parallel": "paralel sohbet",
                    "rule-upkeep": "yeni bir kural ekle", "user-steps": "giriş yap",
                    "problems": "bu sorun hâlâ çözülmedi"}
        for name, prompt in examples.items():
            self.assertTrue(matches(prompt, catalog).get("beluga/rules/" + name + ".md"), prompt)
        self.assertTrue(matches("I decided to drop it", catalog)["beluga/rules/writing.md"])
        for prompt in ("help me revise the probability rules for my exam", "I need permission from my professor"):
            self.assertFalse(matches(prompt, catalog))
        self.put("brain/Rules/bill.md", "Trigger: iade, fatura")
        self.assertTrue(matches("İade faturası", branches())["brain/Rules/bill.md"])

    def test_softened_stems_english_and_aliases(self):
        for query, text in (("yedek", "yedeği"), ("ağaç", "ağacı"), ("renk", "rengi"),
                            ("kitap", "kitabı"), ("bake", "baking"), ("baking", "bake"),
                            ("run", "running"), ("ev", "evde"), ("garden", "Aliases: garden")):
            self.put("a.md", text)
            self.assertTrue(ask.search(query), query)

    def test_json_quotes_ok_and_second_run(self):
        out = self.command("plan", "--answers-json", "-", stdin='\ufeff{"name":"A \\"B\\"","topic":"Draft"}')
        self.assertRegex(out, r"^\d+ new files, \d+ changed or moved, \d+ left alone")
        self.assertIn('A "B"', out)
        self.assertIn("Draft", out)
        self.assertNotIn("Create brain/", out)
        self.assertIn("Create brain/", self.command("plan", "--full"))
        with patch("builtins.input", side_effect=["ok"] * 8):
            self.command()
        word = self.text(setup.CHECK)
        out = self.command("apply", "--name", "Seed", "--language", "Türkçe", "--answers", "Technical",
                           "--topic", "Another", "--action", "Show me the plan first")
        self.assertIn("Not applied", out)
        for field in ("name", "language", "answers", "topic", "action"):
            self.assertIn(field, out)
        self.assertEqual(self.text(setup.CHECK), word)
        self.command("apply", "--use", "Study")
        self.assertIn("study.md", self.text("knowledge/index.md"))

    def test_minimal_repair(self):
        original = b'{\r\n  "other": true,\r\n}\r\n'
        p = self.put(setup.SHARED, original)
        with self.assertRaisesRegex(ValueError, r"line (2, column 16|3, column 1)"):
            self.command("detect")
        self.assertIn("Remove", self.command("repair"))
        self.assertEqual(p.read_bytes(), original)
        self.command("repair", "--yes")
        self.assertEqual(p.read_bytes(), original.replace(b",", b""))
        self.assertEqual(p.with_name("settings.json.broken").read_bytes(), original)
        self.command("apply")

    def test_light_upgrade_and_language(self):
        self.command("apply", "--light", "--language", "Türkçe", "--topic", "Taslak")
        self.assertFalse((self.root / "beluga").exists())
        self.assertFalse((self.root / setup.LOCAL).exists())
        path = "brain/Threads/general.md"
        self.assertIn("Açık", self.text(path))
        self.put(path, self.text(path) + "My own line")
        self.command("apply")
        self.assertIn("My own line", self.text(path))
        self.assertNotIn(sys.executable, self.text("AGENTS.md"))
        self.assertTrue((self.root / setup.LOCAL).exists())

    def test_update_refreshes_blocks_and_replaces_only_its_candidates(self):
        self.put("AGENTS.md", "original")
        self.command("apply")
        name = "beluga/guide.md"
        self.put(name, "my guide")
        self.command("update", "--yes")
        self.assertFalse((self.root / (name + ".new")).exists())
        release = self.base / "version"
        shutil.copytree(REPO / "template", release / "template")
        shutil.copytree(REPO / "beluga", release / "beluga")
        with patch.object(setup, "SOURCE", release):
            for v in ("one", "two"):
                (release / name).write_bytes(v.encode())
                (release / "template/AGENTS.md").write_bytes(("new " + v).encode())
                self.command("update", "--yes")
                self.assertIn("new " + v, self.text("AGENTS.md"))
                self.assertIn("original", self.text("AGENTS.md"))
                self.assertEqual(self.text(name + ".new"), v)
                self.assertEqual(self.text(name), "my guide")
            self.put(name, "two")
            self.command("update", "--yes")
            self.assertFalse((self.root / (name + ".new")).exists())

    def test_round_trip_and_restore_command(self):
        for i in range(12):
            self.put(f"own/{i}/a.md", bytes(range(256)))
        for name in (".gitignore", "knowledge/.gitignore", "AGENTS.md", "CLAUDE.md", "knowledge/index.md"):
            self.put(name, b"\xef\xbb\xbfMy text\r\nNo final newline")
        self.put(setup.LOCAL, b'{\r\n    "permissions": {}\r\n}\r\n')
        self.put(setup.SHARED, b'{}')
        self.put("brain/Core.md", "Keep")
        self.put("brain/Threads.md", "Keep this too")
        def snapshot():
            return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        original = snapshot()
        self.command("apply")
        self.assertIn("../own", self.text("knowledge/index.md"))
        self.put("beluga/__pycache__/ask.cpython-313.pyc", b"old")
        out = self.command("remove", "--yes")
        after = snapshot()
        self.assertEqual(original, {p: after[p] for p in original})
        for path in ("beluga", ".claude/agents", ".claude/skills", "knowledge/private"):
            self.assertFalse((self.root / path).exists(), path)
        command = out.split("Restore with ")[1].splitlines()[0]
        args = [a.replace("''", "'") for a in re.findall("'((?:''|[^'])*)'", command)] if os.name == "nt" else shlex.split(command)
        result = subprocess.run(args, cwd=self.base, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.root / setup.MANIFEST).is_file())
        self.assertTrue((self.root / "beluga/ask.py").is_file())

    def test_remove_empty_shells(self):
        self.command("apply")
        self.command("remove", "--yes")
        for p in (setup.LOCAL, ".claude", "CLAUDE.md", "AGENTS.md", ".gitignore", "beluga"):
            self.assertFalse((self.root / p).exists(), p)

    def test_clear_resume_no_bytecode(self):
        self.command("apply")
        config = json.loads(self.text(setup.LOCAL))
        env = os.environ.copy()
        env.pop("PYTHONDONTWRITEBYTECODE", None)
        for source in ("clear", "resume"):
            for hook in config["hooks"]["SessionStart"][0]["hooks"]:
                marker = self.root / (".beluga/startup-" + hook["args"][1] + ".json")
                marker.unlink(missing_ok=True)
                self.cli(*hook["args"], raw=json.dumps({"source": source}).encode(), cwd=self.root, env=env)
                self.assertTrue(marker.exists())
        self.cli("-m", "beluga.undo", "list", cwd=self.root, env=env)
        self.assertFalse(list(self.root.rglob("__pycache__")))

    def test_automatic_answer_edit_new_and_resume(self):
        self.put(setup.MANIFEST, setup.encode({"starters": {"brain/Threads.md": "test"}}))
        p = self.put("brain/Threads/work.md", "- **First**")
        data = {"session_id": "sample", "prompt": "write a note"}
        route(data)
        for name, body, kind in [(str(p), b"- **Second**", "Edit"), ("new.md", b"draft", "Write")]:
            event = dict(data, tool_name=kind, tool_input={"file_path": name}, tool_use_id=kind)
            remind(event)
            self.put(name, body)
            parent(event)
        maintain(True)
        batch = undo.records()[-1]["batch"]
        self.assertEqual(undo.Batch.resume(batch).id, batch)
        self.cli("-B", "-m", "beluga.undo", "last", "--chat", chat_id(data))
        self.assertEqual(p.read_bytes(), b"- **First**")
        maintain(True)
        self.assertIn("First", self.text("brain/Threads.md"))
        self.assertFalse((self.root / "new.md").exists())

    def test_expiry_protects_manual_backups(self):
        self.put("file", b"old")
        for label in ("answer", "manual"):
            b = undo.Batch(label)
            with b.edit("file"):
                self.put("file", "new")
            folder = undo.storage(b.id)
            old = time.time() - 15 * 86400
            os.utime(folder, (old, old))
            undo.expire()
            self.assertEqual(folder.exists(), label == "manual")

    def test_startup_due_open_and_tips(self):
        self.put("brain/Core.md", "# Core")
        self.put("brain/Threads/work.md", "- **Active** Open\n- **Finished** (done)")
        self.put("brain/Journal.md", "\n".join(f"{date.today()+timedelta(days=n)} step{n}" for n in (-15, -1, 14, 15)))
        text = context({})
        for line in ("Past, not marked done", "step-1", "step14", "Active"):
            self.assertIn(line, text)
        for line in ("step-15", "step15", "Open **Finished"):
            self.assertNotIn(line, text)
        self.put("brain/Threads/work.md", "- **Item** Open\n" * 10)
        self.assertEqual(len(startup().splitlines()), 5)
        self.put("beluga/tips.md", (REPO / "beluga/tips.md").read_bytes())
        self.assertIn("Just talk", prompt_tip("what is the check word?"))
        self.assertFalse(prompt_tip("check word"))
        self.assertNotIn("Try asking", startup())
        prompt_tip("no more tips")
        self.assertTrue(json.loads(self.text(".beluga/tips.json"))["off"])

    def test_past_steps_leave_room_for_coming_dates(self):
        # Yesterday's unfinished step vanished without a word.
        day = lambda n: date.today() + timedelta(days=n)
        self.put("brain/Journal.md", "\n".join([f"{day(n)} step{n}" for n in (-9, -3, -2, 1, 2, 3, 4)]
                                               + [f"- [x] {day(-1)} shipped", f"{day(-1)} Bitti sent"]))
        lines = startup().splitlines()
        self.assertEqual([line.rsplit("step")[-1] for line in lines], ["-3", "-2", "1", "2", "3"])

    def test_turkish_long_topic_utf8_console(self):
        self.put("brain/Threads/work.md", "- **İş** " + "ö" * 320)
        text = self.cli("-B", "-m", "beluga.hooks.threads", env=dict(os.environ, PYTHONIOENCODING="cp1252"))
        self.assertIn("İş", text)

    def test_clean_installed_git_tree_and_changed_code(self):
        self.command("apply")
        paths = [(p, None) for p in setup.MANAGED]
        with patch("beluga.check.git_files", return_value=paths):
            self.assertTrue(check.secrets()[0])
        with patch("beluga.check.git_files", return_value=[("beluga/ask.py", b"DB_PASSWORD=fiction")]):
            self.assertFalse(check.secrets()[0])

    def test_manually_changed_block_has_a_suggestion(self):
        self.command("apply")
        name = "AGENTS.md"
        self.put(name, self.text(name).replace("# Working", "# Local changes to working"))
        release = self.base / "edited"
        shutil.copytree(REPO / "template", release / "template")
        shutil.copytree(REPO / "beluga", release / "beluga")
        (release / "template" / name).write_text("New instructions", encoding="utf-8")
        with patch.object(setup, "SOURCE", release):
            self.command("update", "--yes")
        self.assertIn("Local changes", self.text(name))
        self.assertIn("New instructions", self.text(name + ".new"))

    def test_legacy_ledger_recovers_bytes_and_ownership(self):
        old = b'{\r\n    "other": true\r\n}\r\n'
        self.put(setup.LOCAL, old)
        self.command("apply")
        # 0.2 had only these five fields and the original apply ledger.
        obj = json.loads(self.text(setup.MANIFEST))
        record = {k: obj[k] for k in ("root", "hooks", "generation", "files")}
        self.put(setup.MANIFEST, setup.encode(dict(record, version="0.2.0")))
        self.command("update", "--yes")
        self.assertTrue(check.owned("brain/Core.md"))
        self.command("remove", "--yes")
        self.assertEqual((self.root / setup.LOCAL).read_bytes(), old)

    def test_interview_repair_continues_on_yes(self):
        self.put(setup.SHARED, b'{"x":1')
        with patch("builtins.input", side_effect=["yes"] + ["ok"]*8):
            self.assertIn(setup.PROOF, self.command())
        self.assertEqual(self.text(setup.SHARED), '{"x":1}')
        self.assertEqual(self.text(setup.SHARED + ".broken"), '{"x":1')

    def test_two_separate_answers_and_move_cleanup(self):
        p = self.put("a.txt", "first")
        data = {"session_id": "two", "prompt": "edit"}
        for text in ("second", "third"):
            route(data)
            event = dict(data, tool_name="Edit", tool_use_id=text, tool_input={"file_path": str(p)})
            remind(event)
            self.put("a.txt", text)
            parent(event)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(undo.last(chat=chat_id(data)), 0)
            self.assertEqual(self.text("a.txt"), "second")
            self.assertEqual(undo.last(chat=chat_id(data)), 0)
            self.assertEqual(self.text("a.txt"), "first")
            batch = undo.Batch("move")
            batch.move("a.txt", "archive/group/a.txt")
            self.assertEqual(undo.undo(batch.id), 0)
            self.assertFalse((self.root / "archive/group").exists())

    def test_hook_masks_before_returning_context(self):
        from beluga.hooks import handle
        self.put("brain/Core.md", "Şifrem: fiction")
        reply = handle(b"{}", "SessionStart", context)
        self.assertNotIn("fiction", json.dumps(reply))

    def test_every_tip_at_most_one_each_day(self):
        self.put("beluga/tips.md", (REPO / "beluga/tips.md").read_bytes())
        with patch("beluga.hooks.daily.date") as clock:
            clock.today.return_value = date.today()
            self.assertIn("1. Just", prompt_tip("check word"))
            for i in range(1, 13):
                clock.today.return_value = date.today() + timedelta(days=i)
                self.assertIn(f"{i+1}. ", startup())
                self.assertEqual(startup(), "")
            clock.today.return_value = date.today() + timedelta(days=13)
            self.assertEqual(startup(), "")

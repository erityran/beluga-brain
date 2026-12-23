import io
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
from unittest.mock import patch

from brainery import ask
from tests import REPO, Vault


class Search(Vault):
    def test_new_note_immediately_visible(self):
        self.assertEqual(ask.search("quartz"), [])
        self.put("fresh.md", "# Preview\nQuartz appears here.")
        self.assertEqual(ask.search("quartz")[0][0], "fresh.md")

    def test_change_delete(self):
        path = self.put("one.md", "orchard")
        self.assertTrue(ask.search("orchard"))
        path.write_text("violet", encoding="utf-8")
        self.assertFalse(ask.search("orchard"))
        self.assertTrue(ask.search("violet"))
        path.unlink()
        self.assertFalse(ask.search("violet"))

    def test_incremental(self):
        self.put("a.md", "x")
        with closing(ask.connect()) as db:
            self.assertEqual(ask.refresh(db), (1, 1))
            self.assertEqual(ask.refresh(db), (1, 0))

    def test_dictionary(self):
        self.put("policy.md", "The backup runs nightly.")
        self.assertEqual(ask.search("Yedekleme ne zaman?")[0][0], "policy.md")

    def test_folding(self):
        self.assertEqual(list(ask.terms("YAZICI İzin kağıtları build12")),
                         ["yazic", "izin", "kagit", "kagitlari", "build", "12", "build"])

    def test_rare_long_name_beats_common_start(self):
        for n in range(30):
            self.put(f"n{n}.md", "human people humans humanity " * 5)
        self.put("tool.md", "One of many words here is humanizer and nothing else about it.")
        self.assertEqual(ask.search("humanizer")[0][0], "tool.md")

    def test_old_index_is_rebuilt(self):
        self.put("tool.md", "humanizer")
        ask.search("humanizer")
        with closing(ask.connect()) as db, db:
            db.execute("DELETE FROM passages")
            db.execute("PRAGMA user_version = 1")
        self.assertEqual(ask.search("humanizer")[0][0], "tool.md")

    def test_new_dictionary_without_code_changes(self):
        self.put("dictionary.xx-en.txt", "# Skip\nmira : quartz # mineral")
        self.put("note.md", "quartz")
        with patch.object(ask, "__file__", str(self.root / "ask.py")):
            self.assertEqual(ask.search("mira")[0][0], "note.md")

    def test_paths_and_exclusions(self):
        for folder in ("private", "logs", "backups", "node_modules", ".brainery", ".hidden", ".claude"):
            self.put(folder + "/answer.md", "quartz")
        self.put("visible.txt", "quartz")
        self.put("rain/quartz.MD", "gems")
        self.assertEqual([hit[0] for hit in ask.search("quartz")], ["rain/quartz.MD"])

    def test_only_one_result_per_note(self):
        self.put("archive/memo.md", "quartz\n" * 1500)
        self.put("knowledge/memo.md", "quartz\n" * 1500)
        result = ask.search("quartz")
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0][0], "knowledge/memo.md")

    def test_passage_line_numbers(self):
        text = "# Heading\n" + "other\n" * 900 + "quartz\nmore\n"
        self.put("a.md", text)
        path, number, snippet = ask.search("quartz")[0]
        self.assertIn("quartz", snippet)
        self.assertEqual(snippet.splitlines(), text.splitlines()[number - 1:number + 3])

    def test_odd_input(self):
        self.put("answer.md", b"quartz\xff")
        for query in ('"', "'", "*", "a OR b", "NEAR(a b)", "x:y", "-x", "--help",
                      "--refresh x", "🌱", "ve ile için", "x"*5000, "a "*3000, "İ I ı i",
                      "folder\\notes", "[draft 2]", "123", "build12", "$HOME echo %PATH%",
                      "\n\n", ".", "select * from f; drop table f", "şifre", "", "\0",
                      "\ud800", "9"*5000):
            with self.subTest(query=query[:30]), redirect_stdout(io.StringIO()):
                ask.main([query])
        self.assertEqual(ask.search("quartz")[0][0], "answer.md")

    def test_concurrent_queries(self):
        self.put("parallel.md", "quartz")
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(ask.search, ["quartz"] * 24))
        self.assertEqual([r[0][0] for r in results], ["parallel.md"] * 24)

    def test_quick_start_and_no_dictionary(self):
        env = os.environ.copy()
        env.pop("BRAINERY_ROOT", None)
        vault = self.root / "vault"
        shutil.copytree(REPO / "template", vault)
        shutil.copytree(REPO / "brainery", vault / "brainery")
        def run(*args):
            return self.cli("-m", "brainery.ask", *args, cwd=vault, env=env)
        self.assertIn("notes", run("--refresh"))
        self.assertIn("knowledge/backup.md:", run("yedekleme", "ne", "zaman"))
        (vault / "brainery/dictionary.tr-en.txt").unlink()
        self.assertIn("02:00 UTC", run("backup"))
        self.assertIn("No match", run("yedekleme"))
        self.assertTrue((vault / ".brainery/search.db").exists())

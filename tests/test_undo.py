import io
import json
import shutil
import stat
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from brainery import undo
from tests import REPO, Vault

LONG = "/".join(["deep" * 10] * 7) + "/note.md"


class UndoCases(Vault):
    def setUp(self):
        super().setUp()
        # Windows cleanup also needs the extended path for the deep test tree.
        if self._testMethodName.startswith("test_long_"):
            self.addCleanup(shutil.rmtree, undo.native(self.root / LONG.split("/")[0]))
        self.batch = undo.Batch("change")
        self.original = {}

    def snapshot(self):
        base = undo.native(self.root)
        return {p.relative_to(base).as_posix(): p.read_bytes()
                for p in base.rglob("*") if p.is_file() and ".brainery" not in p.parts}

    def start(self, **files):
        for path, data in files.items():
            p = undo.native(self.root / path)
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(data)
        self.original = self.snapshot()

    def edit(self, name, value=b"changed"):
        with self.batch.edit(name):
            undo.native(self.root / name).write_bytes(value)

    def new(self, name):
        self.batch.new(self.put(name, b"created"))

    def reverse(self, expected=0, **kwargs):
        output = io.StringIO()
        with redirect_stdout(output):
            code = undo.undo(self.batch.id, **kwargs)
        self.assertEqual(expected, code, output.getvalue())
        return output.getvalue()

    def check(self):
        self.assertNotEqual(self.snapshot(), self.original)
        self.reverse()
        self.assertEqual(self.snapshot(), self.original)

    def edit_case(self, path, data=b"initial"):
        self.start(**{path: data})
        self.edit(path)
        self.check()

    def test_plain_edit(self):
        self.edit_case("a.md")

    def test_edit_twice(self):
        self.start(a=b"first")
        self.edit("a", b"middle")
        self.edit("a", b"last")
        self.check()
        self.assertEqual({p.read_bytes() for p in undo.storage(self.batch.id).glob("before-*")},
                         {b"middle", b"last"})

    def test_three_edits(self):
        self.start(a=b"first")
        for change in (b"x", b"y", b"z"):
            self.edit("a", change)
        self.check()

    def test_crlf(self):
        self.edit_case("a", b"x\r\ny\r\n")

    def test_empty(self):
        self.edit_case("a", b"")

    def test_binary(self):
        self.edit_case("a.bin", bytes(range(256)) * 50)

    def test_unicode(self):
        self.edit_case("🌿 ç/雨.md")

    def test_brackets(self):
        self.edit_case("[draft 1]/a.md")

    def test_long_edit(self):
        self.edit_case(LONG)

    def test_long_move(self):
        self.start(a=b"a", **{LONG: b"keep"})
        self.batch.move("a", LONG + ".x")
        self.check()

    def test_move(self):
        self.start(**{"a/b": b"x"})
        self.batch.move("a/b", "c/d")
        self.check()

    def test_folder_move(self):
        self.start(**{"a/b": b"x", "a/c/d": b"y"})
        with self.assertRaises(ValueError):
            self.batch.move("a", "z/a")
        self.assertEqual(self.snapshot(), self.original)

    def test_move_over_file(self):
        self.start(a=b"1", b=b"2")
        self.batch.move("a", "b")
        self.assertEqual((self.root / "b").read_bytes(), b"1")
        self.check()

    def test_move_into_folder(self):
        self.start(a=b"1", **{"dir/b": b"2"})
        self.batch.move("a", "dir")
        self.assertTrue((self.root / "dir/a").exists())
        self.check()

    def test_move_into_folder_over_file(self):
        self.start(a=b"1", **{"dir/a": b"2"})
        self.batch.move("a", "dir")
        self.check()

    def test_empty_destination_folder(self):
        self.start(a=b"1")
        (self.root / "empty").mkdir()
        self.batch.move("a", "empty")
        self.check()
        self.assertTrue((self.root / "empty").is_dir())

    def test_chain(self):
        self.start(a=b"1")
        self.batch.move("a", "b")
        self.batch.move("b", "c")
        self.check()

    def test_swap(self):
        self.start(a=b"1", b=b"2")
        for source, target in [("a", "t"), ("b", "a"), ("t", "b")]:
            self.batch.move(source, target)
        self.check()

    def test_edit_move(self):
        self.start(a=b"1")
        self.edit("a")
        self.batch.move("a", "b")
        self.check()

    def test_move_edit(self):
        self.start(a=b"1")
        self.batch.move("a", "b")
        self.edit("b")
        self.check()

    def test_new(self):
        self.start(a=b"keep")
        self.new("n")
        self.check()
        self.assertEqual(next(undo.storage(self.batch.id).glob("removed-*")).read_bytes(), b"created")

    def test_new_then_edit(self):
        self.new("n")
        self.edit("n")
        self.check()

    def test_edit_delete(self):
        self.start(a=b"1")
        with self.batch.edit("a"):
            (self.root / "a").unlink()
        self.check()

    def test_missing_parent(self):
        self.start(**{"s/a": b"1", "s/b": b"2"})
        with self.batch.edit("s/a"), self.batch.edit("s/b"):
            shutil.rmtree(self.root / "s")
        self.check()

    def test_prepend(self):
        self.start(a=b"x\r\ny")
        self.batch.prepend("a", "first")
        self.assertEqual((self.root / "a").read_bytes(), b"first\r\nx\r\ny")
        self.check()

    def test_prepend_duplicate(self):
        self.start(a=b"top\nx\ntop\n")
        self.batch.prepend("a", "top")
        self.check()

    def test_prepend_bom(self):
        self.start(a=b"\xef\xbb\xbfx\n")
        self.batch.prepend("a", "top")
        self.assertTrue((self.root / "a").read_bytes().startswith(b"\xef\xbb\xbftop\n"))
        self.check()

    def test_read_only(self):
        self.start(a=b"1")
        path = self.root / "a"
        self.edit("a", b"2")
        path.chmod(0o444)
        self.reverse(expected=2)
        self.assertEqual(path.read_bytes(), b"2")
        self.assertFalse(path.stat().st_mode & stat.S_IWRITE)

    def test_many_files(self):
        self.start(**{f"dir/{i}": str(i).encode() for i in range(200)})
        for name in self.original:
            self.edit(name)
        self.check()

    def test_same_timestamp(self):
        self.start(a=b"1")
        with patch("brainery.undo.datetime") as clock:
            clock.now.return_value.strftime.return_value = "fixed"
            self.batch = undo.Batch("same")
            self.edit("a")
            other = undo.Batch("same")
        self.assertNotEqual(other.id, self.batch.id)
        self.check()

    def test_manual_change_preserved(self):
        self.start(a=b"1")
        self.edit("a")
        self.put("a", "manual")
        self.reverse(expected=2)
        self.assertEqual((self.root / "a").read_bytes(), b"manual")
        self.reverse(force="a")
        saved = undo.records()[-1]["recovery"]
        self.assertEqual((undo.storage(self.batch.id) / saved).read_bytes(), b"manual")

    def test_reuse_path(self):
        self.start(a=b"1")
        self.edit("a")
        self.batch.move("a", "b")
        self.new("a")
        self.edit("a")
        self.check()

    def test_overwrite_twice(self):
        self.start(a=b"1", b=b"2", c=b"3")
        self.batch.move("a", "c")
        self.batch.move("b", "c")
        self.check()

    def test_case_only(self):
        self.start(**{"Note.md": b"1"})
        self.batch.move("Note.md", "note.md")
        self.assertIn("note.md", self.snapshot())
        self.check()

    def test_external_move(self):
        self.start(a=b"1")
        (self.root / "a").rename(self.root / "b")
        self.batch.record_move("a", "b")
        self.check()

    def test_dry_run_and_repeat(self):
        self.start(a=b"1")
        self.edit("a")
        before = self.snapshot()
        self.reverse(dry_run=True)
        self.assertEqual(before, self.snapshot())
        self.check()
        self.reverse(expected=1)

    def test_conflict_and_retry(self):
        self.start(a=b"1", b=b"2", c=b"3")
        self.edit("c")
        self.edit("a")
        self.batch.move("a", "b")
        self.put("a", b"unrelated")
        self.reverse(expected=2)
        self.assertEqual(self.snapshot(), {"a": b"unrelated", "b": b"changed", "c": b"3"})
        (self.root / "a").unlink()
        self.check()

    def test_missing_move_target(self):
        self.start(a=b"1")
        self.batch.move("a", "b")
        (self.root / "b").unlink()
        self.reverse(expected=2)

    def test_torn_line(self):
        self.start(a=b"1")
        self.edit("a")
        with (self.root / ".brainery/ledger.jsonl").open("ab") as log:
            log.write(b"\xff{\n")
        with redirect_stderr(io.StringIO()) as warning:
            self.check()
        self.assertIn("invalid ledger line", warning.getvalue())

    def test_missing_final_newline(self):
        self.start(a=b"1")
        with (self.root / ".brainery/ledger.jsonl").open("ab") as log:
            log.write(b'{"partial"')
        self.edit("a")
        with redirect_stderr(io.StringIO()):
            self.check()
            self.reverse(expected=1)

    def test_missing_overwrite_backup(self):
        self.start(a=b"1", b=b"2")
        self.batch.move("a", "b")
        backup = next(undo.storage(self.batch.id).glob("original-*"))
        backup.unlink()
        self.reverse(expected=2)
        self.assertEqual(self.snapshot(), {"b": b"1"})

    def test_changed_first_line(self):
        self.start(a=b"top\nx")
        self.batch.prepend("a", "added")
        self.put("a", b"another\nadded\ntop\nx")
        self.reverse(expected=2)
        self.assertEqual((self.root / "a").read_bytes(), b"another\nadded\ntop\nx")

    def test_later_batch_warning(self):
        self.start(a=b"1")
        self.edit("a")
        later = undo.Batch("later")
        with later.edit("a"):
            self.put("a", "new")
        self.assertIn(later.id, self.reverse(expected=2, dry_run=True))

    def test_reject_escape(self):
        for path in ("../outside", self.base / "outside", ".brainery/ledger.jsonl", "."):
            with self.subTest(path=path), self.assertRaises(ValueError):
                with self.batch.edit(path):
                    self.fail("unsafe path")

    def test_cli(self):
        self.start(a=b"1")
        self.edit("a")
        args = ("-m", "brainery.undo")
        self.assertIn(self.batch.id, self.cli(*args, "list"))
        self.assertIn("edit", self.cli(*args, "show", self.batch.id))
        self.cli(*args, "undo", self.batch.id)
        self.assertEqual(self.original, self.snapshot())


class Writers(Vault):
    def test_twelve_parallel_jobs(self):
        code = """
from brainery.undo import Batch
import sys
batch = Batch("same", sys.argv[1])
for i in range(60):
    batch.record_move("x/" + "ü"*100 + str(i), "y/" + "ğ"*100 + str(i))
"""
        jobs = [subprocess.Popen([sys.executable, "-c", code, str(i)], cwd=REPO,
                                 stderr=subprocess.PIPE) for i in range(12)]
        try:
            for job in jobs:
                _, errors = job.communicate(timeout=90)
                self.assertEqual(job.returncode, 0, errors)
        finally:
            for job in jobs:
                if job.poll() is None:
                    job.kill()
                job.communicate()
        raw = (self.root / ".brainery/ledger.jsonl").read_bytes().splitlines()
        self.assertEqual(len(raw), 12 * 61)
        rows = [json.loads(line) for line in raw]
        ids = {r["batch"] for r in rows if r["op"] == "start"}
        self.assertEqual(len(ids), 12)
        for batch in ids:
            self.assertEqual({r["path"] for r in rows if r["batch"] == batch and r["op"] == "move"},
                             {"x/" + "ü"*100 + str(i) for i in range(60)})

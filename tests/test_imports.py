import io
import json
import os
import zipfile
from contextlib import redirect_stdout
from pathlib import PurePosixPath
from unittest.mock import patch

from brainery import imports, setup, undo
from tests import Vault


class History(Vault):
    def message(self, text, stamp=1, **extra):
        return json.dumps(dict(type="user", timestamp=stamp,
                               message={"role": "user", "content": text}, **extra))

    def test_claude_selection_privacy_and_order(self):
        rows = [self.message("older"), self.message([{"type": "text", "text": "newest"}], 2),
                self.message("side", isSidechain=True), self.message("meta", isMeta=True),
                self.message([{"type": "tool_result", "content": "result"}]),
                self.message("api_key=hidden password: 'keep out' sk-" + "abcdefg"),
                '{"type":"assistant","message":{"content":"reply"}}',
                "broken", "null", '{"type":"future"}']
        self.put("config/projects/first/chat.jsonl", "\n".join(rows))
        for name in ("subagents/a", "agent-helper", "helpers/chat", "helper-fake"):
            self.put(f"config/projects/first/{name}.jsonl", self.message("unwanted"))
        self.put("config/projects/second/chat.jsonl", self.message("other project"))
        with patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.root / "config")):
            groups = imports.scan("claude")
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0].count, 1)
        self.assertEqual(groups[0].unknown, 3)
        self.assertEqual(groups[0].skipped, 4)
        self.assertIn("tokens", groups[0].summary())
        self.assertFalse(imports.extract(groups, "")[0])
        result, omitted = imports.extract(groups, "1")
        self.assertEqual(omitted, 0)
        text = "\n".join(result)
        self.assertLess(text.index("newest"), text.index("older"))
        self.assertEqual(text.count("[masked]"), 3)
        for secret in ("hidden", "keep out", "abcdefg", "unwanted", "reply", "other project", "result", "meta", "side"):
            self.assertNotIn(secret, text)

    def test_cap_across_groups(self):
        for i in range(2):
            self.put(f"chats/group{i}/chat.jsonl", self.message("🐦" * 60000))
        groups = imports.scan("claude", self.root / "chats")
        for cap in [1, 100, 30000]:
            result, omitted = imports.extract(groups, "all", cap)
            self.assertLessEqual(sum(len(row) + 1 for row in result), cap * 3)
            self.assertGreater(omitted, 0)
        self.assertEqual(imports.CAP, 8000)
        with self.assertRaises(ValueError):
            imports.extract(groups, "1", 0)

    def test_chatgpt_zip_and_duplicate_titles(self):
        def chat(value):
            def message(role, text):
                return {"message": {"author": {"role": role}, "create_time": 1,
                                    "content": {"parts": [text, {"type": "file"}]}}}
            return {"title": "Same", "mapping": {"a": message("user", value),
                    "b": message("assistant", "answer"), "c": message("tool", "result")}}
        data = json.dumps([chat("one"), chat("two password=hidden")])
        self.put("export/deep/path/conversations-1.json", data)
        zipped = self.root / "chats.zip"
        with zipfile.ZipFile(zipped, "w") as archive:
            archive.writestr("more/paths/conversations.json", data)
            archive.writestr("private/conversations.json", data)
        for path in (zipped, self.root / "export"):
            groups = imports.scan("chatgpt", path)
            self.assertEqual([g.title for g in groups], ["Same", "Same"])
            text = "\n".join(imports.extract(groups, "2")[0])
            self.assertIn("two [masked]", text)
            for value in ["one", "answer", "result", "hidden"]:
                self.assertNotIn(value, text)

    def test_read_only_notes(self):
        p = self.put("notes/README.md", "Read first")
        self.put("notes/sub/data.md", "# Heading\nText")
        self.put("notes/private/data.md", "Never")
        groups = imports.scan("notes", p.parent)
        self.assertEqual(len(groups), 2)
        text = "\n".join(imports.extract(groups, "all")[0])
        self.assertLess(text.index("Read first"), text.index("Heading"))
        self.assertNotIn("Never", text)
        self.assertNotIn("you said this", text)
        self.assertIn("your note", text)
        self.assertEqual(p.read_bytes(), b"Read first")
        with self.assertRaises(ValueError):
            imports.scan("notes", p.parent / "private")

    def test_system_folder_of_a_mac_is_not_a_private_folder(self):
        # The first run on a Mac refused every import: /tmp and /var are links into /private there.
        for platform, path, expected in (("darwin", "/private/var/folders/x/notes", True),
                                         ("darwin", "/private/tmp/export/private/a.md", False),
                                         ("darwin", "/Users/maya/Private/a.md", False),
                                         ("linux", "/private/a.md", False)):
            with self.subTest(path=path), patch.object(imports.sys, "platform", platform):
                self.assertEqual(imports.allowed(PurePosixPath(path)), expected)

    def test_save_requires_selection_and_is_undoable(self):
        items = ["[chat | 2026-01-02 | you said this] short answers",
                 "[chat | unknown | my guess] longer answers"]
        with redirect_stdout(io.StringIO()):
            setup.save_items(items, "stop")
        self.assertFalse(list(self.root.iterdir()))
        with self.assertRaises(ValueError):
            setup.main(["import", "save", "--target", str(self.root)])
        with redirect_stdout(io.StringIO()):
            setup.save_items(items, "said")
            note = next((self.root / "knowledge/imported").glob("*.md"))
            text = note.read_text("utf-8")
            self.assertIn("from old material, not checked", text)
            self.assertIn("short answers", text)
            self.assertNotIn("longer answers", text)
            self.assertFalse((self.root / "brain/Rules.md").exists())
            self.assertEqual(undo.undo(undo.records()[-1]["batch"]), 0)
            self.assertFalse(note.exists())

    def test_cli_scan_extract(self):
        self.put("chats/project/one.jsonl", self.message("fresh text " * 1000))
        def run(action):
            out = io.StringIO()
            with redirect_stdout(out):
                setup.main(["import", action, "--source", "claude", "--path", str(self.root / "chats"),
                            "--target", str(self.root), "--select", "1", "--cap", "80"])
            return out.getvalue()
        self.assertNotIn("fresh text", run("scan"))
        result = run("extract")
        self.assertIn("fresh text", result)
        self.assertIn("shortened", result)
        self.assertFalse((self.root / ".brainery").exists())

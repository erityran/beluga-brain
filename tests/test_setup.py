import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from brainery import ask, check, setup, undo
from brainery.hooks.route import branches, matches
from brainery.triggers import CASES
from tests import REPO, Vault


class Setup(Vault):
    def command(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            setup.main([*args, "--target", str(self.root)])
        return out.getvalue()

    def snapshot(self, *folders):
        result = {}
        for name in folders:
            path = self.root / name
            for p in [path] if path.is_file() else path.rglob("*"):
                if p.is_file():
                    result[p.relative_to(self.root).as_posix()] = p.read_bytes()
        return result

    def test_defaults_interactive(self):
        out = self.cli("brainery/setup.py", "--target", str(self.root), raw=b"\n" * 8)
        self.assertIn(setup.PROOF, out)
        self.assertIn("No name needed", (self.root / "brain/Core.md").read_text("utf-8"))
        self.assertTrue((self.root / "knowledge/private").is_dir())
        self.assertIn("/private/", (self.root / "knowledge/.gitignore").read_text("utf-8"))
        record = json.loads((self.root / setup.MANIFEST).read_bytes())
        self.assertEqual(set(record["files"]), set(setup.MANAGED))
        for name, value in record["files"].items():
            self.assertEqual(setup.digest((self.root / name).read_bytes()), value)
        self.assertNotIn(json.loads((self.root / setup.CHECK).read_bytes())["word"], out)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_git_bash_path(self):
        # Git Bash did not translate a path with an apostrophe: the whole brain landed in C:\\c\\Users.
        self.assertEqual(setup.folder("/c/Users/me/Ali's notes"), Path("C:/Users/me/Ali's notes"))
        self.assertEqual(setup.folder("/d"), Path("D:/"))
        self.assertEqual(setup.folder("//server/share"), Path("//server/share"))

    def test_all_changed(self):
        answers = ["Français", "2", "🌱", "3", "3", "2", "2", "Draft", "yes", "next week", "2,3,4", "1"]
        with patch("builtins.input", side_effect=answers), patch.object(setup, "material") as material:
            self.command()
        self.assertEqual([call.args[0] for call in material.call_args_list], ["claude", "chatgpt", "notes"])
        core = (self.root / "brain/Core.md").read_text("utf-8")
        for value in ["Français", "🌱", "Technical"]:
            self.assertIn(value, core)
        self.assertIn("plan first", (self.root / "brain/Rules.md").read_text("utf-8").splitlines()[0])
        self.assertIn("**Draft**", (self.root / "brain/Threads/work.md").read_text("utf-8"))
        self.assertNotIn("Draft", (self.root / "brain/Journal.md").read_text("utf-8"))  # "next week" is no date
        self.assertIn("work.md", (self.root / "knowledge/index.md").read_text("utf-8"))
        self.assertTrue(check.triggers()[0])

    def test_read_only_preview_and_cancel(self):
        for command in ("detect", "plan"):
            self.command(command)
        with patch("builtins.input", side_effect=[""] * 7 + ["3"]):
            self.command()
        self.assertFalse(list(self.root.iterdir()))

    def test_invalid_settings_stop_before_writes(self):
        for name in [setup.LOCAL, setup.SHARED]:
            for data in [b"{", b"[]", b'{"hooks": {"broken": 3}}']:
                p = self.put(name, data)
                before = self.snapshot(".")
                with self.assertRaises(ValueError):
                    self.command("apply")
                self.assertEqual(before, self.snapshot("."))
                p.unlink()

    def test_existing_vault_and_removal(self):
        own = {"type": "command", "command": "custom"}
        obj = {"permissions": {"allow": []}, "hooks": {"SessionStart": [{"hooks": [own]}]}}
        settings = self.put(setup.SHARED, json.dumps(obj))
        local = self.put(setup.LOCAL, json.dumps(obj))
        agents = self.put("AGENTS.md", b"\xef\xbb\xbfOriginal\r\n")
        claude = self.put("CLAUDE.md", "Keep this too")
        self.put("brain/Core.md", b"keep my core\r\n")
        self.put("knowledge/index.md", b"index\r\n")
        self.put("knowledge/private/data.md", b"private phrase")
        self.command("apply")
        self.command("apply")
        self.assertEqual(settings.read_bytes(), json.dumps(obj).encode())
        for p in [agents, claude]:
            self.assertEqual(p.read_bytes().count(b"<!-- brainery:begin -->"), 1)
        self.assertEqual((self.root / "brain/Core.md").read_bytes(), b"keep my core\r\n")
        config = json.loads(local.read_bytes())
        self.assertEqual(len(config["hooks"]["SessionStart"]), 2)
        config["hooks"]["SessionStart"][1]["hooks"].append(own)
        local.write_bytes(setup.encode(config))
        user = self.snapshot("brain", "knowledge")
        custom = self.put("brainery/guide.md", "mine")
        self.command("remove", "--yes")
        user.pop("knowledge/.gitignore")
        user.pop("knowledge/setup-check.md")
        user["knowledge/index.md"] = b"index\r\n"
        self.assertEqual(user, self.snapshot("brain", "knowledge"))
        self.assertEqual(custom.read_bytes(), b"mine")
        self.assertEqual(agents.read_bytes(), b"\xef\xbb\xbfOriginal\r\n")
        self.assertEqual(claude.read_bytes(), b"Keep this too")
        obj["hooks"]["SessionStart"].append({"hooks": [own]})
        self.assertEqual(json.loads(local.read_bytes()), obj)
        self.assertTrue(list((self.root / ".brainery-removed").glob("*/brainery/ask.py")))

    def test_only_agents(self):
        self.put("AGENTS.md", "keep me")
        self.command("apply")
        self.assertIn("@AGENTS.md", (self.root / "CLAUDE.md").read_text("utf-8"))
        self.assertTrue((self.root / "AGENTS.md").read_bytes().startswith(b"keep me"))

    def test_update_and_undo(self):
        self.command("apply")
        self.put("brain/Rules.md", b"mine\r\n")
        self.put("knowledge/note.md", b"mine\n")
        path = self.put("brainery/guide.md", "edited")
        user = self.snapshot("brain", "knowledge", "AGENTS.md", "CLAUDE.md")
        original = setup.source
        def incoming(name):
            return b"new version\n" if name == "brainery/VERSION" else original(name)
        before = (self.root / setup.MANIFEST).read_bytes()
        with patch.object(setup, "source", incoming):
            self.command("update", "--yes")
        self.assertEqual(path.read_bytes(), b"edited")
        self.assertFalse(path.with_suffix(".md.new").exists())
        self.assertEqual((self.root / "brainery/VERSION").read_bytes(), b"new version\n")
        self.assertEqual(user, self.snapshot("brain", "knowledge", "AGENTS.md", "CLAUDE.md"))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(undo.undo(undo.records()[-1]["batch"]), 0)
        self.assertEqual((self.root / setup.MANIFEST).read_bytes(), before)
        self.assertFalse(path.with_suffix(".md.new").exists())
        self.assertEqual((self.root / "brainery/VERSION").read_bytes(), original("brainery/VERSION"))

    def test_written_hooks_and_checks(self):
        self.root = self.base / "iş 🌱 雨"
        self.command("apply", "--language", "日本語")
        self.put("brain/Rules.md", "Keep this\nOff: B1\nOff: B4\n")
        self.put("knowledge/orphan.md", "# Missing link")
        env = dict(os.environ, BRAINERY_ROOT=str(self.base))
        config = json.loads((self.root / setup.LOCAL).read_bytes())
        outputs = {}
        for event, groups in config["hooks"].items():
            for hook in groups[0]["hooks"]:
                self.assertEqual(hook["command"], sys.executable)
                data = dict(hook_event_name=event, cwd=str(self.root), prompt="record a decision",
                            tool_name="Write", tool_input={"file_path": "knowledge/orphan.md"})
                result = subprocess.run([hook["command"], *hook["args"]], input=json.dumps(data).encode(),
                                        capture_output=True, cwd=self.root, env=env, check=True, timeout=15)
                text = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
                self.assertLess(len(text), 9500)
                outputs[hook["args"][1]] = text
        word = json.loads((self.root / setup.CHECK).read_bytes())["word"]
        self.assertIn(word, outputs["context"])
        self.assertIn("日本語", outputs["context"])
        self.assertIn("Keep this", outputs["rules"])
        self.assertIn("B1.", outputs["base"])
        self.assertNotIn("B4.", outputs["base"])
        self.assertIn("writing.md", outputs["route"])
        self.assertIn("Parent", outputs["parent"])
        self.assertIn("language", outputs["remind"])
        (self.root / "knowledge/orphan.md").unlink()
        report = self.cli("-m", "brainery.check", cwd=self.root)
        self.assertEqual(len(report.splitlines()), 6)
        self.assertEqual(report.count(" OK "), 6)
        self.assertNotIn(word, report)
        (self.root / ".brainery/startup-base.json").unlink()
        with self.assertRaises(subprocess.CalledProcessError) as error:
            self.cli("-m", "brainery.check", cwd=self.root)
        self.assertEqual(error.exception.returncode, 1)
        self.assertIn(b"base startup missing", error.exception.stdout)

    def test_health_failures(self):
        self.put(setup.MANIFEST, setup.encode({"starters": dict.fromkeys([
            "knowledge/a.md", "knowledge/b.md", "brain/Rules/big.md", "brainery/rules/writing.md"])}))
        self.put("knowledge/a.md", "Parent: [b](b.md)")
        self.put("knowledge/b.md", "Parent: [a](a.md)")
        self.assertFalse(check.parents()[0])
        self.put("knowledge/b.md", "Parent: [x](missing.md)")
        self.assertFalse(check.links()[0])
        self.put("brain/Rules/big.md", "a" * 10000)
        self.assertFalse(check.sizes()[0])
        self.assertFalse(check.triggers()[0])

    def test_private_and_retention(self):
        config = self.base / "config"
        settings = config / "settings.json"
        with patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(config)):
            with self.assertRaises(ValueError):
                self.command("retention", "90")
            self.assertFalse(settings.exists())
            config.mkdir()
            settings.write_bytes(b'{"cleanupPeriodDays":45,"other":true}')
            self.command("retention", "90", "--yes")
            self.assertEqual(json.loads(settings.read_bytes())["cleanupPeriodDays"], 90)
            self.command("retention", "restore", "--yes")
            self.assertEqual(json.loads(settings.read_bytes()), {"cleanupPeriodDays": 45, "other": True})
        name = "knowledge/private/hidden.md"
        self.put(name, "hidden")
        self.assertFalse(ask.search("hidden"))
        with self.assertRaises(ValueError):
            with undo.Batch("privacy").edit(name):
                self.fail("private")

    def test_all_shipped_triggers(self):
        shutil.copytree(REPO / "template", self.root, dirs_exist_ok=True)
        shutil.copytree(REPO / "brainery/rules", self.root / "brainery/rules")
        catalog = branches()
        self.assertEqual({name.split("/")[-1][:-3] for name, b in catalog.items() if any(b.tags.values())},
                         set(CASES))
        for key, (yes, no) in CASES.items():
            self.assertEqual((len(yes), len(no)), (3, 3))
            name = next(p for p in catalog if p.endswith("/" + key + ".md"))
            for prompt in yes + no:
                with self.subTest(branch=name, prompt=prompt):
                    self.assertEqual(bool(matches(prompt, catalog).get(name)), prompt in yes)

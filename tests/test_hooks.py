import json
import os
import shlex
import shutil

from brainery.hooks import LIMIT, handle
from brainery.hooks.context import context
from brainery.hooks.parent import parent
from brainery.hooks.remind import remind
from brainery.hooks.route import branches, matches, route
from brainery.hooks.rules import rules
from brainery.hooks.run import HANDLERS
from brainery.hooks.threads import maintain
from tests import REPO, Vault

NOTES = "brain/Rules/Notes.md"
RELEASE = "brain/Rules/Release.md"
PRODUCT = "brain/Threads/Product.md"


class Hooks(Vault):
    def setUp(self):
        super().setUp()
        shutil.copytree(REPO / "template", self.root, dirs_exist_ok=True)
        shutil.copytree(REPO / "examples", self.root, dirs_exist_ok=True)
        self.put(".brainery/manifest.json", json.dumps({"starters": {"brain/Threads.md": "test"}}))
        shutil.copyfile(self.root / "hooks.json", self.root / ".claude/settings.json")

    def test_trigger_messages(self):
        catalog = branches()
        messages = [
            ("Let's deploy", {RELEASE: True}),
            ("DEPLOYMENT", {RELEASE: True}),
            ("Please redeploy", {}),
            ("Check the release", {RELEASE: False}),
            ("release package", {RELEASE: True}),
            ("Release notes", {NOTES: False}),
            ("version   bump", {RELEASE: True}),
            ("ship it!", {RELEASE: True}),
            ("ship it later", {}),
            ("  SHIP IT...  ", {RELEASE: True}),
            ("one note", {NOTES: False}),
            ("notebook", {}),
            ("noteworthy", {}),
            ("organize the index and notes", {NOTES: True}),
            ("reorganize the index", {NOTES: True}),
            ("noted", {NOTES: False}),
            ("an orphaned file", {NOTES: True}),
            ("tidy up?", {NOTES: True}),
            ("please tidy up", {}),
            ("add a parent link", {NOTES: True}),
            ("I want a preview", {PRODUCT: False}),
            ("export the preview", {PRODUCT: True}),
            ("sample\noutput", {PRODUCT: True}),
            (".csv", {PRODUCT: True}),
            ("csvtool", {}),
            ("CSV rollout", {RELEASE: True, PRODUCT: True}),
            ("describe the view", {}),
            ("<task-notification>deploy</task-notification>", {}),
            ("[SYSTEM NOTIFICATION] deploy", {}),
            ('<agent-message from="tool">[Subagent] deploy', {}),
            ('<agent-message from="tool">deploy', {RELEASE: True}),
            ("<system-reminder>deploy</system-reminder>hi", {}),
            ("<system-reminder>deploy</system-reminder>csv", {PRODUCT: True}),
            ("nothing here " * 4000, {}),
        ]
        for prompt, expected in messages:
            with self.subTest(prompt=prompt[:60]):
                self.assertEqual(matches(prompt, catalog), expected)

    def test_nested_and_ignored_details(self):
        child = "brain/Rules/Notes/Links.md"
        self.put(child, "Strong: backlink\n")
        self.put("brain/Threads/details/Hidden.md", "Strong: backlink\n")
        self.assertEqual(list(matches("backlinks", branches())), [NOTES, child])
        text = route({"prompt": "backlink"})
        self.assertLess(text.index(NOTES), text.index(child))

    def test_overlapping_prefixes(self):
        self.put("brain/Rules/Extra.md", "Trigger: graph, graphic\n")
        self.assertEqual(matches("graphics", branches()), {"brain/Rules/Extra.md": False})

    def test_session(self):
        data = {"session_id": "../unsafe", "prompt": "release"}
        self.assertIn("Possible match", route(data))
        self.assertFalse(route(data))
        data["prompt"] = "deploy"
        self.assertIn("# Release checks", route(data))
        self.assertIn("Already loaded", route(data))
        self.assertIn("# Release checks", route(dict(data, session_id="other")))
        self.assertFalse((self.root / ".brainery/unsafe.json").exists())

    def test_priority_and_retry(self):
        for name in ("Large", "Small"):
            self.put(f"brain/Rules/{name}.md", f"Strong: launch\n# {name}\n" + "x" * (5000 if name == "Large" else 4500))
        data = {"prompt": "large launch", "session_id": "budget"}
        text = route(data)
        self.assertIn("# Large", text)
        self.assertNotIn("# Small", text)
        self.assertIn("Read brain/Rules/Small.md", text)
        data["prompt"] = "continue"
        self.assertIn("# Small", route(data))
        self.assertFalse(route(data))

    def test_budget_includes_pointers(self):
        for i in range(140):
            self.put(f"brain/Rules/branch-{i}.md", "Strong: many\n" + "b"*1100)
        self.assertLessEqual(len(route({"prompt": "many"})), LIMIT)

    def test_oversize_rule(self):
        self.put("brain/Rules.md", "z"*20000)
        text = rules({"cwd": str(self.root)})
        self.assertLessEqual(len(text), LIMIT)
        self.assertIn("Truncated", text)

    def test_context_scope(self):
        data = {"cwd": str(self.root / "brain")}
        self.assertIn("# Core", context(data))
        self.assertFalse(rules(data))
        for name in ("context", "rules", "route"):
            self.assertIsNone(handle(json.dumps({"cwd": str(self.base), "prompt": "deploy"}).encode(),
                                     *HANDLERS[name]))

    def test_parent(self):
        name = "knowledge/🍃.md"
        data = {"tool_name": "Write", "tool_input": {"file_path": name}}
        self.put(name, "# Leaf")
        self.assertIn("Parent", parent(data))
        self.put(name, "# Leaf\n> Parent: [Index](index.md)")
        self.assertFalse(parent(data))
        self.put(name, "\n"*15 + "Parent: [Index](index.md)")
        self.assertTrue(parent(data))
        self.assertFalse(parent(dict(data, tool_input={"file_path": "knowledge/index.md"})))

    def test_reminder_once(self):
        data = {"tool_name": "Edit", "session_id": "writing", "tool_input": {"file_path": NOTES}}
        self.assertIn("brain/Core.md", remind(data))
        self.assertFalse(remind(data))

    def test_thread_index(self):
        self.put(PRODUCT, "# Area\nTrigger: draft\n- **Draft** " + "x"*301 + "\n- **More** (done)\n")
        path = self.root / "brain/Threads.md"
        old = path.read_bytes()
        self.assertEqual(len(maintain()), 3)
        self.assertEqual(path.read_bytes(), old)
        self.assertEqual(len(maintain(write=True)), 2)
        self.assertIn("Draft (+1)", path.read_text("utf-8"))
        self.put("brain/Threads.md", "# Custom\n- Keep this")
        self.assertIn("markers", maintain(write=True)[-1])
        self.assertIn("Keep this", path.read_text("utf-8"))

    def test_stray_topic_is_preserved(self):
        path = self.root / "brain/Threads.md"
        extra = "- **Draft** Keep this until the area is chosen."
        original = path.read_bytes().replace(b"<!-- brainery:end -->",
                                             extra.encode() + b"\n<!-- brainery:end -->")
        path.write_bytes(original)
        self.assertIn("handwritten", maintain(write=True)[-1])
        self.assertEqual(path.read_bytes(), original)

    def test_odd_input(self):
        raw = [b"", b"null", b"[]", b"5", b'"x"', b'{"prompt":', b"\xff\x80", b"\xef\xbb\xbf{}",
               b'{"prompt":"\\ud83d"}', b"["*1500 + b"]"*1500]
        for value in [None, [], [1], {}, 42, "nul\0path", "🍃", "../escape", "x"*5000]:
            for key in ("session_id", "cwd", "prompt", "tool_input", "tool_name", "agent_id"):
                raw.append(json.dumps({"tool_name": "Write", "prompt": "deploy", key: value}).encode())
            raw.append(json.dumps({"tool_name": "Write", "tool_input": {"file_path": value}}).encode())
        for prompt in ["deploy " * 30000, "(" * 100000, "\n"*20000 + "csv", "(((a+)+)+$ **", "🌱"*500]:
            raw.append(json.dumps({"prompt": prompt}).encode())
        for name, (event, callback) in HANDLERS.items():
            for item in raw:
                with self.subTest(name=name, item=item[:50]):
                    result = handle(item, event, callback)
                    if result:
                        output = json.loads(json.dumps(result))["hookSpecificOutput"]
                        self.assertEqual(output["hookEventName"], event)
                        self.assertLessEqual(len(output["additionalContext"]), LIMIT)

    def test_settings_commands_in_fresh_vault(self):
        shutil.copytree(REPO / "brainery", self.root / "brainery")
        env = os.environ.copy()
        env.pop("BRAINERY_ROOT", None)
        config = json.loads((self.root / ".claude/settings.json").read_text("utf-8"))
        self.put("knowledge/new.md", "# Missing link")
        seen = set()
        for event, groups in config["hooks"].items():
            payload = {"hook_event_name": event, "cwd": str(self.root), "prompt": "deploy",
                       "tool_name": "Write", "tool_input": {"file_path": "knowledge/new.md"}}
            for group in groups:
                for hook in group["hooks"]:
                    executable, *args = shlex.split(hook["command"])
                    self.assertEqual(executable, "PY")
                    seen.add(args[-1])
                    raw = b"\xef\xbb\xbf" + json.dumps(payload).encode()
                    response = self.cli(*args, raw=raw, cwd=self.root, env=env)
                    output = json.loads(response)["hookSpecificOutput"]
                    self.assertEqual(output["hookEventName"], event)
                    self.assertTrue(output["additionalContext"])
                    self.assertEqual(self.cli(*args, raw=b"{", cwd=self.root, env=env), "")
        self.assertEqual(seen, HANDLERS.keys())

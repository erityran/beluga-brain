"""The experiments must fail safe: on any doubt the agent reads the original output."""

import json
import os

from tests import REPO, Vault

FILTER = str(REPO / "experimental/output_filter.py")
LONG = "\n".join(f"line {i} of a long build log" for i in range(900)).replace("line 500 of", "ERROR in part 500 of")


class Experimental(Vault):
    def filter(self, output, *flags, command="make all", tool="Bash", **more):
        (self.root / ".brainery").mkdir(exist_ok=True)
        data = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(self.root),
                "tool_response": {"stdout": output, "stderr": "ü", "interrupted": False, "isImage": False, **more}}
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        text = self.cli("-B", FILTER, *flags, raw=json.dumps(data).encode(), env=env)
        return json.loads(text)["hookSpecificOutput"]["updatedToolOutput"] if text else None

    def test_long_output_is_shortened_and_kept_whole_in_a_file(self):
        result = self.filter(LONG)
        self.assertEqual({k: result[k] for k in ("stderr", "interrupted", "isImage")},
                         {"stderr": "ü", "interrupted": False, "isImage": False})
        short = result["stdout"]
        self.assertLess(len(short), len(LONG) / 4)
        for part in ("line 0 of", "501: ERROR in part 500", "line 899 of"):
            self.assertIn(part, short)
        saved = next((self.root / ".brainery/outputs").glob("*.txt"))
        self.assertIn(str(saved), short)
        self.assertEqual(saved.read_text("utf-8"), LONG)

    def test_everything_else_stays_as_it_was(self):
        for output, more in (("short", {}), (LONG, {"command": "cat notes.md"}), (LONG, {"tool": "Read"}),
                             (LONG, {"isImage": True}), (None, {})):
            with self.subTest(more=more):
                self.assertIsNone(self.filter(output, **more))
        self.assertFalse((self.root / ".brainery/outputs").exists())
        for raw in (b"", b"broken", b"[]", b'{"tool_name":"Bash","tool_response":"failed"}'):
            self.assertEqual(self.cli("-B", FILTER, raw=raw), "")

    def test_all_also_shortens_what_a_command_reads(self):
        self.assertIn("lines hidden", self.filter(LONG, "--all", command="cat build.log")["stdout"])

    def test_setup_does_not_install_experiments(self):
        from brainery import setup
        self.assertFalse([name for name in setup.MANAGED + setup.STARTERS if "experimental" in name or "output_filter" in name])

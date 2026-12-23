"""Tests use disposable vaults even if the caller has configured a real one."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]


class Vault(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix=".vault-test-", dir=REPO)
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "work"
        self.root.mkdir()
        env = patch.dict(os.environ, BRAINERY_ROOT=str(self.root), PYTHONDONTWRITEBYTECODE="1")
        env.start()
        self.addCleanup(env.stop)

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def cli(self, *args, raw=b"", cwd=REPO, env=None):
        return subprocess.run([sys.executable, *args], input=raw, capture_output=True,
                              timeout=45, cwd=cwd, env=env, check=True).stdout.decode("utf-8")

"""Windows copies of os.environ are plain, case-sensitive dictionaries."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_p import windows


class ExtractedRuntime(unittest.TestCase):
    def test_clean_path_and_preserve_parent_environment(self):
        for root in ("SYSTEMROOT", "SystemRoot", "WINDIR"):
            env = {
                root: r"C:\Windows",
                "Path": "external",
                "PYTHONHOME": "host",
                "PythonPath": "source",
                "VIRTUAL_ENV": ".env",
                "PYTHONOPTIMIZE": "1",
            }
            clean = windows.smoke_environment(env)
            self.assertEqual(clean["PATH"], r"C:\Windows\System32;C:\Windows")
            self.assertEqual(set(clean), {root.upper(), "PATH"})
            self.assertEqual(env["Path"], "external")

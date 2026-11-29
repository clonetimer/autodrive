import hashlib
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from sota_final_runtime_constraints import constraints


class RuntimeConstraintsTests(unittest.TestCase):
    def runtime(self, lock):
        return dict(pip_freeze=lock, pip_freeze_sha256=hashlib.sha256(lock.encode()).hexdigest())

    def test_frozen_versions_and_local_wheel(self):
        lock = "numpy==1.26.4\nlxml==6.2.0\ntorch==2.5.1+cpu\nmetadrive-simulator @ file:///tmp/metadrive_simulator-0.4.3-py3-none-any.whl\n"
        result = constraints(self.runtime(lock))
        self.assertIn("lxml==6.2.0\n", result)
        self.assertIn("torch==2.5.1+cpu\n", result)
        self.assertIn("metadrive-simulator==0.4.3\n", result)
        with self.assertRaises(ValueError):
            constraints(self.runtime(lock.replace("6.2.0", "6.2.1")))
        with self.assertRaises(ValueError):
            constraints(self.runtime(lock + "LXML==6.2.0\n"))
        with self.assertRaises(ValueError):
            constraints(self.runtime(lock + "other @ https://example.invalid/other.whl\n"))
        with self.assertRaises(ValueError):
            constraints(dict(self.runtime(lock), pip_freeze_sha256="0"*64))


if __name__ == "__main__":
    unittest.main()

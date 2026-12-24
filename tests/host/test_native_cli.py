import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "cli/nero.py"


class NativeCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sdk = self.root / "local sdk"
        self.out = self.root / "private output"
        self.sdk.mkdir()
        self.out.mkdir()

    def cli(self, *args, script=CLI, status=0):
        result = subprocess.run(
            [sys.executable, "-B", script, *args], cwd=self.root,
            env={**os.environ, "PYTHONPATH": str(self.root)},
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if status:
            self.assertEqual(result.stdout, "")
            self.assertEqual(list(self.out.iterdir()), [])
            return result.stderr
        return result.stdout

    def test_help_and_required_paths(self):
        self.assertIn("build-native", self.cli("help"))
        help_text = self.cli("build-native", "--help")
        error = self.cli("build-native", status=2)
        for option in ("--sdk-dir", "--out"):
            self.assertIn(option, help_text)
            self.assertIn(option, error)

    def test_invalid_directories(self):
        (self.root / "file").touch()
        for bad in ("absent", "file"):
            for sdk, out, option in ((bad, self.out, "--sdk-dir"), (self.sdk, bad, "--out")):
                with self.subTest(option=option, bad=bad):
                    error = self.cli("build-native", "--sdk-dir", sdk, "--out", out, status=1)
                    self.assertIn(option, error)
                    self.assertIn(bad, error)
        self.assertFalse((self.root / "absent").exists())

    def test_empty_sdk_uses_bundled_builder_not_project_packages(self):
        for package in ("host", "demo"):
            folder = self.root / package
            folder.mkdir()
            (folder / "__init__.py").write_text("raise AssertionError('project imported')")
        error = self.cli("build-native", "--sdk-dir", self.sdk.name,
                         "--out", self.out.name, status=1)
        self.assertIn("Missing development component: prospero-clang", error)

    def test_pc_install_and_incomplete_checkout(self):
        self.cli("install", "tools")
        tools = self.root / "tools"
        script = tools / "cli/nero.py"
        args = ("build-native", "--sdk-dir", self.sdk, "--out", self.out)
        self.assertIn("source checkout", self.cli(*args, script=script, status=1))
        self.cli("init", "sample", script=script)
        self.assertTrue((self.root / "sample/main.c").is_file())
        (tools / "demo").mkdir()
        shutil.copyfile(ROOT / "demo/build_prospero.py", tools / "demo/build_prospero.py")
        self.assertIn("native/nero.h", self.cli(*args, script=script, status=1))


if __name__ == "__main__":
    unittest.main()

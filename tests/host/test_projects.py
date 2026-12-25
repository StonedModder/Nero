import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[2] / "cli" / "nero.py"


class Projects(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def cli(self, *args, cwd=None, ok=True, script=CLI):
        result = subprocess.run(
            [sys.executable, "-B", str(script), *args],
            cwd=cwd or self.root,
            capture_output=True,
            text=True,
            timeout=330,
            shell=False,
        )
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout if ok else result.stderr

    def test_help_and_setup(self):
        self.assertIn("init", self.cli("help"))
        self.assertIn("unsupported", self.cli("--help"))
        for command in ("setup", "doctor"):
            self.assertIn("PC host ready", self.cli(command))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_matrix(self):
        sources = set()
        for name in (
            "text",
            "graphics",
            "menu",
            "networking",
            "utility",
            "2d",
            "tests",
        ):
            with self.subTest(template=name):
                self.cli("init", name, "--template", name)
                folder = self.root / name
                sources.add((folder / "main.c").read_bytes())
                self.assertIn("Built", self.cli("build", "--clean", cwd=folder))
                self.assertIn("cache hit", self.cli("build", cwd=folder))
                rows = json.loads(self.cli("history", cwd=folder))
                self.assertEqual(len(rows), 1)
                for key, file in [("source", "main.c"), ("artifact", ".nero/app.bin")]:
                    self.assertEqual(
                        rows[0][key],
                        hashlib.sha256((folder / file).read_bytes()).hexdigest(),
                    )
                self.assertFalse((folder / "frame.ppm").exists())
        self.assertEqual(len(sources), 7)

    def test_repeat_clean_build(self):
        import time

        self.cli("init", "check")
        folder = self.root / "check"
        binary = folder / ".nero/app.bin"
        hashes = []
        for i in range(2):
            if i:
                time.sleep(1.1)  # Separate second-resolution compiler timestamps.
            output = self.cli("build", "--clean", cwd=folder)
            self.assertNotIn("cache hit", output)
            self.assertIn("Built PC artifact", output)
            hashes.append(hashlib.sha256(binary.read_bytes()).hexdigest())
            self.assertIn(hashes[-1], output)
        rows = json.loads(self.cli("history", cwd=folder))
        self.assertEqual(len(rows), 2)
        self.assertEqual([row["artifact"] for row in rows], hashes)
        self.assertEqual(rows[0]["tool"], rows[1]["tool"])
        self.assertEqual(rows[0]["source"], rows[1]["source"])
        self.assertEqual(hashes[0], hashes[1])
        print("Fresh builds:", *hashes)
        (folder / "main.c").write_bytes(b"int main(void) { return 37; }\n")
        self.assertIn("Built PC artifact", self.cli("build", cwd=folder))
        self.assertNotEqual(hashlib.sha256(binary.read_bytes()).hexdigest(), hashes[0])
        self.assertIn("Verified cache hit", self.cli("build", cwd=folder))

    def test_invalid_inputs(self):
        for name in (
            "..",
            ".",
            "../outside",
            "a/b",
            "a\\b",
            "CON",
            "a;b",
            "x:",
            "bad name",
        ):
            self.cli("init", name, ok=False)
        self.cli("init", "bad", "--template", "unknown", ok=False)
        self.cli("build", ok=False)
        self.cli("init", "valid")
        self.cli("init", "valid", ok=False)
        folder = self.root / "valid"
        meta = folder / "nero.json"
        data = json.loads(meta.read_text())
        data["command"] = "forbidden"
        meta.write_text(json.dumps(data))
        self.assertIn("Invalid nero.json", self.cli("build", cwd=folder, ok=False))
        self.assertFalse((folder / ".nero").exists())

    def test_incremental_failure_and_recovery(self):
        self.cli("init", "sample")
        folder = self.root / "sample"
        self.cli("build", cwd=folder)
        output = folder / ".nero" / "app.bin"
        original = output.read_bytes()
        self.assertIn("passed", self.cli("test", cwd=folder))
        output.write_bytes(b"changed")
        self.assertIn("Altered", self.cli("build", cwd=folder))
        good = output.read_bytes()
        self.assertTrue(original and good)
        output.unlink()
        self.cli("restore", cwd=folder)
        self.assertEqual(output.read_bytes(), good)
        source = folder / "main.c"
        source.write_text("int main(void) { syntax error; }\n")
        output.write_bytes(b"broken")
        err = self.cli("build", cwd=folder, ok=False)
        self.assertIn("main.c", err)
        self.assertIn("restored", err)
        self.assertEqual(output.read_bytes(), good)
        self.assertEqual(len(json.loads(self.cli("history", cwd=folder))), 2)
        source.write_text("int main(void) { return 7; }\n")
        self.assertIn("Built", self.cli("build", cwd=folder))
        self.assertIn("Built", self.cli("build", "--clean", cwd=folder))
        rows = json.loads(self.cli("history", cwd=folder))
        self.assertEqual(len(rows), 4)
        self.assertNotEqual(rows[0]["source"], rows[-1]["source"])
        backup = output.parent / (rows[-1]["artifact"] + ".good")
        backup.write_bytes(b"corrupt")
        self.assertIn("verification", self.cli("restore", cwd=folder, ok=False))

    def test_install_uninstall(self):
        folder = self.root / "tools"
        self.cli("install", "tools")
        self.cli("install", "tools", ok=False)
        installed = folder / "cli" / "nero.py"
        self.cli("init", "demo", script=installed)
        self.cli("doctor", script=installed)
        extra = folder / "extra"
        extra.write_text("keep")
        self.cli("uninstall", "tools", ok=False)
        self.assertTrue(installed.exists())
        extra.unlink()
        data = installed.read_bytes()
        installed.write_bytes(data + b"\n")
        self.cli("uninstall", "tools", ok=False)
        installed.write_bytes(data)
        self.cli("uninstall", "tools")
        self.assertFalse(folder.exists())
        self.assertTrue((self.root / "demo" / "main.c").exists())
        self.cli("uninstall", "demo", ok=False)

    def test_link_refusal(self):
        self.cli("install", "tools")
        file = self.root / "tools" / "templates" / "catalog.json"
        other = self.root / "copy"
        file.rename(other)
        try:
            file.symlink_to(other)
        except (NotImplementedError, OSError):
            import os
            from unittest.mock import patch
            with patch.object(sys, "path", [str(CLI.parents[1]), *sys.path]):
                from host import projects
            self.assertEqual(Path(projects.__file__).resolve(), CLI.parents[1] / "host" / "projects.py")

            if os.environ.get("NERO_REQUIRE_LINKS") == "1":
                self.fail("This test run requires a filesystem with real symlinks")
            # exFAT cannot create links. Simulate only the filesystem flag here;
            # Strict local runs require real file and directory operations below.
            print(
                "Simulated symlink and junction flags (no local link support)",
                file=sys.stderr,
            )
            file.write_bytes(other.read_bytes())
            with patch.object(Path, "is_symlink", lambda p: p == file):
                with self.assertRaisesRegex(projects.Error, "linked installation"):
                    projects.install(str(self.root / "tools"), remove=True)
            self.assertEqual(file.read_bytes(), other.read_bytes())
            folder = self.root / "project"
            folder.mkdir()
            data = folder / ".nero"
            data.mkdir()
            with patch.object(Path, "is_junction", lambda p: p == data):
                with self.assertRaisesRegex(projects.Error, "ordinary directory"):
                    projects.state(folder)
            self.assertFalse(list(data.iterdir()))
            return
        self.cli("uninstall", "tools", ok=False)
        self.assertTrue(other.is_file())
        self.assertTrue(file.is_symlink())
        self.cli("init", "demo")
        folder = self.root / "demo"
        (folder / ".nero").symlink_to(self.root / "tools", target_is_directory=True)
        self.cli("build", cwd=folder, ok=False)
        self.assertFalse((self.root / "tools" / "app.bin").exists())


if __name__ == "__main__":
    unittest.main()

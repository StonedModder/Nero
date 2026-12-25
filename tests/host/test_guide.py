"""Check the published guide in a checkout or extracted preview."""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
WIKI = ROOT / "docs/Nero"


class Guide(unittest.TestCase):
    def test_links_and_map(self):
        notes = set(WIKI.glob("*.md"))
        index = WIKI / "Start Here.md"
        self.assertIn(index, notes)
        for path in [ROOT / "README.md", *ROOT.glob("docs/*.md"), *notes]:
            text = path.read_text(encoding="utf8")
            links = set()
            for ref in re.findall(r"\]\(([^)]+)\)", text):
                if ref.startswith(("https://", "http://", "#")):
                    continue
                target = (path.parent / unquote(ref.split("#")[0])).resolve()
                self.assertTrue(target.is_relative_to(ROOT) and target.is_file(), (path, ref))
                links.add(target)
            if path == index:
                self.assertFalse(notes - links - {index})
            elif path in notes:
                self.assertIn(index, links)
        canvas = json.loads((WIKI / "First project.canvas").read_bytes())
        self.assertEqual({n["file"] for n in canvas["nodes"]}, {n.name for n in notes})

    def test_command_index(self):
        text = (WIKI / "Reference.md").read_text(encoding="utf8")
        for group in ([], ["device"], ["device", "app"], ["title"]):
            help_text = subprocess.check_output(
                [sys.executable, "-IB", "cli/nero.py", *group, "--help"], cwd=ROOT, text=True
            )
            commands = re.search(r"\{([a-z,-]+)\}", help_text)
            self.assertIsNotNone(commands)
            for name in commands[1].split(","):
                self.assertIn(" ".join([*group, name]), text)

    def test_uninstall_walkthrough(self):
        guide = (WIKI / "Set up Nero.md").read_text(encoding="utf8")
        for required in ("uninstall NeroTools", "same version", "Uninstalled PC host tools",
                         "Changed installation file", "save your edits"):
            self.assertIn(required, guide)

    def test_images(self):
        for file in (WIKI / "media/counter.png", ROOT / "docs/assets/nero.png"):
            self.assertTrue(file.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

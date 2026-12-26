"""Only local files, no console or remote compiler."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from companion.project import Project
from companion import settings


class Projects(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = shutil.copytree(ROOT / 'examples/sound-menu', Path(tmp.name) / 'project')
        self.file = self.root / 'nero-session.json'
        self.config = json.loads(self.file.read_bytes())

    def test_other_recipes(self):
        # Windows uses a different toolchain; check its Zig plan here.
        cases = [('c++', 'entry.cpp', 'int main() { return 0; }\n'),
                 ('make', 'Makefile', 'app:\n\tcc main.c menu.c -o app\n'),
                 ('cmake', 'CMakeLists.txt', 'cmake_minimum_required(VERSION 3.15)\n'
                  'project(Sound C)\nadd_executable(app main.c menu.c)\n')]
        for recipe, filename, content in cases:
            with self.subTest(recipe=recipe):
                (self.root / filename).write_text(content)
                files = [filename] if recipe == 'c++' else self.config['inputs'] + [filename]
                self.file.write_text(json.dumps(dict(self.config, recipe=recipe, inputs=files)))
                p = Project(self.root)
                if sys.platform == 'win32':
                    self.assertIn('c++', p.commands[0])
                    return
                build = p.build(p.approval)
                try:
                    build.verify()
                finally:
                    build.close()

    def test_unapproved(self):
        project = Project(self.root)
        with patch('subprocess.run') as run:
            with self.assertRaises(ValueError):
                project.build('wrong')
            (self.root / 'accent.txt').write_bytes(b'1 2 3')
            with self.assertRaises(ValueError):
                project.build(project.approval)
            run.assert_not_called()

    def test_bad_names(self):
        for name in ('../secret', '/absolute', 'a:stream', 'NUL.txt', 'MAIN.C', 'app', '-o'):
            self.file.write_text(json.dumps(dict(self.config, inputs=['main.c', name])))
            with self.assertRaises(ValueError):
                Project(self.root)

    def test_undeclared_options(self):
        self.file.write_text(json.dumps(dict(self.config, flags=['other'])))
        with self.assertRaises(ValueError):
            Project(self.root)

    def test_preferences_do_not_authorize(self):
        with patch.object(Path, 'home', return_value=self.root.parent):
            p = Project(self.root)
            settings.save(p, 250)
            self.assertEqual(settings.read(Project(self.root)), 250)
            self.assertEqual(json.loads(settings.location(p).read_bytes()), {'pace': 250})

    def test_multi_file_build_and_readback(self):
        project = Project(self.root)
        b = project.build(project.approval)
        try:
            b.verify()
            self.assertEqual((b.folder / 'accent.txt').read_bytes(), (self.root / 'accent.txt').read_bytes())
            b.path.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                b.verify()
        finally:
            b.close()
        self.assertFalse(b.folder.exists())

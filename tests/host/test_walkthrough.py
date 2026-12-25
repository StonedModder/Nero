"""Host-only behavior and negative controls for the disposable graphical example."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('demo', ROOT / 'host/walkthrough.py')
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


class Walkthrough(unittest.TestCase):
    def test_isolated_copy_imports(self):
        # Neither site packages nor the source checkout may rescue a missing module.
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            for name, body in demo.snapshot().items():
                path = tree / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(body)
            result = subprocess.run(
                [sys.executable, '-IBS', 'tests/integration/check_loop.py', '--help'],
                cwd=tree, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('--evidence', result.stdout)

    def test_explicit_mode_and_output_required(self):
        for args in [[], ['--evidence', 'folder'], ['--host-demo']]:
            r = subprocess.run([sys.executable, '-IB', ROOT / 'cli/nero.py', 'run', *args],
                               capture_output=True, text=True, timeout=10)
            self.assertEqual(r.returncode, 2)
            self.assertIn('required', r.stderr)

    def test_existing_folder_or_source_refused(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys, 'platform', 'linux'), \
                patch.object(demo.shutil, 'which', return_value=True), patch.object(subprocess, 'run') as child:
            for path in [Path(tmp), ROOT / 'sample', ROOT / 'host' / 'sample']:
                with self.assertRaises(ValueError):
                    demo.run(path)
            child.assert_not_called()
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_unrelated_failure_never_counts(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys, 'platform', 'linux'), \
                patch.object(demo.shutil, 'which', return_value=True), patch.object(subprocess, 'run') as child:
            child.return_value = subprocess.CompletedProcess([], 1, '', 'compiler error')
            before = demo.snapshot()
            dest = Path(tmp) / 'check'
            with self.assertRaisesRegex(ValueError, 'Demo stopped'):
                demo.run(dest)
            self.assertEqual(child.call_count, 1)
            self.assertEqual(demo.snapshot(), before)
            self.assertEqual([p.name for p in dest.iterdir()], ['error.txt'])

    def test_both_state_and_pixels_required(self):
        after = dict(counter=1, background=1, shown=1, frame=6, action='cross', build='b')
        before = dict(after, build='a', shown=2)
        result = dict(build='b', passed=2, attempted=2, games=[dict(map='passage'), dict(map='switchback')])
        demo.verify(before, after, result)
        for change in [dict(counter=2), dict(shown=2), dict(action='right'), dict(build='a')]:
            with self.assertRaises(ValueError):
                demo.verify(before, dict(after, **change), result)
        with self.assertRaises(ValueError):
            demo.verify(before, after, dict(result, passed=1))


if __name__ == '__main__':
    unittest.main()

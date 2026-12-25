"""Local, isolated tests for reviewable source edits."""

import os
import stat
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import patch

import companion.repair as repair


class RepairTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.sandbox = Path(sandbox.name).resolve()
        self.root = self.sandbox / "project"
        self.source = self.root / "src" / "main.cpp"
        self.source.parent.mkdir(parents=True)
        self.original = b"int main() {\r\n    return 1;\r\n}"
        self.source.write_bytes(self.original)

    def proposal(self):
        return repair.propose(
            self.root, "src/main.cpp", "return 1;", "return 2;"
        )

    def symlink(self, link, target, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"Local symbolic links unavailable: {exc}")

    def test_preview_is_immutable_and_does_not_write(self):
        edit = self.proposal()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(edit.path, "src/main.cpp")
        self.assertIn("--- a/src/main.cpp", edit.diff)
        self.assertIn("+++ b/src/main.cpp", edit.diff)
        self.assertIn("-    return 1;", edit.diff)
        self.assertIn("+    return 2;", edit.diff)
        self.assertIn("\\ No newline at end of file", edit.diff)
        self.assertRegex(edit.digest, r"^[0-9a-f]{64}$")
        self.assertEqual(edit.digest, self.proposal().digest)
        with self.assertRaises(FrozenInstanceError):
            edit.path = "other.cpp"
        with self.assertRaises(FrozenInstanceError):
            edit._after = b"other"

    def test_digest_binds_root_path_and_both_versions(self):
        first = self.proposal()
        other = self.root / "other.cpp"
        other.write_bytes(self.original)
        by_path = repair.propose(self.root, "other.cpp", "1", "2")
        by_root = repair.propose(self.root / "src", "main.cpp", "1", "2")
        by_result = repair.propose(self.root, "src/main.cpp", "1", "3")
        self.source.write_bytes(self.original.replace(b"1", b"0"))
        by_source = repair.propose(self.root, "src/main.cpp", "0", "2")
        self.assertEqual(
            len({p.digest for p in (first, by_path, by_root, by_result, by_source)}),
            5,
        )

    def test_apply_undo_and_redo_preserve_exact_bytes_and_mode(self):
        if os.name != "nt":
            self.source.chmod(0o640)
        mode = stat.S_IMODE(self.source.stat().st_mode)
        edit = self.proposal()
        undo = repair.apply(edit, edit.digest)
        self.assertEqual(self.source.read_bytes(), self.original.replace(b"1", b"2"))
        self.assertEqual(stat.S_IMODE(self.source.stat().st_mode), mode)
        self.assertNotEqual(undo.digest, edit.digest)
        self.assertIn("+    return 1;", undo.diff)
        with self.assertRaises(PermissionError):
            repair.apply(undo, edit.digest)
        redo = repair.apply(undo, undo.digest)
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(stat.S_IMODE(self.source.stat().st_mode), mode)
        self.assertEqual(redo.digest, edit.digest)

    def test_approval_is_exact_and_required(self):
        edit = self.proposal()
        for approval in (
            None, True, "", "approved", edit.digest + "\n",
            " " + edit.digest, edit.digest.encode(), edit.digest[:-1],
        ):
            with self.subTest(approval=approval):
                with self.assertRaises(PermissionError):
                    repair.apply(edit, approval)
                self.assertEqual(self.source.read_bytes(), self.original)

    def test_rejects_stale_source_even_outside_match(self):
        edit = self.proposal()
        changed = self.original.replace(b"main", b"test")
        self.source.write_bytes(changed)
        with self.assertRaisesRegex(ValueError, "changed"):
            repair.apply(edit, edit.digest)
        self.assertEqual(self.source.read_bytes(), changed)

    def test_stale_undo_keeps_later_edits(self):
        edit = self.proposal()
        undo = repair.apply(edit, edit.digest)
        self.source.write_bytes(b"// later edit\n")
        with self.assertRaises(ValueError):
            repair.apply(undo, undo.digest)
        self.assertEqual(self.source.read_bytes(), b"// later edit\n")

    def test_rejects_missing_empty_ambiguous_and_unchanged_matches(self):
        self.source.write_bytes(b"aaa\n")
        for old, new in (
            ("missing", "x"), ("", "x"), ("a", "x"),
            ("aa", "x"), ("aaa", "aaa"), ("aaa", "\0"),
        ):
            with self.subTest(old=old, new=new):
                with self.assertRaises(ValueError):
                    repair.propose(self.root, "src/main.cpp", old, new)
        self.assertEqual(self.source.read_bytes(), b"aaa\n")

    def test_multiline_utf8_edit_preserves_crlf_and_bom(self):
        original = "\ufeff// café\r\nint a;\r\nint b;\r\n".encode()
        self.source.write_bytes(original)
        edit = repair.propose(
            self.root, Path("src/main.cpp"), "int a;\nint b;", "int x;\nint y;"
        )
        undo = repair.apply(edit, edit.digest)
        self.assertEqual(
            self.source.read_bytes(),
            "\ufeff// café\r\nint x;\r\nint y;\r\n".encode(),
        )
        repair.apply(undo, undo.digest)
        self.assertEqual(self.source.read_bytes(), original)

    def test_lf_deletion_and_empty_file_undo(self):
        self.source.write_bytes(b"// remove\n")
        edit = repair.propose(self.root, "src/main.cpp", "// remove\r\n", "")
        undo = repair.apply(edit, edit.digest)
        self.assertEqual(self.source.read_bytes(), b"")
        repair.apply(undo, undo.digest)
        self.assertEqual(self.source.read_bytes(), b"// remove\n")

    def test_rejects_unsafe_paths_before_target_access(self):
        unsafe = (
            "", ".", "../main.cpp", "src/../src/main.cpp",
            r"src\..\main.cpp", "/main.cpp", r"\main.cpp",
            "C:main.cpp", r"C:\src\main.cpp", r"\\server\share\main.cpp",
            r"\\?\C:\main.cpp", r"\\.\NUL", "src/NUL.cpp",
            "src/com1.h", "src/LPT¹.cpp", "src/AUX .c",
            "src/main.cpp:stream.cpp", "src//main.cpp", "src/./main.cpp",
            "src/main.cpp ", "src/main.cpp.", "src/main.py", "src/a\0.cpp",
        )
        with patch.object(repair, "_read") as read:
            for path in unsafe:
                with self.subTest(path=path):
                    with self.assertRaises(ValueError):
                        repair.propose(self.root, path, "1", "2")
            read.assert_not_called()

    def test_rejects_traversal_and_device_roots(self):
        with patch.object(repair, "_read") as read:
            for root in (
                self.root / ".." / "project",
                r"\\?\C:\project",
                r"\\.\PhysicalDrive0",
                r"\\server\share",
            ):
                with self.subTest(root=root):
                    with self.assertRaises(ValueError):
                        repair.propose(root, "main.cpp", "1", "2")
            read.assert_not_called()

    def test_rejects_missing_directory_and_invalid_text(self):
        with self.assertRaises(FileNotFoundError):
            repair.propose(self.root, "missing.c", "1", "2")
        (self.root / "directory.h").mkdir()
        with self.assertRaises(ValueError):
            repair.propose(self.root, "directory.h", "1", "2")
        for data in (b"\0int x;", b"\xffint x;", b"x\r\ny\n", b"x\ry"):
            with self.subTest(data=data):
                self.source.write_bytes(data)
                with self.assertRaises(ValueError):
                    repair.propose(self.root, "src/main.cpp", "x", "z")

    def test_rejects_oversized_input_output_and_stale_growth(self):
        edit = self.proposal()
        with self.assertRaises(ValueError):
            repair.propose(
                self.root, "src/main.cpp", "1", "x" * repair.MAX_BYTES
            )
        self.assertEqual(self.source.read_bytes(), self.original)
        large = b"x" * (repair.MAX_BYTES + 1)
        self.source.write_bytes(large)
        with self.assertRaises(ValueError):
            self.proposal()
        with self.assertRaises(ValueError):
            repair.apply(edit, edit.digest)
        self.assertEqual(self.source.read_bytes(), large)

    def test_rejects_file_link_on_preview_and_apply(self):
        edit = self.proposal()
        outside = self.sandbox / "outside.cpp"
        self.source.rename(outside)
        self.symlink(self.source, outside)
        with self.assertRaises(ValueError):
            self.proposal()
        with self.assertRaises(ValueError):
            repair.apply(edit, edit.digest)
        self.assertTrue(self.source.is_symlink())
        self.assertEqual(outside.read_bytes(), self.original)

    def test_rejects_linked_parent_on_preview_and_apply(self):
        edit = self.proposal()
        outside = self.sandbox / "outside"
        self.source.parent.rename(outside)
        self.symlink(self.source.parent, outside, directory=True)
        with self.assertRaises(ValueError):
            self.proposal()
        with self.assertRaises(ValueError):
            repair.apply(edit, edit.digest)
        self.assertEqual((outside / "main.cpp").read_bytes(), self.original)

    def test_rejects_link_above_project_root(self):
        alias = self.sandbox / "alias"
        self.symlink(alias, self.root, directory=True)
        with self.assertRaises(ValueError):
            repair.propose(alias / "src", "main.cpp", "1", "2")

    def test_rejects_hardlinks_on_preview_and_apply(self):
        edit = self.proposal()
        alias = self.root / "alias.cpp"
        try:
            os.link(self.source, alias)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"Local hard links unavailable: {exc}")
        with self.assertRaises(ValueError):
            self.proposal()
        with self.assertRaises(ValueError):
            repair.apply(edit, edit.digest)
        self.assertEqual(alias.read_bytes(), self.original)

    def test_replace_failure_leaves_original_and_removes_temporary_file(self):
        edit = self.proposal()
        with patch.object(repair.os, "replace", side_effect=OSError("replace failed")):
            with self.assertRaisesRegex(OSError, "replace failed"):
                repair.apply(edit, edit.digest)
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])

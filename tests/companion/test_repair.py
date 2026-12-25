"""Local, isolated tests for reviewable source edits."""

import errno
import os
import stat
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import patch

import companion.repair as repair


class RepairSandbox(unittest.TestCase):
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

    def assert_no_temporary_files(self):
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])


class RepairTests(RepairSandbox):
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
        self.assert_no_temporary_files()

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
        self.assert_no_temporary_files()

    def test_rejects_non_proposal_before_writing(self):
        with self.assertRaises(TypeError):
            repair.apply(object(), "approved")
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()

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
            ("aa", "x"), ("aaa", "aaa"), ("aaa", "aaa\0"),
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
        self.assert_no_temporary_files()

    def test_flush_failure_leaves_original_and_removes_temporary_file(self):
        edit = self.proposal()
        with (
            patch.object(repair.os, "fsync", side_effect=OSError("flush failed")),
            patch.object(repair.os, "replace") as replace,
        ):
            with self.assertRaisesRegex(OSError, "flush failed"):
                repair.apply(edit, edit.digest)
            replace.assert_not_called()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_access_check_failure_precedes_source_copy_and_replace(self):
        edit = self.proposal()

        def reject(target, temporary):
            self.assertEqual(target, self.source)
            self.assertEqual(temporary.stat().st_size, 0)
            raise PermissionError("Cannot verify access permissions")

        with (
            patch.object(repair, "_check_access", side_effect=reject),
            patch.object(repair.os, "replace") as replace,
        ):
            with self.assertRaisesRegex(PermissionError, "Cannot verify"):
                repair.apply(edit, edit.digest)
            replace.assert_not_called()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_final_access_check_failure_keeps_original(self):
        edit = self.proposal()
        with (
            patch.object(
                repair, "_check_access",
                side_effect=[None, PermissionError("Access mismatch")],
            ),
            patch.object(repair.os, "replace") as replace,
        ):
            with self.assertRaisesRegex(PermissionError, "Access mismatch"):
                repair.apply(edit, edit.digest)
            replace.assert_not_called()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_simulated_windows_explicit_dacl_rejects_apply_before_copy(self):
        edit = self.proposal()
        inspected = []

        def descriptor(path):
            inspected.append(path)
            if path == self.source:
                return b"owner-group-explicit-dacl"
            self.assertEqual(path.parent, self.source.parent)
            self.assertEqual(path.stat().st_size, 0)
            return b"owner-group-inherited-dacl"

        with (
            patch.object(repair, "_WINDOWS", True),
            patch.object(repair, "_windows_access", side_effect=descriptor),
            patch.object(repair.os, "replace") as replace,
        ):
            with self.assertRaisesRegex(PermissionError, "Windows access"):
                repair.apply(edit, edit.digest)
            replace.assert_not_called()

        self.assertEqual(len(inspected), 2)
        self.assertEqual(inspected[0], self.source)
        self.assertNotEqual(inspected[1], self.source)
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_simulated_windows_explicit_dacl_rejects_undo(self):
        edit = self.proposal()
        undo = repair.apply(edit, edit.digest)
        edited = self.source.read_bytes()

        with (
            patch.object(repair, "_WINDOWS", True),
            patch.object(
                repair, "_windows_access",
                side_effect=[b"explicit-dacl", b"inherited-dacl"],
            ) as access,
            patch.object(repair.os, "replace") as replace,
        ):
            with self.assertRaisesRegex(PermissionError, "Windows access"):
                repair.apply(undo, undo.digest)
            replace.assert_not_called()
            self.assertEqual(access.call_count, 2)

        self.assertEqual(self.source.read_bytes(), edited)
        self.assert_no_temporary_files()

    def test_simulated_windows_matching_access_allows_apply_and_undo(self):
        edit = self.proposal()
        descriptor = b"matching-owner-group-dacl"

        with (
            patch.object(repair, "_WINDOWS", True),
            patch.object(repair, "_windows_access", return_value=descriptor) as access,
        ):
            undo = repair.apply(edit, edit.digest)
            self.assertEqual(
                self.source.read_bytes(), self.original.replace(b"1", b"2")
            )
            self.assertEqual(access.call_count, 4)
            repair.apply(undo, undo.digest)
            self.assertEqual(access.call_count, 8)

        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_simulated_windows_final_descriptor_mismatch_prevents_replace(self):
        edit = self.proposal()
        descriptors = [b"same", b"same", b"same", b"different"]

        with (
            patch.object(repair, "_WINDOWS", True),
            patch.object(
                repair, "_windows_access", side_effect=descriptors
            ) as access,
            patch.object(repair.os, "replace") as replace,
        ):
            with self.assertRaisesRegex(PermissionError, "Windows access"):
                repair.apply(edit, edit.digest)
            replace.assert_not_called()
            self.assertEqual(access.call_count, 4)

        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_simulated_windows_unreadable_descriptor_prevents_replace(self):
        edit = self.proposal()

        for descriptors in (
            [PermissionError("Descriptor unavailable")],
            [b"original", PermissionError("Descriptor unavailable")],
            [b"same", b"same", PermissionError("Descriptor unavailable")],
            [b"same", b"same", b"same", PermissionError("Descriptor unavailable")],
        ):
            with self.subTest(read_number=len(descriptors)):
                with (
                    patch.object(repair, "_WINDOWS", True),
                    patch.object(
                        repair, "_windows_access", side_effect=descriptors
                    ),
                    patch.object(repair.os, "replace") as replace,
                ):
                    with self.assertRaisesRegex(PermissionError, "unavailable"):
                        repair.apply(edit, edit.digest)
                    replace.assert_not_called()
                self.assertEqual(self.source.read_bytes(), self.original)
                self.assert_no_temporary_files()

    def test_simulated_windows_empty_descriptors_are_not_accepted(self):
        edit = self.proposal()
        with (
            patch.object(repair, "_WINDOWS", True),
            patch.object(repair, "_windows_access", return_value=b""),
            patch.object(repair.os, "replace") as replace,
        ):
            with self.assertRaisesRegex(PermissionError, "Windows access"):
                repair.apply(edit, edit.digest)
            replace.assert_not_called()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()


if os.name == "nt":
    class WindowsAccessTests(RepairSandbox):
        """Exercise real Windows descriptors on sandbox files with persistent ACLs."""

        def set_explicit_windows_dacl(self):
            """Give only the sandbox source a protected, owner-writable DACL."""
            import ctypes
            from ctypes import wintypes

            advapi = ctypes.WinDLL("advapi32", use_last_error=True)
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
            convert.argtypes = (
                wintypes.LPCWSTR,
                wintypes.DWORD,
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(wintypes.DWORD),
            )
            convert.restype = wintypes.BOOL

            get_dacl = advapi.GetSecurityDescriptorDacl
            get_dacl.argtypes = (
                ctypes.c_void_p,
                ctypes.POINTER(wintypes.BOOL),
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(wintypes.BOOL),
            )
            get_dacl.restype = wintypes.BOOL

            set_access = advapi.SetNamedSecurityInfoW
            set_access.argtypes = (
                wintypes.LPWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
            )
            set_access.restype = wintypes.DWORD

            free = kernel.LocalFree
            free.argtypes = (ctypes.c_void_p,)
            free.restype = ctypes.c_void_p

            descriptor = ctypes.c_void_p()
            # OWNER RIGHTS and Local System retain full access.
            if not convert(
                "D:P(A;;FA;;;OW)(A;;FA;;;SY)", 1, ctypes.byref(descriptor), None
            ):
                raise ctypes.WinError(ctypes.get_last_error())

            try:
                present = wintypes.BOOL()
                defaulted = wintypes.BOOL()
                dacl = ctypes.c_void_p()
                if not get_dacl(
                    descriptor, ctypes.byref(present), ctypes.byref(dacl),
                    ctypes.byref(defaulted),
                ):
                    raise ctypes.WinError(ctypes.get_last_error())
                self.assertTrue(present.value)
                self.assertIsNotNone(dacl.value)

                # SE_FILE_OBJECT, DACL_SECURITY_INFORMATION and
                # PROTECTED_DACL_SECURITY_INFORMATION.
                error = set_access(
                    str(self.source), 1, 0x80000004, None, None, dacl, None
                )
                if error:
                    raise ctypes.WinError(error)
            finally:
                free(descriptor)

        def test_windows_inherited_access_survives_apply_and_undo(self):
            original_access = repair._windows_access(self.source)
            self.assertTrue(original_access)
            edit = self.proposal()
            undo = repair.apply(edit, edit.digest)
            self.assertEqual(repair._windows_access(self.source), original_access)
            self.assertEqual(
                self.source.read_bytes(), self.original.replace(b"1", b"2")
            )
            repair.apply(undo, undo.digest)
            self.assertEqual(repair._windows_access(self.source), original_access)
            self.assertEqual(self.source.read_bytes(), self.original)
            self.assert_no_temporary_files()

        def test_windows_explicit_dacl_rejects_apply_without_permission_loss(self):
            inherited = repair._windows_access(self.source)
            self.set_explicit_windows_dacl()
            explicit = repair._windows_access(self.source)
            self.assertNotEqual(explicit, inherited)
            with self.source.open("r+b"):
                pass

            edit = self.proposal()
            with patch.object(repair.os, "replace") as replace:
                with self.assertRaisesRegex(PermissionError, "Windows access"):
                    repair.apply(edit, edit.digest)
                replace.assert_not_called()

            self.assertEqual(repair._windows_access(self.source), explicit)
            self.assertEqual(self.source.read_bytes(), self.original)
            self.assert_no_temporary_files()

        def test_windows_explicit_dacl_rejects_undo_without_permission_loss(self):
            edit = self.proposal()
            undo = repair.apply(edit, edit.digest)
            edited = self.source.read_bytes()
            inherited = repair._windows_access(self.source)
            self.set_explicit_windows_dacl()
            explicit = repair._windows_access(self.source)
            self.assertNotEqual(explicit, inherited)
            with self.source.open("r+b"):
                pass

            with patch.object(repair.os, "replace") as replace:
                with self.assertRaisesRegex(PermissionError, "Windows access"):
                    repair.apply(undo, undo.digest)
                replace.assert_not_called()

            self.assertEqual(repair._windows_access(self.source), explicit)
            self.assertEqual(self.source.read_bytes(), edited)
            self.assert_no_temporary_files()

        def test_windows_unreadable_descriptor_prevents_replacement(self):
            edit = self.proposal()
            with (
                patch.object(
                    repair, "_windows_access",
                    side_effect=PermissionError("Security descriptor unavailable"),
                ),
                patch.object(repair.os, "replace") as replace,
            ):
                with self.assertRaisesRegex(PermissionError, "descriptor unavailable"):
                    repair.apply(edit, edit.digest)
                replace.assert_not_called()

            self.assertEqual(self.source.read_bytes(), self.original)
            self.assert_no_temporary_files()


if os.name == "posix":
    class PosixAccessTests(RepairSandbox):
        def test_owner_and_group_survive_apply_and_undo(self):
            original = self.source.stat()
            original_owner = (original.st_uid, original.st_gid)
            edit = self.proposal()
            undo = repair.apply(edit, edit.digest)
            edited = self.source.stat()
            self.assertEqual((edited.st_uid, edited.st_gid), original_owner)
            repair.apply(undo, undo.digest)
            restored = self.source.stat()
            self.assertEqual((restored.st_uid, restored.st_gid), original_owner)
            self.assertEqual(self.source.read_bytes(), self.original)
            self.assert_no_temporary_files()

        def test_different_access_acl_rejects_apply_before_copy(self):
            edit = self.proposal()

            def acl(path):
                if path == self.source:
                    return b"explicit-source-acl"
                self.assertEqual(path.stat().st_size, 0)
                return None

            with (
                patch.object(repair, "_posix_acl", side_effect=acl),
                patch.object(repair.os, "replace") as replace,
            ):
                with self.assertRaisesRegex(PermissionError, "POSIX access ACL"):
                    repair.apply(edit, edit.digest)
                replace.assert_not_called()
            self.assertEqual(self.source.read_bytes(), self.original)
            self.assert_no_temporary_files()

        def test_different_access_acl_rejects_undo(self):
            edit = self.proposal()
            undo = repair.apply(edit, edit.digest)
            edited = self.source.read_bytes()
            with (
                patch.object(
                    repair, "_posix_acl", side_effect=[b"custom-acl", None]
                ),
                patch.object(repair.os, "replace") as replace,
            ):
                with self.assertRaisesRegex(PermissionError, "POSIX access ACL"):
                    repair.apply(undo, undo.digest)
                replace.assert_not_called()
            self.assertEqual(self.source.read_bytes(), edited)
            self.assert_no_temporary_files()

        def test_acl_read_error_prevents_replacement(self):
            edit = self.proposal()
            with (
                patch.object(
                    repair.os, "getxattr", create=True,
                    side_effect=PermissionError(errno.EACCES, "Access denied"),
                ),
                patch.object(repair.os, "replace") as replace,
            ):
                with self.assertRaises(PermissionError):
                    repair.apply(edit, edit.digest)
                replace.assert_not_called()
            self.assertEqual(self.source.read_bytes(), self.original)
            self.assert_no_temporary_files()

        def test_acl_changed_by_chmod_prevents_replacement(self):
            edit = self.proposal()
            with (
                patch.object(
                    repair, "_posix_acl",
                    side_effect=[None, None, None, b"changed-acl"],
                ),
                patch.object(repair.os, "replace") as replace,
            ):
                with self.assertRaisesRegex(PermissionError, "POSIX access ACL"):
                    repair.apply(edit, edit.digest)
                replace.assert_not_called()
            self.assertEqual(self.source.read_bytes(), self.original)
            self.assert_no_temporary_files()

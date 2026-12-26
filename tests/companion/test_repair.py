"""Isolated tests for reviewable source edits and access permissions."""

import errno
import os
import stat
import sys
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
        self.edited = self.original.replace(b"1", b"2")
        self.source.write_bytes(self.original)

    def proposal(self):
        return repair.propose(
            self.root, "src/main.cpp", "return 1;", "return 2;"
        )

    def inverse_fixture(self):
        """Prepare an inverse without requiring native replacement support."""
        edit = self.proposal()
        self.source.write_bytes(self.edited)
        return repair.Proposal(self.root, edit.path, self.edited, self.original)

    def symlink(self, link, target, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"Local symbolic links unavailable: {exc}")

    def assert_no_temporary_files(self):
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])

    def require_supported_access(self):
        if os.name == "nt":
            return
        if sys.platform != "linux" or not callable(getattr(os, "getxattr", None)):
            self.skipTest("Native ACL verification is unavailable on this host")
        try:
            os.getxattr(
                self.source, "system.posix_acl_access", follow_symlinks=False
            )
        except OSError as exc:
            if exc.errno == errno.ENOTSUP:
                self.skipTest("Sandbox filesystem does not support access ACLs")
            if exc.errno != errno.ENODATA:
                raise

    def assert_rejected_before_copy(self, proposal, message="POSIX access ACL"):
        original = self.source.read_bytes()
        info = self.source.stat()
        temporary_sizes = []
        unlink = Path.unlink

        def inspect_cleanup(path, *args, **kwargs):
            if path.name.startswith(".nero-"):
                temporary_sizes.append(path.stat().st_size)
            return unlink(path, *args, **kwargs)

        with (
            patch.object(Path, "unlink", inspect_cleanup),
            patch.object(repair.os, "replace") as replace,
            patch.object(repair.os, "fsync") as fsync,
        ):
            with self.assertRaisesRegex(PermissionError, message):
                repair.apply(proposal, proposal.digest)
            replace.assert_not_called()
            fsync.assert_not_called()

        self.assertTrue(all(size == 0 for size in temporary_sizes))
        self.assertEqual(self.source.read_bytes(), original)
        current = self.source.stat()
        self.assertEqual(current.st_ino, info.st_ino)
        self.assertEqual(current.st_mode, info.st_mode)
        self.assertEqual(current.st_uid, info.st_uid)
        self.assertEqual(current.st_gid, info.st_gid)
        self.assert_no_temporary_files()


class RepairTests(RepairSandbox):
    def test_preview_is_immutable_and_does_not_write(self):
        edit = self.proposal()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(edit.root, self.root)
        self.assertEqual(edit.path, "src/main.cpp")
        self.assertIn("--- a/src/main.cpp", edit.diff)
        self.assertIn("+++ b/src/main.cpp", edit.diff)
        self.assertIn("-    return 1;", edit.diff)
        self.assertIn("+    return 2;", edit.diff)
        self.assertRegex(edit.digest, r"^[0-9a-f]{64}$")
        self.assertEqual(edit.digest, self.proposal().digest)
        with self.assertRaises(FrozenInstanceError):
            edit.path = "other.cpp"
        with self.assertRaises(FrozenInstanceError):
            edit._after = b"other"
        self.assert_no_temporary_files()

    def test_diff_marks_missing_final_newline(self):
        self.source.write_bytes(b"int value = 1;")
        edit = repair.propose(self.root, "src/main.cpp", "1", "2")
        self.assertIn("-int value = 1;\n\\ No newline at end of file\n", edit.diff)
        self.assertIn("+int value = 2;\n\\ No newline at end of file\n", edit.diff)
        self.assertEqual(self.source.read_bytes(), b"int value = 1;")

    def test_digest_binds_root_path_and_both_versions(self):
        first = self.proposal()
        other = self.root / "other.cpp"
        other.write_bytes(self.original)
        by_path = repair.propose(self.root, "other.cpp", "1", "2")
        by_root = repair.propose(self.root / "src", "main.cpp", "1", "2")
        by_result = repair.propose(self.root, "src/main.cpp", "1", "3")
        self.source.write_bytes(self.original.replace(b"1", b"0"))
        by_source = repair.propose(self.root, "src/main.cpp", "0", "2")
        digests = {
            p.digest for p in (first, by_path, by_root, by_result, by_source)
        }
        self.assertEqual(len(digests), 5)

    def test_apply_undo_and_redo_preserve_exact_bytes_and_mode(self):
        self.require_supported_access()
        if os.name != "nt":
            self.source.chmod(0o640)
        mode = stat.S_IMODE(self.source.stat().st_mode)
        edit = self.proposal()
        undo = repair.apply(edit, edit.digest)
        self.assertEqual(self.source.read_bytes(), self.edited)
        self.assertEqual(stat.S_IMODE(self.source.stat().st_mode), mode)
        self.assertNotEqual(undo.digest, edit.digest)
        self.assertIn("+    return 1;", undo.diff)

        with self.assertRaises(PermissionError):
            repair.apply(undo, edit.digest)
        self.assertEqual(self.source.read_bytes(), self.edited)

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

    def test_rejects_invalid_direct_proposal_construction(self):
        for path, before, after in (
            ("../main.cpp", self.original, self.edited),
            ("src/main.py", self.original, self.edited),
            ("src/main.cpp", self.original, self.original),
            ("src/main.cpp", bytearray(self.original), self.edited),
            ("src/main.cpp", self.original, b"\0"),
            ("src/main.cpp", self.original, self.edited.replace(b"\r\n", b"\n")),
        ):
            with self.subTest(path=path, after=after):
                with self.assertRaises(ValueError):
                    repair.Proposal(self.root, path, before, after)
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_rejects_stale_source_even_outside_match(self):
        edit = self.proposal()
        changed = self.original.replace(b"main", b"test")
        self.source.write_bytes(changed)
        with self.assertRaisesRegex(ValueError, "changed"):
            repair.apply(edit, edit.digest)
        self.assertEqual(self.source.read_bytes(), changed)
        self.assert_no_temporary_files()

    def test_stale_undo_keeps_later_edits(self):
        self.require_supported_access()
        edit = self.proposal()
        undo = repair.apply(edit, edit.digest)
        self.source.write_bytes(b"// later edit\n")
        with self.assertRaisesRegex(ValueError, "changed"):
            repair.apply(undo, undo.digest)
        self.assertEqual(self.source.read_bytes(), b"// later edit\n")
        self.assert_no_temporary_files()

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
        self.require_supported_access()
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
        self.require_supported_access()
        self.source.write_bytes(b"// remove\n")
        edit = repair.propose(self.root, "src/main.cpp", "// remove\r\n", "")
        undo = repair.apply(edit, edit.digest)
        self.assertEqual(self.source.read_bytes(), b"")
        repair.apply(undo, undo.digest)
        self.assertEqual(self.source.read_bytes(), b"// remove\n")

    def test_rejects_unsafe_paths_before_target_access(self):
        unsafe = (
            "", ".", "../main.cpp", "src/../src/main.cpp",
            r"src\..\src\main.cpp", "/main.cpp", r"\main.cpp",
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
        self.assertTrue(self.source.parent.is_symlink())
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
        self.require_supported_access()
        edit = self.proposal()
        with patch.object(repair.os, "replace", side_effect=OSError("replace failed")):
            with self.assertRaisesRegex(OSError, "replace failed"):
                repair.apply(edit, edit.digest)
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_flush_failure_leaves_original_and_removes_temporary_file(self):
        self.require_supported_access()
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

        with patch.object(repair, "_check_access", side_effect=reject):
            self.assert_rejected_before_copy(edit, "Cannot verify")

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


class SimulatedWindowsAccessTests(RepairSandbox):
    """Exercise descriptor comparisons without requiring a Windows host."""

    def test_explicit_dacl_rejects_apply_before_copy(self):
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
        ):
            self.assert_rejected_before_copy(edit, "Windows access")

        self.assertEqual(len(inspected), 2)
        self.assertEqual(inspected[0], self.source)
        self.assertNotEqual(inspected[1], self.source)

    def test_explicit_dacl_rejects_undo_before_copy(self):
        undo = self.inverse_fixture()
        with (
            patch.object(repair, "_WINDOWS", True),
            patch.object(
                repair, "_windows_access",
                side_effect=[b"explicit-dacl", b"inherited-dacl"],
            ) as access,
        ):
            self.assert_rejected_before_copy(undo, "Windows access")
            self.assertEqual(access.call_count, 2)
        self.assertEqual(self.source.read_bytes(), self.edited)

    def test_matching_access_allows_apply_and_undo(self):
        edit = self.proposal()
        descriptor = b"matching-owner-group-dacl"
        with (
            patch.object(repair, "_WINDOWS", True),
            patch.object(repair, "_windows_access", return_value=descriptor) as access,
        ):
            undo = repair.apply(edit, edit.digest)
            self.assertEqual(self.source.read_bytes(), self.edited)
            self.assertEqual(access.call_count, 4)
            repair.apply(undo, undo.digest)
            self.assertEqual(access.call_count, 8)

        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_final_descriptor_mismatch_prevents_replace(self):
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

    def test_unreadable_descriptor_prevents_replace(self):
        edit = self.proposal()
        for index in range(4):
            descriptors = [b"same"] * index + [
                PermissionError("Descriptor unavailable")
            ]
            with self.subTest(read_number=index + 1):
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

    def test_empty_descriptors_are_not_accepted(self):
        edit = self.proposal()
        with (
            patch.object(repair, "_WINDOWS", True),
            patch.object(repair, "_windows_access", return_value=b""),
        ):
            self.assert_rejected_before_copy(edit, "Windows access")


class UnsupportedAccessTests(RepairSandbox):
    """Exercise unavailable ACL verification independently of the host OS."""

    def test_missing_getxattr_rejects_apply_before_copy(self):
        edit = self.proposal()
        with (
            patch.object(repair, "_WINDOWS", False),
            patch.object(repair.sys, "platform", "linux"),
            patch.object(repair.os, "getxattr", None, create=True),
        ):
            self.assert_rejected_before_copy(edit)

    def test_missing_getxattr_rejects_undo_before_copy(self):
        undo = self.inverse_fixture()
        with (
            patch.object(repair, "_WINDOWS", False),
            patch.object(repair.sys, "platform", "linux"),
            patch.object(repair.os, "getxattr", None, create=True),
        ):
            self.assert_rejected_before_copy(undo)
        self.assertEqual(self.source.read_bytes(), self.edited)

    def test_macos_acl_model_rejects_apply_even_with_getxattr(self):
        edit = self.proposal()
        with (
            patch.object(repair, "_WINDOWS", False),
            patch.object(repair.sys, "platform", "darwin"),
            patch.object(repair.os, "getxattr", create=True) as getxattr,
        ):
            self.assert_rejected_before_copy(edit)
            getxattr.assert_not_called()

    def test_macos_acl_model_rejects_undo_even_with_getxattr(self):
        undo = self.inverse_fixture()
        with (
            patch.object(repair, "_WINDOWS", False),
            patch.object(repair.sys, "platform", "darwin"),
            patch.object(repair.os, "getxattr", create=True) as getxattr,
        ):
            self.assert_rejected_before_copy(undo)
            getxattr.assert_not_called()
        self.assertEqual(self.source.read_bytes(), self.edited)

    def test_macos_without_getxattr_rejects_apply_and_undo(self):
        edit = self.proposal()
        with (
            patch.object(repair, "_WINDOWS", False),
            patch.object(repair.sys, "platform", "darwin"),
            patch.object(repair.os, "getxattr", None, create=True),
        ):
            self.assert_rejected_before_copy(edit)
            undo = self.inverse_fixture()
            self.assert_rejected_before_copy(undo)
        self.assertEqual(self.source.read_bytes(), self.edited)

    def test_other_posix_permission_models_are_not_assumed_to_be_linux(self):
        edit = self.proposal()
        for platform in ("freebsd14", "openbsd7", "sunos5"):
            with self.subTest(platform=platform):
                with (
                    patch.object(repair, "_WINDOWS", False),
                    patch.object(repair.sys, "platform", platform),
                    patch.object(repair.os, "getxattr", create=True) as getxattr,
                ):
                    self.assert_rejected_before_copy(edit)
                    getxattr.assert_not_called()

    def test_unsupported_filesystem_rejects_apply_and_undo_before_copy(self):
        edit = self.proposal()
        absent = getattr(errno, "ENODATA", 61)
        unsupported = getattr(errno, "ENOTSUP", 95)
        with (
            patch.object(repair, "_WINDOWS", False),
            patch.object(repair.sys, "platform", "linux"),
            patch.object(repair.errno, "ENODATA", absent, create=True),
            patch.object(
                repair.os, "getxattr", create=True,
                side_effect=OSError(unsupported, "ACL query unsupported"),
            ),
        ):
            self.assert_rejected_before_copy(edit)
            self.assert_rejected_before_copy(self.inverse_fixture())

    def test_unimplemented_acl_query_rejects_apply_and_undo_before_copy(self):
        edit = self.proposal()
        with (
            patch.object(repair, "_WINDOWS", False),
            patch.object(repair.sys, "platform", "linux"),
            patch.object(
                repair.os, "getxattr", create=True,
                side_effect=NotImplementedError("ACL query unavailable"),
            ),
        ):
            self.assert_rejected_before_copy(edit)
            self.assert_rejected_before_copy(self.inverse_fixture())

    def test_unverifiable_acl_result_is_not_treated_as_absent(self):
        edit = self.proposal()
        for result in (None, b"", False):
            with self.subTest(result=result):
                with (
                    patch.object(repair, "_WINDOWS", False),
                    patch.object(repair.sys, "platform", "linux"),
                    patch.object(
                        repair.os, "getxattr", create=True, return_value=result
                    ),
                ):
                    self.assert_rejected_before_copy(edit)

    def test_confirmed_absent_linux_acl_allows_apply_and_undo(self):
        edit = self.proposal()
        absent = getattr(errno, "ENODATA", 61)
        with (
            patch.object(repair, "_WINDOWS", False),
            patch.object(repair.sys, "platform", "linux"),
            patch.object(repair.errno, "ENODATA", absent, create=True),
            patch.object(
                repair.os, "getxattr", create=True,
                side_effect=OSError(absent, "No access ACL"),
            ) as getxattr,
        ):
            undo = repair.apply(edit, edit.digest)
            self.assertEqual(self.source.read_bytes(), self.edited)
            repair.apply(undo, undo.digest)
            self.assertEqual(getxattr.call_count, 8)
            for call in getxattr.call_args_list:
                self.assertEqual(call.args[1], "system.posix_acl_access")
                self.assertEqual(call.kwargs, {"follow_symlinks": False})

        self.assertEqual(self.source.read_bytes(), self.original)
        self.assert_no_temporary_files()


if os.name == "nt":
    class WindowsAccessTests(RepairSandbox):
        """Exercise real Windows descriptors on sandbox files."""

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
            self.assertEqual(self.source.read_bytes(), self.edited)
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

            self.assert_rejected_before_copy(self.proposal(), "Windows access")
            self.assertEqual(repair._windows_access(self.source), explicit)
            self.assertEqual(self.source.read_bytes(), self.original)

        def test_windows_explicit_dacl_rejects_undo_without_permission_loss(self):
            edit = self.proposal()
            undo = repair.apply(edit, edit.digest)
            inherited = repair._windows_access(self.source)
            self.set_explicit_windows_dacl()
            explicit = repair._windows_access(self.source)
            self.assertNotEqual(explicit, inherited)
            with self.source.open("r+b"):
                pass

            self.assert_rejected_before_copy(undo, "Windows access")
            self.assertEqual(repair._windows_access(self.source), explicit)
            self.assertEqual(self.source.read_bytes(), self.edited)

        def test_windows_unreadable_descriptor_prevents_replacement(self):
            edit = self.proposal()
            with patch.object(
                repair, "_windows_access",
                side_effect=PermissionError("Security descriptor unavailable"),
            ):
                self.assert_rejected_before_copy(edit, "descriptor unavailable")


if os.name == "posix":
    class PosixAccessTests(RepairSandbox):
        def test_owner_and_group_survive_apply_and_undo(self):
            self.require_supported_access()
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

            with patch.object(repair, "_posix_acl", side_effect=acl):
                self.assert_rejected_before_copy(edit)

        def test_different_access_acl_rejects_undo(self):
            undo = self.inverse_fixture()
            with patch.object(
                repair, "_posix_acl", side_effect=[b"custom-acl", None]
            ):
                self.assert_rejected_before_copy(undo)
            self.assertEqual(self.source.read_bytes(), self.edited)

        def test_acl_read_error_prevents_replacement(self):
            edit = self.proposal()
            absent = getattr(errno, "ENODATA", 61)
            with (
                patch.object(repair.sys, "platform", "linux"),
                patch.object(repair.errno, "ENODATA", absent, create=True),
                patch.object(
                    repair.os, "getxattr", create=True,
                    side_effect=PermissionError(errno.EACCES, "Access denied"),
                ) as getxattr,
            ):
                self.assert_rejected_before_copy(edit)
                getxattr.assert_called_once()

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


if os.name == "posix" and (
    sys.platform != "linux" or not callable(getattr(os, "getxattr", None))
):
    class NativeUnsupportedAccessTests(RepairSandbox):
        def test_native_unsupported_host_rejects_apply_and_undo(self):
            self.assert_rejected_before_copy(self.proposal())
            self.assert_rejected_before_copy(self.inverse_fixture())
            self.assertEqual(self.source.read_bytes(), self.edited)


if sys.platform == "darwin":
    class MacAccessTests(RepairSandbox):
        """Verify rejection with a real, non-inherited macOS access ACL."""

        def set_explicit_acl(self):
            import ctypes

            libc = ctypes.CDLL(None, use_errno=True)
            from_text = libc.acl_from_text
            from_text.argtypes = (ctypes.c_char_p,)
            from_text.restype = ctypes.c_void_p

            set_file = libc.acl_set_file
            set_file.argtypes = (
                ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p
            )
            set_file.restype = ctypes.c_int

            free = libc.acl_free
            free.argtypes = (ctypes.c_void_p,)
            free.restype = ctypes.c_int

            # Darwin ACL_TYPE_EXTENDED. Denying execute leaves the file writable.
            acl_type = 0x00000100
            acl = from_text(
                b"!#acl 1\n"
                b"group:ABCDEFAB-CDEF-ABCD-EFAB-CDEF0000000C:"
                b"everyone:12:deny:execute\n"
            )
            if not acl:
                error = ctypes.get_errno()
                raise OSError(error, os.strerror(error))
            try:
                if set_file(os.fsencode(self.source), acl_type, acl) != 0:
                    error = ctypes.get_errno()
                    if error == errno.ENOTSUP:
                        self.skipTest("Sandbox filesystem lacks extended ACLs")
                    raise OSError(error, os.strerror(error))
            finally:
                free(acl)

            with self.source.open("r+b"):
                pass

        def read_acl(self):
            import ctypes

            libc = ctypes.CDLL(None, use_errno=True)
            get_file = libc.acl_get_file
            get_file.argtypes = (ctypes.c_char_p, ctypes.c_int)
            get_file.restype = ctypes.c_void_p

            to_text = libc.acl_to_text
            to_text.argtypes = (
                ctypes.c_void_p, ctypes.POINTER(ctypes.c_ssize_t)
            )
            to_text.restype = ctypes.c_void_p

            free = libc.acl_free
            free.argtypes = (ctypes.c_void_p,)
            free.restype = ctypes.c_int

            acl = get_file(os.fsencode(self.source), 0x00000100)
            if not acl:
                error = ctypes.get_errno()
                raise OSError(error, os.strerror(error))
            try:
                length = ctypes.c_ssize_t()
                text = to_text(acl, ctypes.byref(length))
                if not text:
                    error = ctypes.get_errno()
                    raise OSError(error, os.strerror(error))
                try:
                    return ctypes.string_at(text, length.value)
                finally:
                    free(text)
            finally:
                free(acl)

        def assert_acl_preserved_on_rejection(self, proposal):
            self.set_explicit_acl()
            explicit = self.read_acl()
            self.assertIn(b"deny", explicit)
            self.assertIn(b"execute", explicit)
            self.assert_rejected_before_copy(proposal)
            self.assertEqual(self.read_acl(), explicit)

        def test_explicit_macos_acl_rejects_apply_without_permission_loss(self):
            self.assert_acl_preserved_on_rejection(self.proposal())
            self.assertEqual(self.source.read_bytes(), self.original)

        def test_explicit_macos_acl_rejects_undo_without_permission_loss(self):
            self.assert_acl_preserved_on_rejection(self.inverse_fixture())
            self.assertEqual(self.source.read_bytes(), self.edited)

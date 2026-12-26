---
title: Review and undo an edit
tags: [nero]
---

# Review and undo an edit

Preview a change to one C or C++ file, check the exact lines and approve the change before Nero replaces the file. To undo it, review and approve the reverse change.

The local Python library does not build or run your source code.

## Before you start

- Use Python 3.12 with the Nero project available for import.
- Work in a trusted local project. Save your files and pause automatic formatters, synchronization and other writers.
- Choose a regular UTF-8 source or header file no larger than 1 MiB. The edited version must also fit this limit.
- Use consistent LF or CRLF line endings.
- The file and its parent directories must not be symbolic links or junctions. The file must not have additional hard links.
- Keep a backup or version history. The undo proposal stays in memory.
- Have a separate trusted local approval interface available. It must display the project, file, diff and digest, and return the exact digest only after you approve.

**Without a trusted approval interface, stop after previewing.**

## Check permission support

A writable file can have additional rules controlling who can access it. These rules are called an access control list (ACL). Replacing a file without checking them could change its permissions.

| Environment | What Nero supports |
| --- | --- |
| Windows | Apply and undo when the replacement has the same owner, group and discretionary access control list (DACL) as the source. |
| Linux | Apply and undo when ownership, permission bits and the POSIX access ACL can be verified and preserved. |
| macOS, including APFS | Preview only. Nero cannot verify macOS extended ACLs through its Linux permission checks. |
| Other unsupported permission models | Preview only. Use an editor that preserves your filesystem's permissions. |

On Linux, Nero requires Python's `os.getxattr` interface and a filesystem that supports querying `system.posix_acl_access`. A confirmed absence of an ACL is acceptable. An unavailable, unsupported or unsuccessful ACL query is not.

On macOS, both apply and undo are refused before source text is copied into a temporary file. This protects files with explicit access rules that ordinary permission bits do not describe.

If your project relies on additional filesystem-specific security settings, use your usual permission-preserving editing workflow.

## Preview the change

For this example, choose a project with `src/main.cpp` containing exactly one `return 1;`. Change the project directory below to your own.

```python
from pathlib import Path

from companion.repair import apply, propose

project = Path("my-project").absolute()
edit = propose(project, "src/main.cpp", "return 1;", "return 2;")

print(edit.root)
print(edit.path)
print(edit.diff)
print(edit.digest)
```

You should see the original line marked `-`, the replacement marked `+` and a 64-character digest. The file is still unchanged.

Check the project directory, file name and surrounding lines. The search is literal, so it can also match text in a comment or string.

If the search matches more than once, include enough surrounding text to identify the intended change.

## Approve and apply

On a supported system, keep the Python session open. Review the same proposal in your trusted local approval interface. If you accept it, paste the digest returned by that interface when prompted:

```python
approval = input("Paste the approved edit digest: ")
undo = apply(edit, approval)
```

Do not substitute `edit.digest` for the approval. The digest identifies the change; it does not establish that someone reviewed it.

Reopen the file. You should see `return 2;`. The replacement keeps the existing LF or CRLF line-ending style and file permission bits.

Nero checks the current source contents before replacing the file. It creates an empty temporary file in the same directory and checks access permissions before copying any source text into it. It checks permissions again before atomically replacing the original.

If Nero cannot verify the access permissions, it refuses the replacement. The original file stays in place.

## Undo the change

Keep `undo` available until you are satisfied with the edit. It contains the original file contents and is not saved automatically.

```python
print(undo.root)
print(undo.path)
print(undo.diff)
print(undo.digest)
```

The reverse diff should remove `return 2;` and restore `return 1;`.

Review the reverse change separately in your trusted approval interface. Paste its approval when prompted:

```python
undo_approval = input("Paste the approved undo digest: ")
redo = apply(undo, undo_approval)
```

Reopen the file to confirm the original contents are back. A redo also needs its own review.

Undo checks the current contents and permissions again. It will not overwrite later edits or replace a file whose access permissions cannot be verified and preserved.

## If something goes wrong

- **No match or multiple matches:** Include more surrounding text in the search. Check spelling and indentation.
- **Approval rejected:** Check that the approval belongs to the displayed proposal. Do not reuse the forward approval for undo.
- **Source changed:** Inspect the current file and create a new proposal against that version. Do not overwrite later work.
- **Invalid path or file:** Use a project-relative source path without `..`. Check for links, unsupported extensions, mixed line endings, invalid UTF-8 or a file exceeding the size limit.
- **Windows access permissions cannot be preserved:** The source was not replaced. Check the file's **Properties → Security → Advanced** settings. If it has custom permissions, use your normal permission-preserving editing workflow instead.
- **Cannot verify the POSIX access ACL:** The source was not replaced. On macOS and other unsupported systems, use the preview to review the change, then make it with an editor that preserves the file's ACL. On Linux, check whether your Python installation and filesystem support access ACL queries.
- **Ownership or POSIX ACL mismatch:** The replacement would change access permissions. Use an editor that supports your project's ownership and ACL requirements.
- **Replacement failed:** Check write permissions, free space and open file locks. Inspect the file before trying again.
- **Undo refused:** Keep the edited file and the reverse diff. Review any later changes before restoring the intended lines with a permission-preserving editor.
- **Python session closed:** The in-memory undo proposal is gone. Use your backup or version history, or review a new reverse edit against the current file.

Do not weaken or reset file permissions to force an edit or undo.

[Start Here](Start%20Here.md)

---
title: Review and undo an edit
tags: [nero]
---

# Review and undo an edit

Preview a change to one C or C++ source file, check the exact lines, and approve it before anything is written. You can review and approve the reverse change to undo it.

This is a local Python library. It does not build or run your source code.

## Before you start

- Use Python 3.12 with the Nero project available for import.
- Work in a trusted local project. Save your files and pause automatic formatters, synchronization and other writers until you finish.
- Use a regular UTF-8 source or header file no larger than 1 MiB. The file and its parent directories must not be links or junctions.
- Have a separate trusted local approval interface available. It must show the project, file, diff and digest, and return the exact digest only after you approve. Without that interface, stop after previewing.

## Preview the change

For this example, use a project with `src/main.cpp` containing exactly one `return 1;`. Change the project directory below to your own.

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

You should see the old line marked `-`, the replacement marked `+`, and a 64-character digest. The file is still unchanged.

Check the surrounding lines as well as the replacement. The search is literal, so it can also match text in a comment or a string.

## Approve and apply

Keep the Python session open. Review the same proposal in your trusted local approval interface. If you accept it, paste the digest returned by that interface when prompted:

```python
approval = input("Paste the approved edit digest: ")
undo = apply(edit, approval)
```

Do not substitute `edit.digest` for the approval. The digest identifies the change; it does not establish that someone reviewed it.

Reopen the file. You should see `return 2;`. The replacement keeps the file's permission bits and existing LF or CRLF line-ending style.

## Undo the change

Keep `undo` available until you are satisfied with the edit. It contains the original file contents and is not saved automatically.

```python
print(undo.root)
print(undo.path)
print(undo.diff)
print(undo.digest)
```

The reverse diff should remove `return 2;` and restore `return 1;`. Review it separately in the trusted approval interface, then paste its approval:

```python
undo_approval = input("Paste the approved undo digest: ")
redo = apply(undo, undo_approval)
```

Reopen the file to confirm the original contents are back. A redo also needs its own review.

## If something goes wrong

- **No match or multiple matches:** Include more surrounding text in the search. Check spelling and indentation.
- **Approval rejected:** Check that the approval belongs to the displayed proposal. Do not reuse the forward approval for undo.
- **Source changed:** Stop and inspect the current file. Create a new proposal against that version rather than overwriting later work.
- **Invalid path or file:** Use a project-relative source path without `..`. Check for links, unsupported extensions, mixed line endings, invalid UTF-8 or a file exceeding the size limit.
- **Replacement failed:** Check write permissions, free space and open file locks. Inspect the file before trying again.
- **Python session closed:** The in-memory undo proposal is gone. Use your saved backup or version history, or review a new reverse edit against the current file.

[Start Here](Start%20Here.md)

"""Offline PC project operations. No project file supplies executable arguments."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FILES = ("cli/nero.py", "host/projects.py", "templates/catalog.json", "adapters/presence.py", "host/devices.py",
         "integration/lifecycle.py", "adapters/local_app.py", "adapters/title_export.py",
         "adapters/ps5/discovery.py", "adapters/ps5/versions.py", "adapters/ps5/ftpsrv.py", "adapters/ps5/apps.py")
FILES += (
    "companion/__init__.py",
    "companion/commands.py",
    "companion/control.py",
    "companion/editor.py",
    "companion/local.py",
    "companion/mapping.py",
    "companion/panel.py",
    "companion/project.py",
    "companion/repair.py",
    "companion/replay.py",
    "companion/session.py",
    "companion/settings.py",
    "companion/steering.py",
    "companion/telemetry.py",
    "companion/vision.py",
    "companion/workflow.py",
    "mcp/core.py",
    "mcp/server.py",
)
TEMPLATES = ("text", "graphics", "menu", "networking", "utility", "2d", "tests")
HEX = re.compile(r"[0-9a-f]{64}")
TIMEOUT = 300


class Error(Exception):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def linked(path):
    return path.is_symlink() or path.is_junction()


def regular(path):
    if linked(path) or not path.is_file() or path.stat().st_nlink != 1:
        raise Error(f"Expected an ordinary private file: {path.name}")
    return path


def directory(path):
    if linked(path) or not path.is_dir():
        raise Error(f"Expected an ordinary directory: {path.name}")
    return path


def exists(path):
    return os.path.lexists(path)


def catalog():
    data = json.loads(regular(ROOT / FILES[2]).read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or set(data) != set(TEMPLATES)
        or not all(isinstance(v, str) and v.strip() for v in data.values())
    ):
        raise Error("Invalid template catalog")
    return data


def child(name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name) or re.fullmatch(
        r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", name, re.I
    ):
        raise Error("Use a new direct child name with letters, digits, - or _")
    return Path.cwd() / name


def destination(value):
    path = Path(value)
    if not value.strip() or ".." in path.parts or not path.name:
        raise Error("Invalid installation directory")
    if os.name == "nt" and (
        path.drive and not path.is_absolute() or path.drive.startswith("\\\\")
    ):
        raise Error("Use a local directory")
    path = Path.cwd() / path
    for parent in reversed(path.parents):
        directory(parent)
    if (
        path == ROOT
        or path == Path.cwd()
        or path in ROOT.parents
        or path in Path.cwd().parents
    ):
        raise Error("Refusing active directory")
    if not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9 _.-]*", path.name
    ) or path.name.endswith((" ", ".")):
        raise Error("Invalid directory name")
    return path


def create(folder, files):
    if exists(folder):
        raise Error("Destination already exists")
    folder.mkdir()
    made = []
    try:
        for name, data in files.items():
            target = folder / name
            if target.parent != folder and target.parent not in made:
                target.parent.mkdir()
                made.append(target.parent)
            with target.open("xb") as stream:
                made.append(target)
                stream.write(data)
    except Exception:
        for item in reversed(made):
            if not linked(item):
                item.rmdir() if item.is_dir() else item.unlink()
        folder.rmdir()
        raise


def init(name, template):
    source = catalog()[template]
    meta = {"version": 1, "name": name, "template": template}
    create(
        child(name),
        {"nero.json": (json.dumps(meta) + "\n").encode(), "main.c": source.encode()},
    )
    return f"Created {name} ({template})"


def package():
    files = {name: regular(ROOT / name).read_bytes() for name in FILES}
    manifest = {name: digest(data) for name, data in files.items()}
    files["nero-install.json"] = json.dumps(manifest, sort_keys=True).encode()
    return files


def install(value, remove=False):
    folder = destination(value)
    files = package()
    if not remove:
        create(folder, files)
        return "Installed PC host tools"
    directory(folder)
    dirs = {Path(name).parent for name in FILES}
    expected = {Path(name) for name in files} | dirs
    actual = set()
    for base in [Path("."), *dirs]:
        for item in directory(folder / base).iterdir():
            if linked(item):
                raise Error("Refusing linked installation entry")
            actual.add(item.relative_to(folder))
    if actual != expected:
        raise Error("Unrecognized or incomplete installation")
    for name, data in files.items():
        if regular(folder / name).read_bytes() != data:
            raise Error(f"Changed installation file: {name}")
    for name in files:
        regular(folder / name).unlink()
    for name in sorted(dirs, key=lambda item: len(item.parts), reverse=True):
        directory(folder / name).rmdir()
    folder.rmdir()
    return "Uninstalled PC host tools"


def compiler():
    windows = os.name == "nt"
    name = "zig.exe" if windows else "cc"
    cwd = Path.cwd().resolve()
    paths = []
    for entry in os.get_exec_path():
        p = Path(entry)
        try:
            if not p.is_absolute() or not p.is_dir():
                continue
            p = p.resolve(strict=True)
        except (OSError, RuntimeError):
            # Ignore inaccessible imported Windows search paths under WSL.
            continue
        if p != cwd and cwd not in p.parents:
            paths.append(str(p))
    # Explicit paths avoid Windows current-directory executable lookup.
    for entry in paths:
        candidate = Path(entry) / name
        try:
            if not candidate.is_file() or not os.access(candidate, os.X_OK):
                continue
            exe = candidate.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if cwd not in exe.parents:
            return [str(exe)] + (["cc"] if windows else []), os.pathsep.join(paths)
    raise Error(f"Trusted {name} not found on PATH outside the project")


def invoke(argv, path, work):
    env = {
        k: os.environ[k]
        for k in ("SystemRoot", "WINDIR", "SYSTEMROOT")
        if k in os.environ
    }
    env.update(
        PATH=path,
        TEMP=str(work),
        TMP=str(work),
        TMPDIR=str(work),
        HOME=str(work),
        USERPROFILE=str(work),
        ZIG_LOCAL_CACHE_DIR=str(work / "local"),
        SOURCE_DATE_EPOCH="946684800",
        ZERO_AR_DATE="1",
        LC_ALL="C",
    )
    # A trusted host may supply a shared cache for the compiler's runtime.
    # Never reuse project-local object files from a previous compilation.
    cache = os.environ.get("ZIG_GLOBAL_CACHE_DIR")
    if cache:
        external = Path(cache)
        if not external.is_absolute() or external.resolve().is_relative_to(
            Path.cwd().resolve()
        ):
            raise Error("Set the compiler cache outside the project")
        env["ZIG_GLOBAL_CACHE_DIR"] = str(external.resolve())
    else:
        env["ZIG_GLOBAL_CACHE_DIR"] = str(work / "global")
    try:
        result = subprocess.run(
            argv,
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=TIMEOUT,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise Error("Compiler timeout") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout).decode("utf-8", "replace")[:8192]
        raise Error("Compiler failed: " + detail.strip())
    return result.stdout.decode("utf-8", "replace").strip()


def doctor():
    catalog()
    cmd, path = compiler()
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        version = invoke(cmd + ["--version"], path, Path(tmp))
    return "PC host ready: " + version.split("\n")[0] + "; native PS5 unsupported"


def project():
    root = Path.cwd()
    meta = json.loads(regular(root / "nero.json").read_text(encoding="utf-8"))
    if (
        not isinstance(meta, dict)
        or set(meta) != {"version", "name", "template"}
        or type(meta["version"]) is not int
        or meta["version"] != 1
        or meta["template"] not in TEMPLATES
        or not isinstance(meta["name"], str)
    ):
        raise Error(
            "Invalid nero.json; commands and custom build options are not supported"
        )
    child(meta["name"])
    return root


def state(root):
    folder = root / ".nero"
    if not exists(folder):
        folder.mkdir()
    return directory(folder)


def records(folder):
    path = folder / "history.json"
    if not exists(path):
        return []
    rows = json.loads(regular(path).read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise Error("Invalid build history")
    for row in rows:
        if (
            not isinstance(row, dict)
            or set(row) != {"source", "artifact", "tool"}
            or not all(isinstance(v, str) and HEX.fullmatch(v) for v in row.values())
        ):
            raise Error("Invalid build history entry")
    return rows


def write(path, data):
    if exists(path):
        regular(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
        except Exception:
            stream.close()
            temp.unlink()
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def matches(path, sha):
    return exists(path) and digest(regular(path).read_bytes()) == sha


def recover(folder, rows):
    if not rows:
        raise Error("No known good build to restore")
    sha = rows[-1]["artifact"]
    saved = folder / (sha + ".good")
    data = regular(saved).read_bytes()
    if digest(data) != sha:
        raise Error("Known good copy failed SHA256 verification")
    write(folder / "app.bin", data)
    return "Restored verified artifact " + sha


def history(restore=False):
    folder = state(project())
    rows = records(folder)
    if restore:
        return recover(folder, rows)
    return json.dumps(rows, indent=2)


def build(clean=False, check=False):
    root = project()
    folder = state(root)
    rows = records(folder)
    output = folder / "app.bin"
    source = regular(root / "main.c").read_bytes()
    sha = digest(source)
    cmd, path = compiler()
    # Exclude temporary directory names and build timestamps from host outputs.
    flags = ["-std=c11", "-Wall", "-Wextra", "-pedantic", "-g0", "-s", "main.c", "-o", "app.exe"]
    tool = digest(json.dumps([cmd, flags, Path(cmd[0]).stat().st_mtime_ns]).encode())
    altered = False
    if rows:
        last = rows[-1]
        good = matches(output, last["artifact"])
        altered = not good
        backup = folder / (last["artifact"] + ".good")
        if (
            not clean
            and not check
            and good
            and last["source"] == sha
            and last["tool"] == tool
            and matches(backup, last["artifact"])
        ):
            return "Verified cache hit " + last["artifact"]
    try:
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            stage = Path(tmp)
            (stage / "main.c").write_bytes(source)
            invoke(cmd + flags, path, stage)
            data = regular(stage / "app.exe").read_bytes()
            if not data:
                raise Error("Compiler produced an empty artifact")
            if regular(root / "main.c").read_bytes() != source:
                raise Error("main.c changed during compilation; retry")
            if check:
                return "Compile check passed; no code executed"
            artifact = digest(data)
            saved = folder / (artifact + ".good")
            if not matches(saved, artifact):
                write(saved, data)
            if not matches(saved, artifact):
                raise Error("Staged artifact verification failed")
            row = {"source": sha, "artifact": artifact, "tool": tool}
            write(output, data)
            if not matches(output, artifact):
                raise Error("Output verification failed")
            write(folder / "history.json", json.dumps(rows + [row]).encode())
    except (Error, OSError) as exc:
        if rows and not check:
            try:
                recover(folder, rows)
            except (Error, OSError) as recovery:
                raise Error(f"{exc}; recovery failed: {recovery}") from exc
            raise Error(f"{exc}; restored last known good artifact") from exc
        raise
    return (
        ("Altered or missing output detected; " if altered else "")
        + "Built PC artifact "
        + artifact
    )
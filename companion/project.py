"""Review a complete set of inputs before building in a new private directory."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def ordinary(path, limit):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or path.is_junction()
            or info.st_size > limit):
        raise ValueError(f"Not an ordinary file within the size limit: {path.name}")
    return path.read_bytes()


def relative(name):
    if not isinstance(name, str) or len(name) > 200:
        raise ValueError("Invalid input name")
    for part in name.split('/'):
        if (not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', part) or part.endswith('.')
                or re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)', part.split('.')[0])):
            raise ValueError("Use ordinary project-relative input names")
    return name


def tool(name, root):
    for directory in os.get_exec_path():
        if not Path(directory).is_absolute():
            continue
        candidate = Path(directory) / (name + ('.exe' if os.name == 'nt' else ''))
        if candidate.is_file() and os.access(candidate, os.X_OK):
            if not candidate.resolve().is_relative_to(root):
                return str(candidate.absolute())
    raise ValueError(f"Install {name} outside your project and add it to PATH")


class Project:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        raw = ordinary(self.root / 'nero-session.json', 65536)
        config = json.loads(raw)
        if not isinstance(config, dict) or set(config) != {'name', 'recipe', 'inputs'}:
            raise ValueError('Expected name, recipe and inputs')
        self.name, self.recipe = config['name'], config['recipe']
        if not isinstance(self.name, str) or not re.fullmatch(r'[\w -]{1,60}', self.name):
            raise ValueError('Use a short project name')
        names = config['inputs']
        if not isinstance(names, list) or not 1 <= len(names) <= 512:
            raise ValueError('List 1 to 512 files')
        seen = {'app', 'app.exe', 'out', 'nero-session.json'}
        self.files = {}
        total = 0
        for name in names:
            key = relative(name).casefold()
            if key in seen or key.split('/')[0] in {'app', 'app.exe', 'out'}:
                raise ValueError('Duplicate or reserved input')
            seen.add(key)
            path = self.root / name
            for parent in path.parents:
                if parent == self.root:
                    break
                if parent.is_symlink() or parent.is_junction():
                    raise ValueError('Linked folder')
            data = ordinary(path, 32 << 20)
            total += len(data)
            if total > 128 << 20:
                raise ValueError('Maximum staged size is 128 MiB')
            self.files[name] = data
        self.output = 'app.exe' if os.name == 'nt' else 'app'
        sources = [n for n in names if n.endswith(('.c', '.cc', '.cpp', '.cxx'))]
        if self.recipe in ('c', 'c++') and sources:
            cc = 'cc' if self.recipe == 'c' else 'c++'
            compiler = [tool('zig', self.root), cc] if os.name == 'nt' else [tool(cc, self.root)]
            self.commands = [[*compiler, '-I.', *sources, '-o', self.output]]
        elif self.recipe == 'make' and 'Makefile' in names:
            self.commands = [[tool('make', self.root)]]
        elif self.recipe == 'cmake' and 'CMakeLists.txt' in names:
            cmake = tool('cmake', self.root)
            self.commands = [[cmake, '-S', '.', '-B', 'out'], [cmake, '--build', 'out']]
            self.output = 'out/' + self.output
        else:
            raise ValueError('Check recipe and declared source or build files')
        self.plan = dict(name=self.name, recipe=self.recipe, commands=self.commands,
                         files={n: digest(d) for n, d in self.files.items()}, manifest=digest(raw))
        self.approval = digest(json.dumps(self.plan, sort_keys=True).encode())

    def build(self, approval):
        if approval != self.approval or Project(self.root).approval != approval:
            raise ValueError('Review the current build plan first')
        return Build(self)


class Build:
    def __init__(self, project):
        self.temp = tempfile.TemporaryDirectory(prefix='nero-session-')
        self.folder = Path(self.temp.name)
        try:
            for name, content in project.files.items():
                target = self.folder / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as f:
                    f.write(content)
            for argv in project.commands:
                subprocess.run(argv, cwd=self.folder, check=True, timeout=300,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
            self.path = self.folder / project.output
            if not self.path.resolve().is_relative_to(self.folder.resolve()):
                raise ValueError('Build output outside staging')
            self.sha = digest(ordinary(self.path, 128 << 20))
            self.plan = project.approval
        except BaseException:
            self.close()
            raise

    def verify(self):
        if digest(ordinary(self.path, 128 << 20)) != self.sha:
            raise ValueError('Build output changed')

    def close(self):
        self.temp.cleanup()

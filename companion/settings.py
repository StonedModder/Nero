"""Opt-in per-folder preferences. Do not persist authority or captured content."""
import json
import os
from pathlib import Path
import tempfile
from .project import digest, ordinary


def location(project):
    folder = Path.home() / '.nero-companion'
    if folder.is_symlink() or folder.is_junction():
        raise ValueError('Preferences folder cannot be a link')
    return folder / (digest(os.fsencode(project.root)) + '.json')


def read(project):
    path = location(project)
    if path.exists():
        data = json.loads(ordinary(path, 1024))
        if type(data) is dict and type(data.get('pace')) is int and 50 <= data['pace'] <= 1000:
            return data['pace']
        raise ValueError('Remove the invalid pace file from .nero-companion')
    return 100


def save(project, pace):
    if type(pace) is not int or not 50 <= pace <= 1000:
        raise ValueError('Select 50 to 1000 ms')
    path = location(project)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(json.dumps({'pace': pace}).encode())
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)

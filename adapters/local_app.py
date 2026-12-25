"""Local, opt-in project lease. No tool can provide a program, path or process ID."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time

LIMIT = 64 * 1024 * 1024


def _snapshot(projects, path, expected):
    with projects.regular(path).open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if not 0 < len(data) <= LIMIT or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Build verification failed")
    return data


class _Local:
    capabilities = frozenset(("status", "install", "launch", "stop"))

    def __init__(self, projects, core, binding, data, folder):
        self.projects, self.core = projects, core
        self.binding, self.data = binding, data
        self.path = folder / "app.exe"
        self.work = folder / "work"
        self.work.mkdir()
        self.child = None
        self.instance = ""
        self.phase = "absent"
        self.timer = None
        self.lock = threading.RLock()

    def _verify(self):
        try:
            self.projects.directory(self.path.parent)
            self.projects.directory(self.work)
            _snapshot(self.projects, self.path, self.binding.sha256)
        except (OSError, self.projects.Error, ValueError):
            raise self.core.Failure("wrong_build") from None

    def observe(self, deadline, cancel):
        with self.lock:
            self.core.check(deadline, cancel)
            if self.phase != "absent":
                self._verify()
            if self.child is not None:
                code = self.child.poll()
                if code not in (None, 0):
                    raise self.core.Failure("app_failed")
                self.phase = "running" if code is None else "exited"
            obs = self.core.Observation(self.binding, self.phase, self.instance)
            if self.phase == "stopped":
                self.instance = ""
            return obs

    def _close(self, end):
        child = self.child
        if child is None:
            return
        if self.timer is not None:
            self.timer.cancel()
        if not child.stdin.closed:
            child.stdin.close()
        try:
            child.wait(timeout=max(0, min(0.3, (end - time.monotonic()) / 2)))
        except subprocess.TimeoutExpired:
            # Only our own direct child. Never accept a PID, title or process name.
            child.terminate()
            try:
                child.wait(timeout=max(0, (end - time.monotonic()) / 2))
            except subprocess.TimeoutExpired:
                child.kill()
                try:
                    child.wait(timeout=max(0, end - time.monotonic()))
                except subprocess.TimeoutExpired:
                    raise self.core.Failure("unconfirmed") from None
        self.child, self.instance, self.phase = None, "", "stopped"

    def _expire(self, child):
        with self.lock:
            if self.child is child:
                instance = self.instance
                self._close(time.monotonic() + 2)
                self.instance = instance

    def abort(self):
        with self.lock:
            self._close(time.monotonic() + 2)

    def change(self, action, instance, deadline, cancel):
        with self.lock:
            self.core.check(deadline, cancel)
            if action == "install":
                with self.path.open("xb") as stream:
                    stream.write(self.data)
                self.path.chmod(0o500)
                self.phase = "installed"
            elif action == "stop" and instance and instance == self.instance:
                if self.child is None and self.phase == "stopped":
                    # Expiry already reaped this exact instance after the last observation.
                    # Consume its pending receipt just as an explicit close would.
                    self.instance = ""
                else:
                    self._close(deadline)
            elif action == "launch" and instance:
                if self.child is not None:
                    if self.child.poll() is None:
                        raise self.core.Failure("unconfirmed")
                    self._close(deadline)
                self._verify()
                env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
                env.update({k: str(self.work) for k in ("HOME", "USERPROFILE", "TMP", "TEMP", "TMPDIR")})
                self.core.check(deadline, cancel)
                self.child = subprocess.Popen([str(self.path)], cwd=self.work, env=env,
                                              stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL, shell=False, close_fds=True)
                self.instance = instance
                self.timer = threading.Timer(300, self._expire, (self.child,))
                self.timer.daemon = True
                self.timer.start()
                try:
                    self.child.wait(timeout=min(0.1, max(0, deadline - time.monotonic())))
                except subprocess.TimeoutExpired:
                    pass
            else:
                raise self.core.Failure("wrong_instance")


@contextmanager
def host_session(projects, core, approved_sha):
    """Only local startup chooses a trusted project and pins its exact PC build."""
    if not isinstance(approved_sha, str) or not projects.HEX.fullmatch(approved_sha):
        raise ValueError("Supply the full SHA-256 printed by build")
    root = projects.project()
    for path in (*root.parents, root):
        projects.directory(path)
    meta = json.loads(projects.regular(root / "nero.json").read_text("utf-8"))
    if meta["name"] != root.name:
        raise ValueError("Project name differs from its folder")
    state = projects.directory(root / ".nero")
    rows = projects.records(state)
    if not rows or rows[-1]["artifact"] != approved_sha:
        raise ValueError("Not the selected build")
    _snapshot(projects, root / "main.c", rows[-1]["source"])
    data = _snapshot(projects, state / "app.bin", approved_sha)
    binding = core.Binding("host", root.name, approved_sha)
    with tempfile.TemporaryDirectory(prefix="nero-app-") as tmp:
        provider = _Local(projects, core, binding, data, Path(tmp).resolve())
        try:
            yield core.Lifecycle(binding, provider)
        finally:
            try:
                provider.abort()
            except Exception:
                raise ValueError("App close not confirmed") from None

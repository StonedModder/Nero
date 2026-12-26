"""One trusted, locally selected app connection. No remote shell and no device discovery."""

from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
import threading
from time import monotonic
from typing import Protocol
from adapters.controls import play_goal
from integration.session import BUTTONS, DEMO_APP, Connection, Identity, Session, title_build, verify_build


class Launcher(Protocol):
    """Local development integration. The lease holds the exclusive device lock.

    Providers must authenticate the paired app, check the file digest again at
    deployment, check focus at each tap and release on lost connection. On
    timeout or context exit they must close the lease and release controls.
    For a title, the second argument is its staged folder. Verify the complete
    export against the pinned app and digest, not just the frame routing tag.
    """

    def lease(
        self,
        app: str,
        binary: Path,
        sha256: str,
        deadline: float,
        cancel: threading.Event,
    ): ...


@contextmanager
def open_app(
    provider: Launcher | None, folder: Path, approved_sha: str, cancel: threading.Event,
    *, app: str = DEMO_APP,
):
    if provider is None:
        raise RuntimeError("No paired development launcher. No app was started.")
    if cancel.is_set():
        raise InterruptedError
    if app == DEMO_APP:
        key = verify_build(Path(__file__).resolve().parents[1], folder, approved_sha)
        target = folder / "nero.elf"
    else:
        # The trusted launcher checks the full staged folder under its root.
        key = title_build(app, approved_sha)
        target = folder
    deadline = monotonic() + 30
    if cancel.is_set():
        raise InterruptedError
    with provider.lease(app, target, approved_sha, deadline, cancel) as pair:
        ident: Identity
        link: Connection
        ident, link = pair
        if cancel.is_set() or monotonic() >= deadline:
            raise InterruptedError
        if ident != Identity("app", app, key, ident.session, approved_sha):
            raise PermissionError("The running app did not match the approved build")
        session = Session(link, ident, app=app)
        try:
            if cancel.is_set() or monotonic() >= deadline:
                raise InterruptedError
            yield session
        finally:
            session.release_all()


class Pilot:
    """Each step is a single action followed by a new image, never a blind retry."""

    def __init__(self, session, dispatch, save=None):
        self.session = session
        self.dispatch = dispatch
        self.stop_event = threading.Event()
        self.save = save
        self.current = None
        self._gate = threading.Lock()

    def stop(self):
        self.stop_event.set()
        self.session.release_all()

    def _call(self, op, **args):
        if self.stop_event.is_set():
            raise InterruptedError("Session stopped")
        result = self.dispatch(dict(version=1, operation=op, **args), self.stop_event)
        if not result["ok"]:
            raise RuntimeError(result["error"])
        return result

    def step(self, button=None):
        if not self._gate.acquire(False):
            raise RuntimeError("An action is already in progress")
        try:
            if button is not None:
                if (
                    button not in BUTTONS
                    or not self.current
                    or self.current is not self.session.latest
                ):
                    raise ValueError("Observe the active session first")
                self._call("input", button=button)
            result = self._call("capture")
            new = self.session.latest
            if new is None or result["frame"] != new.compact() or new is self.current:
                raise RuntimeError("The app did not supply a new picture")
            self.current = new
            if self.save:
                self.save(button, new)
            return new
        except Exception:
            self.stop()
            raise
        finally:
            self._gate.release()

    def press(self, session, button):
        if session != self.session.identity.session:
            raise PermissionError("Different session")
        self.step(button)

    def collect_three(self, max_moves=64):
        """Choose only from the current picture. Start on a visible map."""
        if not self.current:
            self.step()
        try:

            def visible():
                shot = self.current
                if shot is None or self.stop_event.is_set():
                    raise InterruptedError
                return shot.frame

            return play_goal(
                visible, self, self.session.identity.session, max_moves=max_moves
            )
        except Exception:
            self.stop()
            raise

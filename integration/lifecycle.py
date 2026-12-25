"""Project lifecycle v1. Bind a trusted adapter before accepting tool requests."""
from __future__ import annotations

import re
import secrets
import threading
import time
from typing import NamedTuple, Protocol


class Binding(NamedTuple):
    target: str
    app: str
    sha256: str


class Observation(NamedTuple):
    binding: Binding
    state: str
    instance: str = ""


class Provider(Protocol):
    """Already authorized for one build; enforce the deadline inside every call."""
    capabilities: frozenset[str]

    def observe(self, deadline: float, cancel: threading.Event) -> Observation: ...

    def abort(self) -> None: ...

    def change(self, action: str, instance: str, deadline: float,
               cancel: threading.Event) -> None: ...


class Failure(Exception):
    pass


def check(deadline, cancel):
    if cancel.is_set():
        raise Failure("cancelled")
    if time.monotonic() >= deadline:
        raise Failure("timeout")


def error(code):
    return {"ok": False, "error": code}


class Lifecycle:
    """One serialized lease. A write acknowledgment is never an observation."""

    def __init__(self, binding: Binding, provider: Provider):
        if (not isinstance(binding, Binding) or binding.target not in ("host", "ps5")
                or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", binding.app)
                or not re.fullmatch(r"[0-9a-f]{64}", binding.sha256)):
            raise ValueError("Invalid binding")
        self.binding, self.provider = binding, provider
        caps = provider.capabilities
        if "status" not in caps:
            raise ValueError("Readback required")
        self.actions = ["status"]
        if "install" in caps:
            self.actions.append("install")
        if {"launch", "stop"} <= caps:
            self.actions.extend(["launch", "stop", "restart"])
        self._busy = threading.Lock()
        self._instance = ""
        self._last = None
        self._revision = None
        self._uncertain = False

    def tools(self):
        return [{"name": "app", "description": "Manage only the preselected build. Check status first.",
                 "inputSchema": {"type": "object", "additionalProperties": False,
                                 "required": ["action"], "properties": {
                                     "action": {"type": "string", "enum": list(self.actions)},
                                     "version": {"type": "integer", "const": 1},
                                     "timeout_ms": {"type": "integer", "minimum": 1, "maximum": 5000},
                                     "if_revision": {"type": "string", "pattern": "^[a-f0-9]{16}$"}}}}]

    def dispatch(self, request, stop):
        return self.request(request, stop), []

    def _read(self, end, cancel):
        check(end, cancel)
        obs = self.provider.observe(end, cancel)
        check(end, cancel)
        if not isinstance(obs, Observation) or obs.binding != self.binding:
            raise Failure("wrong_build")
        if obs.state == "stopped" and self._instance and self._instance == obs.instance:
            # The adapter may reap a child at its lifetime limit, between requests.
            self._instance = ""
            obs = obs._replace(instance="")
        if obs.state not in ("absent", "installed", "running", "exited", "stopped"):
            raise Failure("unconfirmed")
        if obs.instance != self._instance or (obs.state in ("running", "exited")) != bool(obs.instance):
            raise Failure("wrong_instance")
        if obs != self._last:
            self._last, self._revision = obs, secrets.token_hex(8)
        return obs

    def _change(self, action, end, cancel):
        check(end, cancel)
        instance = secrets.token_hex(16) if action == "launch" else self._instance
        self._uncertain = True
        self.provider.change(action, instance, end, cancel)
        self._instance = "" if action == "stop" else instance
        obs = self._read(end, cancel)
        if obs.state not in {"install": ("installed",), "launch": ("running", "exited"),
                             "stop": ("stopped",)}[action]:
            raise Failure("unconfirmed")
        self._uncertain = False
        return obs

    def request(self, msg, cancel=None):
        if type(msg) is not dict or msg.keys() - {"version", "operation", "action", "timeout_ms", "if_revision"}:
            return error("invalid")
        op, timeout = msg.get("action"), msg.get("timeout_ms", 3000)
        version = msg.get("version", 1)
        rev = msg.get("if_revision", "")
        if (msg.get("operation") != "app" or type(version) is not int or version != 1
                or type(timeout) is not int or not 1 <= timeout <= 5000 or type(op) is not str
                or ("if_revision" in msg and (type(rev) is not str or not re.fullmatch("[0-9a-f]{16}", rev)))):
            return error("invalid")
        if op not in self.actions:
            return error("unsupported")
        if not self._busy.acquire(False):
            return error("busy")
        try:
            if self._uncertain:
                return error("reconnect_required")
            cancel = cancel or threading.Event()
            end = time.monotonic() + timeout / 1000
            obs = self._read(end, cancel)
            if rev and rev == self._revision and op == "status":
                return {"ok": True, "unchanged": True}
            if rev and rev != self._revision and op != "status":
                return error("stale_revision")
            if op == "install" and obs.state == "absent":
                obs = self._change("install", end, cancel)
            if op in ("stop", "restart") and obs.state in ("running", "exited"):
                obs = self._change("stop", end, cancel)
            if op in ("launch", "restart"):
                if obs.state == "absent":
                    return error("install_required")
                if obs.state in ("installed", "stopped", "exited"):
                    obs = self._change("launch", end, cancel)
            return {"ok": True, "target": self.binding.target, "app": self.binding.app,
                    "build": self.binding.sha256[:16], "state": obs.state, "revision": self._revision}
        except Failure as exc:
            code = str(exc)
            if self._uncertain or self._instance:
                self._uncertain = True
                try:
                    self.provider.abort()
                except Exception:
                    return error("cleanup_unconfirmed")
            return error(code if code in ("cancelled", "timeout", "unconfirmed", "wrong_build",
                                          "wrong_instance", "app_failed") else "unavailable")
        except Exception:
            self._uncertain = True
            try:
                self.provider.abort()
            except Exception:
                return error("cleanup_unconfirmed")
            return error("unavailable")
        finally:
            self._busy.release()

    def sequence(self, actions):
        if not 1 <= len(actions) <= 16 or any(a not in self.actions for a in actions):
            return error("invalid_sequence")
        states = []
        for action in actions:
            result = self.request({"operation": "app", "action": action})
            if not result["ok"]:
                return dict(result, failed=action, states=states)
            states.append(result["state"])
        return dict(result, states=states)

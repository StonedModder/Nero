"""One fresh PC process, one request per observed application frame."""
import json
import os
from queue import Queue, Empty
import secrets
import subprocess
import threading


class Local:
    target = 'PC'

    def __init__(self, build):
        build.verify()
        self.build = build.sha
        self.session = secrets.token_hex(16)
        self.process = subprocess.Popen(
            [str(build.path)], cwd=build.folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            env=dict(os.environ, NERO_BUILD=self.build, NERO_SESSION=self.session),
        )
        self.pending = None
        self.delivered = 0
        self.guard = threading.Lock()
        self.single = threading.Lock()
        self.requests = Queue(1)
        self.replies = Queue(1)
        self.closed = False
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        p = self.process
        try:
            while (request := self.requests.get()) is not None:
                # A takeover can still cancel a tap queued behind a frame request.
                with self.guard:
                    tap = request if request is self.pending else None
                    if tap:
                        # Release must either cancel this tap or return after
                        # its write completes. Never hold the guard for a reply.
                        self.pending = None
                        p.stdin.write((tap[0] + '\n').encode('ascii'))
                        p.stdin.flush()
                        self.delivered += 1
                if not tap:
                    p.stdin.write(b'frame\n')
                    p.stdin.flush()
                line = p.stdout.readline(16385)
                if len(line) > 16384 or not line.endswith(b'\n'):
                    raise ValueError('Missing or oversized frame header')
                meta = json.loads(line)
                w, h = meta['width'], meta['height']
                if not all(type(d) is int and 0 < d <= 4096 for d in (w, h)) or w*h > 3840*2160:
                    raise ValueError('Unsupported size')
                raw = p.stdout.read(w*h*3)
                if len(raw) != w*h*3:
                    raise ValueError('Incomplete frame')
                self.replies.put((meta, raw))
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            self.replies.put(None)
        finally:
            p.stdin.close()
            p.stdout.close()

    def owned(self):
        return not self.closed and self.process.poll() is None

    def press(self, button, hold_ms):
        if button not in ('up', 'down', 'left', 'right', 'cross', 'circle') or hold_ms != 50:
            raise ValueError('PC hook supports one tap only')
        with self.guard:
            if self.pending or not self.owned():
                raise ValueError('App unavailable or tap already pending')
            self.pending = (button,)  # Unique per tap, even for repeated buttons.

    def release(self):
        with self.guard:
            self.pending = None

    def frame(self):
        with self.single:
            with self.guard:
                if not self.owned():
                    raise ValueError('App closed')
                self.requests.put_nowait(self.pending or ())
            try:
                result = self.replies.get(timeout=3)
            except Empty:
                # Unblock a stalled pipe write before close acquires guard.
                if self.process.poll() is None:
                    self.process.kill()
                result = None
            if result is None:
                self.close()
                raise ValueError('No complete frame. Check the app hook; input outcome unknown.')
            return result

    def close(self):
        with self.guard:
            if self.closed:
                return
            self.closed = True
            self.pending = None
        p = self.process
        if p.poll() is None:
            p.kill()
        p.wait(timeout=3)
        self.requests.put(None, timeout=1)

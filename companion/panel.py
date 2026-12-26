"""Desktop preview. Only the UI thread touches Tk; Escape cancels pending taps."""
import json
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog

from . import settings
from .mapping import locate
from .replay import validate
from .session import now
from .workflow import MAX_TEST_BYTES, MAX_STEPS


class Panel:
    def __init__(self, root, session, project):
        self.root, self.session = root, session
        self.messages = queue.Queue()
        self.busy = False
        self.closed = False
        self.steps = []
        self.recording = None
        self.goal = None
        self.frame = None
        self.frozen = False
        self.timer = None
        root.title(f'Nero   /   {project.name}')
        root.geometry('920x590')
        root.minsize(730, 510)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<Escape>', lambda _: self.pause())
        root.bind('<F11>', lambda _: root.attributes('-fullscreen', not root.attributes('-fullscreen')))
        outer = ttk.Frame(root, padding=14)
        outer.pack(fill='both', expand=True)
        top = ttk.Frame(outer)
        top.pack(fill='x', pady=(0, 12))
        ttk.Label(top, text=f'{session.app.target}   /   {project.name}   /   {session.app.build[:12]}',
                  font=('TkDefaultFont', 12, 'bold')).pack(side='left')
        self.stop = ttk.Button(top, text='Take over   Esc', command=self.pause)
        self.stop.pack(side='right')
        self.mode = tk.StringVar(value='watch')
        for label in ('Act', 'Guide', 'Watch'):
            ttk.Radiobutton(top, text=label, variable=self.mode, value=label.lower(),
                            command=self.change).pack(side='right', padx=6)
        foot = ttk.Frame(outer)
        foot.pack(side='bottom', fill='x', pady=(10, 0))
        self.note = ttk.Entry(foot)
        self.note.pack(side='left', fill='x', expand=True)
        self.note.bind('<Return>', lambda _: self.send())
        ttk.Button(foot, text='Send note', command=self.send).pack(side='left', padx=6)
        ttk.Button(foot, text='Stop session', command=self.close).pack(side='right')
        self.info = ttk.Label(outer, text='Reading first frame…', wraplength=700)
        self.info.pack(side='bottom', fill='x', pady=(10, 0))
        side = ttk.Frame(outer, padding=(12, 0, 0, 0))
        side.pack(side='right', fill='y')
        ttk.Label(side, text='Visual test', font=('TkDefaultFont', 11, 'bold')).pack(anchor='w')
        self.target = tk.StringVar()
        self.options = ttk.Combobox(side, state='readonly', textvariable=self.target, width=26)
        self.options.pack(fill='x', pady=6)
        self.options.bind('<<ComboboxSelected>>', lambda _: self.redirect())
        bar = ttk.Frame(side)
        bar.pack(fill='x')
        self.buttons = []
        for i, b in enumerate(('up', 'down', 'left', 'right', 'cross', 'circle')):
            btn = ttk.Button(bar, text=b.title(), width=9, command=lambda b=b: self.action(b))
            btn.grid(row=i // 3, column=i % 3, sticky='ew')
            self.buttons.append(btn)
        ttk.Button(side, text='Save expected steps…', command=self.save).pack(fill='x', pady=5)
        session.pace(settings.read(project))
        self.speed = tk.IntVar(value=session.pace_ms)
        ttk.Button(side, text='Remember pace', command=lambda: settings.save(project, self.speed.get())).pack(fill='x')
        ttk.Label(side, text='Time between reads (ms)').pack(anchor='w')
        tk.Scale(side, from_=50, to=1000, resolution=50, orient='horizontal',
                 variable=self.speed, command=lambda x: session.pace(int(x))).pack(fill='x')
        self.history = ttk.Combobox(side, state='readonly', width=26)
        self.history.pack(fill='x', pady=6)
        self.history.bind('<<ComboboxSelected>>', lambda _: self.inspect())
        self.log = tk.Listbox(side, width=30, height=6, relief='flat')
        self.log.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(outer, background='#101827', highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Button-1>', self.point)
        self.logline('Watch only · F11 expands')
        self.drain()

    def logline(self, text):
        if self.log.size() >= 64:
            self.log.delete(0)
        self.log.insert('end', text[:100])
        self.log.see('end')

    def finish_step(self):
        # Only the PC panel queues taps. Wait for its reader to finish before
        # distinguishing a cancelled request from a tap sent to the app.
        if self.recording is None or self.busy:
            return
        step, previous = self.recording
        self.recording = None
        if self.session.app.delivered > previous:
            self.steps.append(step)
        else:
            self.goal = None
            self.logline('Unsent tap discarded')

    def pause(self):
        self.session.pause()
        self.finish_step()
        self.mode.set('watch')
        self.goal = None
        self.canvas.delete('annotation')
        self.logline('Paused · input released')

    def change(self):
        try:
            if self.frozen or self.busy:
                raise ValueError('Wait for live view')
            if self.mode.get() != 'act':
                self.goal = None
            self.session.resume(self.mode.get())
            if self.mode.get() != 'act':
                self.finish_step()
        except ValueError as exc:
            self.pause()
            self.logline(str(exc))

    def send(self):
        text = self.note.get().strip()
        if not text:
            return
        self.note.delete(0, 'end')
        try:
            self.session.steering.type_note(text)
            if self.session.cancel.is_set():
                self.pause()
            for note in self.session.control.drain():
                self.logline(str(note))
                if note in self.options['values']:
                    self.target.set(note)
                    self.redirect()
        except ValueError as exc:
            self.logline(str(exc))

    def redirect(self):
        if self.mode.get() == 'act':
            self.pause()
        self.logline('Target: ' + self.target.get())

    def point(self, event):
        if not self.frame or self.frozen:
            return
        f = self.frame
        x = (event.x - self.left) * self.shrink // self.enlarge
        y = (event.y - self.top) * self.shrink // self.enlarge
        try:
            node = locate(f['nodes'], x, y, f['width'], f['height'])
            if node:
                self.target.set(node['id'])
                self.redirect()
                self.logline(f"{node['source']}:{node['line']}")
        except ValueError as exc:
            self.logline(str(exc))

    def inspect(self):
        self.pause()
        self.frozen = self.history.get() != 'Live'
        if self.frozen:
            try:
                self.draw(self.frame, int(self.history.get()))
            except KeyError:
                self.frozen = False
                self.logline('Frame expired')

    def draw(self, frame, historical=None):
        c = self.canvas
        w, h = frame['width'], frame['height']
        seq = frame['seq'] if historical is None else historical
        rgb = self.session.picture(seq, [0, 0, w, h])
        src = tk.PhotoImage(data=f'P6\n{w} {h}\n255\n'.encode() + rgb, format='PPM')
        cw, ch = c.winfo_width(), c.winfo_height()
        scale = min(cw/w, ch/h)
        factor = max(1, int(1 / scale + 0.99999))
        self.enlarge, self.shrink = max(1, int(scale)), factor
        self.zoom = self.enlarge / self.shrink
        self.photo = src.zoom(max(1, int(scale))).subsample(factor)
        self.left, self.top = (cw - self.photo.width()) // 2, (ch - self.photo.height()) // 2
        c.delete('all')
        c.create_image(self.left, self.top, image=self.photo, anchor='nw')
        if historical is not None:
            self.info.configure(text=f'History · frame {seq} · choose Live to return')
            return
        self.frame = frame
        self.options.configure(values=[n['id'] for n in frame['nodes']])
        self.history.configure(values=['Live', *map(str, self.session.stream.recent())])
        self.history.current(0)
        if self.mode.get() == 'guide':
            for n in frame['nodes']:
                if n['id'] == self.target.get():
                    x, y, a, b = n['box']
                    x, y = self.left + x*self.zoom, self.top + y*self.zoom
                    c.create_rectangle(x, y, x+a*self.zoom, y+b*self.zoom, width=3,
                                       outline='#ffb547', tags='annotation')
        if self.goal and frame['visible'] and frame['focus'] == self.goal:
            self.logline('Reached ' + self.goal)
            self.goal = None

    def action(self, button):
        try:
            if self.recording or self.goal or len(self.steps) >= MAX_STEPS:
                raise ValueError('Wait for the last result or start a new recording')
            if (self.mode.get() != 'act' or self.busy or self.frozen or not self.frame
                    or not self.frame['visible'] or self.target.get() not in self.options['values']
                    or self.target.get() == self.frame['focus']):
                raise ValueError('Choose a visible expected target')
            step = dict(before=self.frame['focus'], button=button, after=self.target.get())
            previous = self.session.app.delivered
            self.session.tap(button, self.frame['seq'], self.session.cancel)
            self.recording = (step, previous)
            self.goal = step['after']
            self.logline(f"{button} → expect {self.goal}")
        except ValueError as exc:
            self.logline(str(exc))

    def save(self):
        self.pause()
        if self.recording:
            self.logline('Waiting for input result · save again after the read')
            return
        if not self.steps:
            self.logline('No steps recorded')
            return
        path = filedialog.asksaveasfilename(defaultextension='.json')
        if path:
            from pathlib import Path
            spec = dict(name=Path(path).stem, steps=self.steps)
            try:
                verdict = validate(spec)
                if not verdict['ok']:
                    raise ValueError(verdict['reason'])
                data = json.dumps(spec, ensure_ascii=False, indent=2).encode('utf8')
                if len(data) > MAX_TEST_BYTES:
                    raise ValueError('Test exceeds 256 KiB · record a shorter sequence')
                with open(path, 'xb') as out:
                    out.write(data)
                self.logline('Test saved')
            except (OSError, ValueError) as exc:
                self.logline(str(exc))

    def read(self):
        try:
            self.messages.put(self.session.observe())
        except Exception as exc:
            self.messages.put(exc)

    def drain(self):
        if self.closed:
            return
        try:
            result = self.messages.get_nowait()
            self.busy = False
            self.finish_step()
            if isinstance(result, Exception):
                self.pause()
                self.info.configure(text=str(result))
                self.frozen = True
            elif not self.frozen:
                self.draw(result)
        except queue.Empty:
            pass
        if self.frame and not self.frozen:
            f = self.frame
            age = now() - f['ms']
            if age > 1500 and self.mode.get() != 'watch':
                self.pause()
            rate = self.session.status()['metrics'].get('observed_fps')
            self.info.configure(text=f"Frame {f['seq']} · {age} ms old · {rate or '—'} fps observed   |   "
                                f"Pixels: {f['focus']} · App: {f['reported']}   |   {self.mode.get()}")
        if not self.busy and not self.frozen and (not self.frame or age >= self.session.pace_ms):
            self.busy = True
            threading.Thread(target=self.read, daemon=True).start()
        for btn in self.buttons:
            enabled = (self.mode.get() == 'act' and not self.busy and not self.frozen
                       and not self.goal and self.frame and self.frame['visible']
                       and self.target.get() in self.options['values']
                       and self.target.get() != self.frame['focus'])
            btn.state(['!disabled'] if enabled else ['disabled'])
        self.timer = self.root.after(20, self.drain)

    def close(self):
        self.closed = True
        if self.timer is not None:
            self.root.after_cancel(self.timer)
        self.pause()
        self.root.destroy()


def open_panel(session, project):
    root = tk.Tk()
    Panel(root, session, project)
    root.mainloop()

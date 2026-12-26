"""Drive the real Tk widgets against the compiled PC app on a graphical desktop."""
from contextlib import closing
from pathlib import Path
import sys
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from companion.panel import Panel
from companion.session import Session
from companion.project import Project
from companion.local import Local


def main():
    root = tk.Tk()
    root.withdraw()
    project = Project(ROOT / 'examples/sound-menu')
    with closing(project.build(project.approval)) as build, closing(Local(build)) as app:
        with closing(Session(app)) as session:
            ui = Panel(root, session, project)

            def wait_until(condition):
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    root.update()
                    if condition() and not ui.busy:
                        return
                    time.sleep(0.01)
                raise AssertionError((ui.info.cget('text'), ui.log.get(0, 'end')))

            try:
                wait_until(lambda: ui.frame and ui.frame['focus'] == 'Audio')
                assert ui.mode.get() == 'watch' and ui.buttons[1].instate(['disabled'])
                # Drive the canvas hit test at a real screen-to-frame scale.
                from types import SimpleNamespace
                ui.enlarge, ui.shrink = 2, 1
                ui.point(SimpleNamespace(x=ui.left + 80, y=ui.top + 96))
                assert ui.target.get() == 'Music', ui.log.get(0, 'end')
                assert 'menu.c:5' in ui.log.get(0, 'end')
                ui.enlarge, ui.shrink = 1, 3
                ui.point(SimpleNamespace(x=ui.left + 10, y=ui.top + 25))
                assert ui.target.get() == 'Voice'
                ui.point(SimpleNamespace(x=ui.left + 10, y=ui.top + 16))
                assert ui.target.get() == 'Music'
                ui.mode.set('guide')
                ui.change()
                wait_until(lambda: ui.canvas.find_withtag('annotation'))
                assert not session.events
                ui.mode.set('act')
                ui.change()
                wait_until(lambda: ui.buttons[1].instate(['!disabled']))
                ui.buttons[1].invoke()
                ui.buttons[1].invoke()
                assert len(session.events) == 1
                wait_until(lambda: ui.frame['focus'] == 'Music')
                assert len(ui.steps) == 1 and ui.steps[0]['after'] == 'Music'
                ui.stop.invoke()
                assert ui.mode.get() == 'watch' and not ui.canvas.find_withtag('annotation')
                ui.note.insert(0, 'Voice')
                ui.send()
                assert ui.target.get() == 'Voice' and len(session.events) == 1
                ui.history.current(1)
                ui.inspect()
                assert ui.frozen and 'History' in ui.info.cget('text')
                print('PC panel: watch, guide, act, delayed focus, takeover, note, history OK')
            finally:
                ui.close()


if __name__ == '__main__':
    main()

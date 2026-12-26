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
                # A queued tap cancelled before the read must never enter a replay file.
                from unittest.mock import patch
                import json
                import tempfile
                session.pace(1000)
                seq = ui.frame['seq']
                ui.buttons[1].invoke()
                assert app.pending is not None
                ui.stop.invoke()
                assert app.pending is None
                with patch('companion.panel.filedialog.asksaveasfilename') as choose:
                    choose.return_value = ''
                    ui.save()
                    assert not ui.steps and not choose.called, ui.steps
                session.pace(100)
                wait_until(lambda: ui.frame['seq'] > seq and ui.frame['epoch'] == session.epoch)
                assert ui.frame['focus'] == 'Audio'
                ui.mode.set('act')
                ui.change()
                wait_until(lambda: ui.buttons[1].instate(['!disabled']))
                ui.buttons[1].invoke()
                ui.buttons[1].invoke()
                assert len(session.events) == 2
                wait_until(lambda: ui.frame['focus'] == 'Music')
                assert len(ui.steps) == 1 and ui.steps[0]['after'] == 'Music'
                ui.stop.invoke()
                assert ui.mode.get() == 'watch' and not ui.canvas.find_withtag('annotation')
                with tempfile.TemporaryDirectory() as temp:
                    path = Path(temp) / 'one.json'
                    with patch('companion.panel.filedialog.asksaveasfilename', return_value=str(path)):
                        ui.save()
                    assert json.loads(path.read_bytes())['steps'] == [
                        dict(before='Audio', button='down', after='Music')]
                ui.note.insert(0, 'Voice')
                ui.send()
                assert ui.target.get() == 'Voice' and len(session.events) == 2
                # The first reply after delivery still shows Music. Takeover must
                # keep this tap even though the delayed visual result is pending.
                wait_until(lambda: ui.frame['epoch'] == session.epoch)
                ui.mode.set('act')
                ui.change()
                wait_until(lambda: ui.buttons[1].instate(['!disabled']))
                session.pace(300)
                ui.buttons[1].invoke()
                wait_until(lambda: len(ui.steps) == 2)
                assert ui.frame['focus'] == 'Music' and ui.goal == 'Voice'
                ui.stop.invoke()
                assert ui.steps[-1] == dict(before='Music', button='down', after='Voice')
                assert app.delivered == 2
                wait_until(lambda: ui.frame['focus'] == 'Voice')
                # Exercise the panel writer and replay reader with a full-length
                # recording. Escaped JSON can exceed 64 KiB at this length.
                import io
                import shutil
                from contextlib import redirect_stdout
                from companion.workflow import run_check
                with tempfile.TemporaryDirectory() as temp:
                    a, b = '音' * 100, '乐' * 100
                    ui.steps = [dict(before=a, button='down', after=b),
                                dict(before=b, button='up', after=a)] * 32
                    path = Path(temp) / 'unicode.json'
                    with patch('companion.panel.filedialog.asksaveasfilename', return_value=str(path)):
                        ui.save()
                    assert json.loads(path.read_bytes())['steps'] == ui.steps
                    folder = shutil.copytree(ROOT / 'examples/sound-menu', Path(temp) / 'unicode')
                    src = folder / 'main.c'
                    src.write_bytes(src.read_bytes().replace(b'"Audio"', f'"{a}"'.encode())
                                    .replace(b'"Music"', f'"{b}"'.encode()))
                    other = Project(folder)
                    args = SimpleNamespace(test=path, evidence=None, approve=other.approval, pace=20)
                    with redirect_stdout(io.StringIO()) as output:
                        assert run_check(args, other) == 0, output.getvalue()[-300:]
                    assert json.loads(output.getvalue())['result']['step'] == 64
                    print('PC panel: 64 Unicode steps saved and replayed')
                ui.history.current(1)
                ui.inspect()
                assert ui.frozen and 'History' in ui.info.cget('text')
                print('PC panel: watch, guide, act, delayed focus, takeover, note, history OK')
            finally:
                ui.close()


if __name__ == '__main__':
    main()

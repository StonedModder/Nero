"""Local entry points. Reading a project never grants permission to run it."""
from contextlib import closing
import json
from pathlib import Path
import sys

from .project import Project
from .local import Local
from .session import Session


def register(subs):
    parser = subs.add_parser('session', help='review or run a cooperating PC project')
    group = parser.add_subparsers(dest='task', required=True)
    edit = group.add_parser('edit', help='preview a single replacement; separate approval to apply')
    edit.add_argument('project', type=Path)
    edit.add_argument('source')
    edit.add_argument('old')
    edit.add_argument('new')
    edit.add_argument('--accept')
    compare = group.add_parser('compare', help='repeat a test in two reviewed project folders')
    for role in ('before', 'after'):
        compare.add_argument(role, type=Path)
        compare.add_argument('--' + role + '-sha', required=True)
    compare.add_argument('test', type=Path)
    compare.add_argument('--act', required=True, action='store_true')
    for task in ('plan', 'watch', 'panel', 'check', 'editor'):
        sub = group.add_parser(task)
        sub.add_argument('project', type=Path)
        if task != 'plan':
            sub.add_argument('--approve', required=True, help='digest of reviewed trusted project')
        if task == 'check':
            sub.add_argument('test', type=Path)
            sub.add_argument('--evidence', type=Path, help='save private PC pictures and report in a new folder')
            sub.add_argument('--act', action='store_true', required=True, help='allow these reviewed taps')
        if task == 'watch':
            sub.add_argument('--frames', type=int, default=10)
        if task in ('watch', 'check'):
            sub.add_argument('--pace', type=int, default=100, help='milliseconds between reads')


def execute(args):
    import time
    if args.task in ('edit', 'compare'):
        from .workflow import edit, compare
        return edit(args) if args.task == 'edit' else compare(args)
    project = Project(args.project)
    if args.task == 'plan':
        print(json.dumps(dict(project.plan, approval=project.approval), indent=2))
        return 0
    if args.task == 'check':
        from .workflow import run_check
        return run_check(args, project)
    if args.task == 'watch' and not 20 <= args.pace <= 1000:
        raise ValueError('Choose 20 to 1000 ms')
    if args.task == 'watch' and not 1 <= args.frames <= 10000:
        raise ValueError('Choose 1 to 10000 frames')
    with closing(project.build(args.approve)) as build, closing(Local(build)) as app:
        with closing(Session(app, pace_ms=getattr(args, 'pace', 100))) as session:
            session.observe()
            if args.task == 'panel':
                from .panel import open_panel
                open_panel(session, project)
            elif args.task == 'editor':
                from .editor import Bridge
                sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'mcp'))
                import server
                server.serve(Bridge(session))
            elif args.task == 'watch':
                for i in range(args.frames):
                    if i:
                        time.sleep(session.pace_ms / 1000)
                        session.observe()
                    print(json.dumps(session.status()), flush=True)
    return 0

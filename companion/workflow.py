"""Review a source change and exercise the same visual test in two new processes."""
from contextlib import closing
import json

from .local import Local
from .project import Project, ordinary
from .repair import propose, apply
from .replay import validate
from .session import Session


MAX_TEST_BYTES = 256 * 1024
MAX_STEPS = 64


def load_test(path):
    try:
        spec = json.loads(ordinary(path, MAX_TEST_BYTES))
    except RecursionError as exc:
        raise ValueError('Test data is nested too deeply') from exc
    if isinstance(spec, dict) and isinstance(spec.get('steps'), list) and len(spec['steps']) > MAX_STEPS:
        raise ValueError('Split the test into recordings of at most 64 steps')
    return spec


def check(project, approval, spec, *, evidence=None, pace=100):
    if type(pace) is not int or not 20 <= pace <= 1000:
        raise ValueError('Choose 20 to 1000 ms')
    verdict = validate(spec)
    if not verdict['ok']:
        raise ValueError(verdict['reason'])
    with closing(project.build(approval)) as build, closing(Local(build)) as app:
        with closing(Session(app, pace_ms=pace)) as session:
            first = session.observe()
            if evidence:
                evidence('start', first, session.picture(first['seq'], [0, 0, first['width'], first['height']]))
            session.resume('act')
            result = session.run(spec)
            last = session.latest
            if evidence:
                evidence('end', last, session.picture(last['seq'], [0, 0, last['width'], last['height']]))
            return dict(target=app.target, plan=build.plan, build=build.sha, session=app.session,
                        test=spec['name'], result=result, focus=last['focus'], reported=last['reported'],
                        actions=list(session.events), metrics=session.timeline.summary(),
                        frame=last, start=first['seq'])


def edit(args):
    project = Project(args.project)
    if args.source not in project.files:
        raise ValueError('Select a declared source file')
    proposal = propose(project.root, args.source, args.old, args.new)
    if not args.accept:
        print(json.dumps(dict(diff=proposal.diff, approval=proposal.digest), indent=2))
        return 0
    if args.accept != proposal.digest:
        raise ValueError('Edit changed; review the diff again')
    undo = apply(proposal, args.accept)
    print(json.dumps(dict(changed=args.source, undo=undo.digest,
                          next='Review the new plan. To undo, swap old and new and review again.')))
    return 0


def compare(args):
    spec = load_test(args.test)
    reports = [check(Project(path), approval, spec) for path, approval in
               ((args.before, args.before_sha), (args.after, args.after_sha))]
    old, new = reports
    success = (old['build'] != new['build'] and not old['result']['ok'] and new['result']['ok']
               and old['result']['reason'] == 'after: focus diverged'
               # Use the same pixel and optional app-report checks as replay.
               and old['frame']['visible']
               # Passing replay verified this target twice, even if later steps moved on.
               and old['focus'] != spec['steps'][old['result']['step'] - 1]['after'])
    print(json.dumps(dict(before=old, after=new, changed_to_pass=success)))
    return 0 if success else 2


def run_check(args, project):
    from .editor import png
    spec = load_test(args.test)
    folder = args.evidence

    def save(label, frame, rgb):
        if label == 'start':
            folder.mkdir(mode=0o700)
        with (folder / (label + '.png')).open('xb') as out:
            out.write(png(frame['width'], frame['height'], rgb))

    report = check(project, args.approve, spec, pace=args.pace,
                   evidence=save if folder is not None else None)
    if folder is not None:
        with (folder / 'report.json').open('x', encoding='utf8') as out:
            json.dump(report, out, indent=2)
    print(json.dumps(report))
    return 0 if report['result']['ok'] else 2

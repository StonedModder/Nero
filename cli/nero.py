"""Nero project, visual test and device commands."""

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]


def bundled(path):
    # Neither host nor demo is a package. Don't search the caller's project.
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


projects = bundled(ROOT / "host/projects.py")


def host_session(sha):
    adapter = bundled(ROOT / "adapters/local_app.py")
    return adapter.host_session(projects, bundled(ROOT / "integration/lifecycle.py"), sha)


def build_native(sdk, out):
    script = ROOT / "demo/build_prospero.py"
    if not script.is_file():
        raise projects.Error(
            "Missing demo/build_prospero.py; run build-native from the full "
            "source checkout, not the PC installation."
        )
    builder = bundled(script)
    for name in builder.INPUTS:
        if not (ROOT / name).is_file():
            raise projects.Error(f"Missing {name}; restore the full source checkout.")
    for option, folder in (("--sdk-dir", sdk), ("--out", out)):
        if not folder.is_dir():
            raise projects.Error(f"{option} must be an existing directory: {folder}")
    builder.build(sdk, out)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="nero", description="PC projects, visual checks and optional PS5 tools. "
        "Native builds are unsupported in the PC-only installation; use the full checkout."
    )
    subs = parser.add_subparsers(dest="command", required=True)
    for name, help_text in {
        "help": "show commands",
        "setup": "validate local prerequisites without global changes",
        "doctor": "check compiler and templates",
        "history": "show successful builds",
        "restore": "restore latest verified artifact",
        "test": "compile without running code",
    }.items():
        subs.add_parser(name, help=help_text)
    create = subs.add_parser("init", help="create a new direct child project")
    create.add_argument("name", metavar="NAME")
    create.add_argument("--template", choices=projects.TEMPLATES, default="text")
    subs.add_parser("build", help="build a PC artifact").add_argument(
        "--clean", action="store_true"
    )
    app = subs.add_parser("app", help="manage one approved PC project for this command",
                          description="Run trusted PC code only. Staging is temporary. Stops on exit.",
                          allow_abbrev=False)
    app.add_argument("--host", action="store_true", required=True, help="use this computer only")
    app.add_argument("--sha256", required=True, help="full build hash of your trusted PC program")
    app.add_argument("steps", nargs="+", metavar="ACTION",
                     help="1-16 steps: status, install, launch, restart, stop")
    titles = subs.add_parser('title', help='inspect, prepare or stage a native development export',
                             description='Exact file copies only. Does not install or launch an app.')
    steps = titles.add_subparsers(dest='step', required=True)
    for label, summary in [('inspect', 'read a native build or full title folder without writing'),
                           ('prepare', 'copy a trusted native build for a development packager'),
                           ('status', 'verify the selected title in a private inbox'),
                           ('stage', 'publish a new complete folder to a private inbox')]:
        step = steps.add_parser(label, help=summary, description=summary, allow_abbrev=False)
        step.add_argument('source', type=Path, help='trusted folder, not a single executable')
        if label != 'inspect':
            step.add_argument('--sha256', required=True, help='full folder hash from inspect')
            if label == 'prepare':
                step.add_argument('--out', dest='inbox', type=Path, required=True, help='existing private output folder')
            else:
                step.add_argument('--title', required=True, help='expected title ID from your project')
                step.add_argument('--inbox', type=Path, required=True, help='trusted parent of an existing library directory')
        step.add_argument('--timeout-ms', type=int, default=30000, help='1 to 120000, checked between blocks')
    native = subs.add_parser(
        "build-native", help="cross-build the bundled PS5 demo (source checkout only)"
    )
    native.add_argument("--sdk-dir", type=Path, required=True, help="trusted local SDK root")
    native.add_argument("--out", type=Path, required=True,
                        help="existing private folder outside the source and SDK")
    pair = subs.add_parser("compare-display", help="compare two local P6 pictures without a build tag")
    pair.add_argument("first", type=Path, help="original .ppm picture")
    pair.add_argument("second", type=Path, help="second .ppm picture of the same size")
    display = subs.add_parser("read-display", help="check two Star Trail .ppm pictures (source preview)")
    display.add_argument("--build", required=True, help="16-digit build ID from the build receipt")
    display.add_argument("first", type=Path, help="earlier full picture")
    display.add_argument("second", type=Path, help="later full picture")
    run = subs.add_parser("run", help="run the PC visual walkthrough (source preview, Ubuntu)")
    run.add_argument("--host-demo", action="store_true", required=True,
                     help="explicitly use the disposable PC example, never the console")
    run.add_argument("--evidence", type=Path, required=True,
                     help="new folder outside Nero for screenshots and the report")
    device = subs.add_parser("device", help="check a PS5 or manage a development app")
    commands = device.add_subparsers(dest="action", required=True)
    status = commands.add_parser(
        "status", help="ask one console whether it is ready or in standby",
        description="One local status check. Does not verify app access or pairing.",
    )
    target = status.add_mutually_exclusive_group()
    target.add_argument("address", metavar="ADDRESS", nargs="?",
                        help="local IPv4 address or - for stdin; omit for one saved console")
    target.add_argument("--profile", help="select one saved console by name")
    connect = commands.add_parser("connect", help="check services; may start FTP unless --no-auto-ftp is set")
    selection = connect.add_mutually_exclusive_group()
    selection.add_argument("address", choices=["-"], nargs="?", help="- for stdin, omit for saved console")
    selection.add_argument("--profile", help="select a saved console by name")
    connect.add_argument("--no-auto-ftp", action="store_true", help="only check services; do not install or start ftpsrv")
    commands.add_parser("ftpsrv-version", help="ask GitHub for the latest stable release tag only")
    apps = commands.add_parser("app", help="observe ShadowMount lifecycle or kill an exact PS5 title")
    app_commands = apps.add_subparsers(dest="app_action", required=True)
    for app_action, app_help in (
        ("status", "check the foreground app; may load the helper"),
        ("kill", "stop the running big app only when the exact title matches"),
        ("verify-launch", "wait for a new ShadowMount launch line for a title"),
        ("load", "load nero-appctl.elf through the loader when app control is unavailable"),
    ):
        app_parser = app_commands.add_parser(app_action, help=app_help)
        if app_action in ("kill", "verify-launch"):
            app_parser.add_argument("title", help="exact nine-character PS5 title ID (for example PPSA12849)")
        app_target = app_parser.add_mutually_exclusive_group()
        app_target.add_argument("address", metavar="ADDRESS", nargs="?", choices=["-"],
                                help="- for stdin; omit for one saved console")
        app_target.add_argument("--profile", help="select one saved console by name")
        if app_action == "verify-launch":
            app_parser.add_argument("--timeout-ms", type=int, default=20000, help="1000 to 120000")
        if app_action == "load":
            app_parser.add_argument("--payload", type=Path, help="path to nero-appctl.elf")
        if app_action == "kill":
            app_parser.add_argument("--timeout-ms", type=int, default=8000, help="1000 to 60000")
    add = commands.add_parser("add", help="check and save a local address without pairing",
                              description="Check one PS5 before saving its local address. Does not pair.")
    add.add_argument("profile", metavar="NAME", help="short name such as living-room")
    add.add_argument("address", metavar="ADDRESS", help="local IPv4 address, or - for stdin")
    for name in ("install", "uninstall"):
        subs.add_parser(name, help=name + " local host tools").add_argument(
            "folder", metavar="DIR"
        )
    sys.path.insert(0, str(ROOT))
    from companion import commands
    commands.register(subs)
    args = parser.parse_args(argv)
    try:
        if sys.version_info < (3, 12):
            raise projects.Error("Python 3.12 or newer required")
        match args.command:
            case 'session':
                return commands.execute(args)
            case 'title':
                import threading
                export = bundled(ROOT / 'adapters/title_export.py')
                try:
                    handoff = export.Title(args.source, getattr(args, 'inbox', None),
                                           getattr(args, 'title', None), getattr(args, 'sha256', None),
                                           prepare=args.step == 'prepare')
                    result = handoff.request({'version': 1, 'operation': 'title', 'action': args.step,
                                              'timeout_ms': args.timeout_ms}, threading.Event())
                except export.Refused as exc:
                    result = {'ok': False, 'error': str(exc)}
                except (OSError, ValueError):
                    result = {'ok': False, 'error': 'check_folders'}
                print(json.dumps(result, separators=(',', ':')))
                return 0 if result['ok'] else 1
            case "app":
                try:
                    with host_session(args.sha256) as session:
                        reply = session.sequence(args.steps)
                    reply["closed"] = True
                except (projects.Error, OSError, ValueError, subprocess.SubprocessError):
                    reply = {"ok": False, "error": "check_project_build_or_cleanup"}
                print(json.dumps(reply, separators=(",", ":")))
                return 0 if reply["ok"] else 1
            case "compare-display":
                if not (ROOT / "adapters/display.py").is_file():
                    raise projects.Error("Run compare-display from the full source preview.")
                sys.path.insert(0, str(ROOT))
                from adapters.display import Review
                result = json.dumps(Review.files(args.first, args.second).summary(), separators=(",", ":"))
            case "read-display":
                reader = ROOT / "adapters/display.py"
                if not reader.is_file():
                    raise projects.Error("Run read-display from the full source preview.")
                result = json.dumps(bundled(reader).compare(args.first, args.second, args.build))
            case "run":
                demo = ROOT / "host/walkthrough.py"
                if not demo.is_file():
                    raise projects.Error("Run the PC walkthrough from the full source preview in Ubuntu.")
                result = bundled(demo).run(args.evidence)
            case "device" if args.action == "app":
                sys.path.insert(0, str(ROOT))
                try:
                    control = bundled(ROOT / "adapters/ps5/apps.py")
                    address = bundled(ROOT / "host/devices.py").resolve(args)
                    if args.app_action == "status":
                        result = control.ensure_appctl(address) if not getattr(args, "no_load", False) else control.appctl_status(address)
                        if result.get("ok") and result.get("state") == "ready":
                            result = control.appctl_status(address)
                    elif args.app_action == "kill":
                        if not 1000 <= args.timeout_ms <= 60000:
                            raise projects.Error("timeout_ms must be between 1000 and 60000")
                        ready = control.ensure_appctl(address)
                        result = control.kill_app(address, args.title, args.timeout_ms / 1000) if ready.get("ok") else ready
                    elif args.app_action == "verify-launch":
                        if not 1000 <= args.timeout_ms <= 120000:
                            raise projects.Error("timeout_ms must be between 1000 and 120000")
                        result = control.verify_launch(address, args.title, args.timeout_ms / 1000)
                    else:
                        result = control.ensure_appctl(address, payload=args.payload)
                except (ValueError, OSError):
                    result = {"ok": False, "error": "check_console_profile"}
                finally:
                    sys.path.pop(0)
                print(json.dumps(result, separators=(",", ":")))
                return 0 if result.get("ok") else 1
            case "device" if args.action == "ftpsrv-version":
                tag = bundled(ROOT / "adapters/ps5/versions.py").latest()
                print(json.dumps({"ok": bool(tag), "latest": tag}, separators=(",", ":")))
                return 0 if tag else 1
            case "device" if args.action == "connect":
                sys.path.insert(0, str(ROOT))
                try:
                    discovery = bundled(ROOT / "adapters/ps5/discovery.py")
                    options = ["--profile", args.profile] if args.profile is not None else (["-"] if args.address else [])
                    if not args.no_auto_ftp:
                        options.append("--auto-ftp")
                    return discovery.main(options)
                finally:
                    sys.path.pop(0)
            case "device":
                adapter = ROOT / "adapters/presence.py"
                if not adapter.is_file():
                    raise projects.Error("Missing status check; restore the full Nero folder.")
                reply = bundled(ROOT / "host/devices.py").check(args, bundled(adapter).probe)
                print(json.dumps(reply, separators=(",", ":")))
                return 0 if reply["ok"] else 1
            case "help":
                parser.print_help()
                return 0
            case "setup" | "doctor":
                result = projects.doctor()
            case "init":
                result = projects.init(args.name, args.template)
            case "build":
                result = projects.build(clean=args.clean)
            case "build-native":
                build_native(args.sdk_dir, args.out)
                return 0  # The builder prints the JSON receipt.
            case "test":
                result = projects.build(check=True)
            case "history" | "restore":
                result = projects.history(restore=args.command == "restore")
            case "install" | "uninstall":
                result = projects.install(
                    args.folder, remove=args.command == "uninstall"
                )
        print(result)
        return 0
    except (projects.Error, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"nero: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

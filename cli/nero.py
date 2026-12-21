"""Nero offline PC host command line."""

import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from host import projects  # noqa: E402 - resolved relative to this installation


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="nero", description="Offline PC host; native PS5 unsupported"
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
    for name in ("install", "uninstall"):
        subs.add_parser(name, help=name + " local host tools").add_argument(
            "folder", metavar="DIR"
        )
    args = parser.parse_args(argv)
    try:
        if sys.version_info < (3, 12):
            raise projects.Error("Python 3.12 or newer required")
        match args.command:
            case "help":
                parser.print_help()
                return 0
            case "setup" | "doctor":
                result = projects.doctor()
            case "init":
                result = projects.init(args.name, args.template)
            case "build":
                result = projects.build(clean=args.clean)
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
    except (projects.Error, OSError, ValueError) as exc:
        print(f"nero: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

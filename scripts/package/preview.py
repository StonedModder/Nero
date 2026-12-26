"""Make two reproducible PC preview archives from a reviewed checkout. No network."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
WIKI = "docs/Nero/"
MEDIA = "media/counter.png"
# Sanitized, annotated PC comparison. Raw runs and machine details never ship.
COUNTER_SHA = "08a7005db7c80dd3b340ba311b2af1e29b43780216e07d36ad6611fa3ae457fa"
INCLUDE = """README.md
adapters/controls.py
adapters/display.py
adapters/frames.py
adapters/local_app.py
adapters/presence.py
adapters/ps5/discovery.py
adapters/ps5/channel.py
adapters/ps5/controls.py
adapters/ps5/frames.py
adapters/ps5/logs.py
adapters/ps5/versions.py
adapters/ps5/ftpsrv.py
adapters/ps5/apps.py
adapters/ps5/appctl.c
adapters/ps5/screenshot.py
adapters/ps5/transport.py
adapters/title_export.py
cli/nero.py
companion/__init__.py
companion/commands.py
companion/control.py
companion/editor.py
companion/local.py
companion/mapping.py
companion/panel.py
companion/project.py
companion/repair.py
companion/replay.py
companion/session.py
companion/settings.py
companion/steering.py
companion/telemetry.py
companion/vision.py
companion/workflow.py
docs/Nero/App hook.md
docs/Nero/Live project.md
docs/Nero/Point to a control.md
docs/Nero/Read a session timeline.md
docs/Nero/Repeat a visual test.md
docs/Nero/Review and undo an edit.md
docs/Nero/Speak or type a note.md
docs/Nero/Take back control.md
docs/Nero/Watch changes.md
examples/sound-menu/accent.txt
examples/sound-menu/down.json
examples/sound-menu/main.c
examples/sound-menu/menu.c
examples/sound-menu/menu.h
examples/sound-menu/nero-session.json
tests/companion/check_panel.py
tests/companion/test_control.py
tests/companion/test_mapping.py
tests/companion/test_project.py
tests/companion/test_repair.py
tests/companion/test_replay.py
tests/companion/test_session.py
tests/companion/test_steering.py
tests/companion/test_telemetry.py
tests/companion/test_vision.py
contracts/v1.json
demo/build_prospero.py
demo/main.c
demo/prospero.c
docs/ARCHITECTURE.md
docs/assets/nero.png
docs/CLIENTS.md
docs/Nero/App pictures.md
docs/Nero/App sessions.md
docs/Nero/Editor tools.md
docs/Nero/Native builds.md
docs/Nero/Templates.md
docs/Nero/Change something.md
docs/Nero/Check a connection.md
docs/Nero/Choose a project folder.md
docs/Nero/Connect safely.md
docs/Nero/Find and fix a problem.md
docs/Nero/First project.canvas
docs/Nero/Make your first app.md
docs/Nero/Protect an existing project.md
docs/Nero/Reference.md
docs/Nero/Set up Nero.md
docs/Nero/Start Here.md
docs/Nero/Test a game.md
docs/Nero/When something goes wrong.md
docs/RESEARCH.md
docs/SECURITY.md
docs/TESTING.md
host/devices.py
host/projects.py
host/walkthrough.py
integration/channel.py
integration/pad.py
integration/lifecycle.py
integration/picture.py
integration/pilot.py
integration/session.py
mcp/core.py
mcp/install.py
mcp/server.py
mcp/startrail.py
native/nero.c
native/nero.h
security/paired.py
templates/catalog.json
templates/observatory.c
tests/native/test_ui.py
tests/bridge/check_channel.py
tests/bridge/check_stdio.py
tests/bridge/check_pad.py
tests/bridge/test_guard.c
tests/capture/test_capture.py
tests/capture/test_app_channel.py
tests/capture/test_display.py
tests/capture/test_video_pair.py
tests/capture/test_presence.py
tests/capture/test_health.py
tests/capture/test_ftpsrv.py
tests/capture/test_apps.py
tests/capture/test_screenshot.py
tests/clients/compare.py
tests/clients/test_clients.py
tests/host/test_projects.py
tests/host/test_guide.py
tests/host/test_native_cli.py
tests/host/test_device_cli.py
tests/host/test_walkthrough.py
tests/integration/check_loop.py
tests/integration/test_lifecycle.py
tests/integration/test_title_export.py
tests/integration/test_session.py
tests/integration/view.c
tests/mcp/test_protocol.py
tests/native/check_frontend.py
tests/native/test_demo.py
tests/native/test_frontend.c
tests/native/test_g19.c
tests/security/test_paired.py""".splitlines()


def validate(vault):
    notes = {
        name[:-3]: raw.decode("utf8")
        for name, raw in vault.items()
        if name.endswith(".md")
    }
    if len({name.casefold() for name in notes}) != len(notes):
        raise ValueError("Duplicate note name")
    pages = {
        "Start Here",
        "Set up Nero",
        "Make your first app",
        "Change something",
        "Find and fix a problem",
        "Test a game",
        "When something goes wrong",
        "Reference",
    }
    if not pages <= notes.keys():
        raise ValueError("Missing required section")
    links = 0
    images = 0
    for name, text in notes.items():
        targets = [unquote(t) for t in re.findall(r"\]\(([^)]+)\)", text)]
        if "[[" in text or (name != "Start Here" and "Start Here.md" not in targets):
            raise ValueError("Use Markdown links and include a return: " + name)
        if name == "Start Here" and not {p + ".md" for p in notes if p != name} <= set(targets):
            raise ValueError("Guide index is incomplete")
        for ref in targets:
            if ref not in vault:
                raise ValueError("Missing reference: " + ref)
            links += 1
        for alt, ref in re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", text):
            if not alt.strip() or ref not in vault or not ref.startswith("media/"):
                raise ValueError("Missing image or description")
            images += 1
    if not images or hashlib.sha256(vault[MEDIA]).hexdigest() != COUNTER_SHA:
        raise ValueError("Expected the annotated PC example")
    canvas = json.loads(vault["First project.canvas"])
    ids = [n["id"] for n in canvas["nodes"] + canvas["edges"]]
    if len(ids) != len(set(ids)) or any(
        not re.fullmatch("[0-9a-f]{16}", x) for x in ids
    ):
        raise ValueError("Canvas IDs must be unique")
    nodes = {n["id"]: n["file"] for n in canvas["nodes"]}
    if not all(f in vault for f in nodes.values()) or not {
        p + ".md" for p in notes
    } <= set(nodes.values()):
        raise ValueError("Missing Canvas target")
    reached = {k for k, v in nodes.items() if v == "Start Here.md"}
    for edge in canvas["edges"]:
        if edge["fromNode"] not in nodes or edge["toNode"] not in nodes:
            raise ValueError("Broken edge")
    for _ in nodes:
        reached.update(e["toNode"] for e in canvas["edges"] if e["fromNode"] in reached)
    if reached != set(nodes):
        raise ValueError("Disconnected map")
    return {"notes": len(notes), "links": links, "images": images, "map_targets": len(nodes)}


def archive(dest, label, data):
    path = dest / (label + ".zip")
    with ZipFile(path, "x") as z:
        for name, value in sorted(data.items()):
            item = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            z.writestr(item, value, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(path) as z:
        if (
            z.testzip()
            or z.namelist() != sorted(data)
            or any(z.read(n) != b for n, b in data.items())
        ):
            raise ValueError("Archive changed")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(dest, image):
    if not __debug__ or dest.resolve().is_relative_to(ROOT):
        raise ValueError("Use a fresh folder outside the checkout with checks enabled")
    if not image.is_file() or image.is_symlink() or image.stat().st_size > 2_000_000:
        raise ValueError("Need an approved comparison")
    data = {}
    for name in INCLUDE:
        p = ROOT / name
        if not p.is_file() or p.resolve() != p or p.stat().st_size > 1_000_000:
            raise ValueError("Unexpected file or link: " + name)
        raw = p.read_bytes()
        # Allow only the canonical RFC 1918 definition line, never a host.
        scanned = raw
        if name == "adapters/presence.py":
            definition = (b'_PRIVATE = tuple(IPv4Network(net) for net in '
                          b'("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))')
            if raw.splitlines().count(definition) != 1:
                raise ValueError("Check private network declarations")
            scanned = b"\n".join(line for line in raw.splitlines() if line != definition)
        if re.search(
            rb"(?i)(?:10\.\d+|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d+\.\d+|[A-Z]:[\\/](?:Users|Projects)[\\/]|-----BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{25,}",
            scanned,
        ):
            raise ValueError("Review private content: " + name)
        data[name] = raw
    data[WIKI + MEDIA] = image.read_bytes()
    vault = {k[len(WIKI) :]: v for k, v in data.items() if k.startswith(WIKI)}
    report = validate(vault)
    dest.mkdir(parents=True, exist_ok=False)
    hashes = {
        "Nero-Preview.zip": archive(
            dest, "Nero-Preview", {"Nero-Preview/" + k: v for k, v in data.items()}
        ),
        "Nero-Wiki.zip": archive(
            dest, "Nero-Wiki", {"Nero/" + k: v for k, v in vault.items()}
        ),
    }
    (dest / "SHA256SUMS.txt").write_text(
        "".join(f"{h}  {k}\n" for k, h in hashes.items()),
        encoding="ascii",
        newline="\n",
    )
    print(json.dumps(dict(**report, files=len(data), sha256=hashes)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True, help="New private output folder")
    p.add_argument(
        "--comparison",
        type=Path,
        default=ROOT / WIKI / MEDIA,
        help="Approved, labeled PC counter comparison",
    )
    a = p.parse_args()
    build(a.out, a.comparison)

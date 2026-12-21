"""Convert an app-exported picture to PNG without modifying its source."""

import argparse
import json
from pathlib import Path
import struct
import zlib
from integration.session import decode, verify_build, SIZE


def png(frame):
    def chunk(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data))
        )

    head = struct.pack(">IIBBBBB", frame.width, frame.height, 8, 2, 0, 0, 0)
    step = frame.width * 3
    rows = b"".join(
        b"\0" + frame.rgb[k : k + step] for k in range(0, len(frame.rgb), step)
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", head)
        + chunk(b"IDAT", zlib.compress(rows, 3))
        + chunk(b"IEND", b"")
    )


def main():
    p = argparse.ArgumentParser(
        description="Save a copy of a Star Trail picture. An offline file is not proof of a live PS5 session."
    )
    p.add_argument("picture", type=Path, help="Nero.frame from the app")
    p.add_argument("output", type=Path, help="A new .png file")
    p.add_argument("--session", required=True, help="Session ID from the launch record")
    p.add_argument(
        "--build-dir", type=Path, help="Folder with the original build and its record"
    )
    p.add_argument("--sha256", help="Approved build checksum")
    p.add_argument(
        "--host-test",
        metavar="BUILD",
        help="Read a computer test picture instead. Supply its test build ID.",
    )
    a = p.parse_args()
    try:
        if a.host_test is not None:
            if a.sha256 is not None or a.build_dir is not None:
                p.error("Choose one picture source")
            source, build = "host", a.host_test
        else:
            if not a.build_dir or not a.sha256:
                p.error("For app pictures give --build-dir and --sha256")
            source = "app"
            build = verify_build(
                Path(__file__).resolve().parents[1], a.build_dir, a.sha256
            )
        if (
            not a.picture.is_file()
            or a.picture.is_symlink()
            or a.output.suffix.lower() != ".png"
            or a.output.is_symlink()
        ):
            p.error("Choose a regular picture and a new PNG name")
        with a.picture.open("rb") as f:
            shot = decode(
                f.read(SIZE + 513), source=source, build=build, session=a.session
            )
        pixels = png(shot.frame)
        with a.output.open("xb") as out:
            out.write(pixels)
        print(
            json.dumps(
                dict(shot.compact(), live=False, scene=shot.scene, session=shot.session)
            )
        )
    except FileExistsError:
        p.error("That picture exists. Choose a new name.")
    except (OSError, ValueError, OverflowError, RecursionError):
        p.error(
            "Check the picture, source, build, session and destination. The original was not changed."
        )


if __name__ == "__main__":
    main()

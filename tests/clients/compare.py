"""Compare two recorded Star Trail host runs. No accounts or network access."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from integration.picture import png
from integration.session import decode

ACTIONS = ('launch', 'cross', 'right', 'circle', 'down', 'cross')
EVENTS = ('ready', 'frame_saved', 'settings', 'frame_saved', 'settings_saved',
          'settings', 'frame_saved', 'menu', 'frame_saved', 'menu', 'frame_saved',
          'menu', 'frame_saved')
DIGITS = {(2, 6, 2, 2, 7): 1, (7, 1, 7, 4, 7): 2}


def require(condition):
    if not condition:
        raise ValueError('Inconsistent counter evidence')


def digit(image, x, y):
    rows = tuple(sum((image.pixel(x+5*i, y+5*j) == (246, 245, 243)) << (2-i)
                     for i in range(3)) for j in range(5))
    require(rows in DIGITS)
    return DIGITS[rows]


def log_records(raw, build):
    records = [json.loads(line) for line in raw.splitlines()]
    require(tuple(r['event'] for r in records) == EVENTS)
    fields = {'ms', 'frame', 'beat', 'fps', 'background', 'counter', 'stars'}
    for r in records:
        require(set(r) == fields | {'event', 'build', 'scene'})
        require(r['build'] == build and r['scene'] in ('menu', 'settings'))
        require(all(type(r[k]) is int and 0 <= r[k] < 2**32 for k in fields))
    return records


def read(root, name):
    path = root / name
    require(path.resolve().is_relative_to(root.resolve()) and path.stat().st_size < 2000000)
    return path.read_bytes()


def validate_picture(picture, f):
    # The app writes one IDAT, no filters. zlib output varies by platform.
    import zlib
    template = png(f)
    require(picture[:33] == template[:33] and picture[-12:] == template[-12:])
    require(picture[37:41] == b'IDAT' and int.from_bytes(picture[33:37], 'big') == len(picture)-57)
    require(zlib.crc32(picture[37:-16]) == int.from_bytes(picture[-16:-12], 'big'))
    stream = zlib.decompressobj()
    pixels = stream.decompress(picture[41:-16], 1 + (1+f.width*3)*f.height)
    require(stream.eof and not stream.unused_data and pixels == zlib.decompress(template[41:-16]))


def run(root):
    rows = [json.loads(line) for line in read(root, 'timeline.jsonl').splitlines()[:6]]
    require(tuple(r['action'] for r in rows) == ACTIONS)
    build, session = rows[0]['build'], rows[0]['session']
    require(all(re.fullmatch('[a-f0-9]{16}', v) for v in (build, session)))
    logs = log_records(read(root, 'logs/menu.log'), build)
    saved = [r for r in logs if r['event'] == 'frame_saved']
    total = 0
    for i, (row, log) in enumerate(zip(rows, saved, strict=True), 1):
        base = f'menu-{i:03}-{row["action"]}'
        require(row['original'] == base+'.frame' and row['picture'] == base+'.png')
        require((row['source'], row['build'], row['session']) == ('host', build, session))
        raw = read(root, 'originals/'+base+'.frame')
        picture = read(root, 'screenshots/'+base+'.png')
        require(sha256(raw).hexdigest() == row['original_sha'])
        require(sha256(picture).hexdigest() == row['png_sha'])
        shot = decode(raw, source='host', build=build, session=session)
        f = shot.frame
        require(row['frame_id'] == f.frame_id == log['frame'] == i)
        require(row['width'] == f.width == 480 and row['height'] == f.height == 270)
        require(row['scene'] == shot.scene and row['sha256'] == f.sha256)
        validate_picture(picture, f)
        require(all(log[k] == getattr(shot, k) for k in ('scene', 'beat', 'background', 'counter', 'stars')))
        total += len(png(f))
    small = f.crop(254, 110, 30, 36)
    shown = digit(f, 260, 116)
    require(shown == digit(small, 6, 6))
    summary = dict(build=build, frame=f.frame_id, counter=shot.counter,
                   background=shot.background, shown=shown, action=ACTIONS[-1])
    return (dict(log=logs, actions=ACTIONS, shown=shown), summary, total, len(png(small)))


def costs(full, compact):
    require(0 < compact <= full)
    return dict(full=full, compact=compact, reduction_pct=round(100*(full-compact)/full, 2))


def compare(before, after):
    a, b = run(before), run(after)
    require(a[1]['build'] != b[1]['build'])
    payload = [json.dumps({'before': a[i], 'after': b[i]}, separators=(',', ':')) for i in (0, 1)]
    return dict(full=payload[0], compact=payload[1],
                text_bytes=costs(*(len(p.encode()) for p in payload)),
                png_bytes=costs(a[2]+b[2], a[3]+b[3]),
                estimated_32px_tiles=costs(12*15*9, 2*1*2))


if __name__ == '__main__':
    print(json.dumps(compare(Path(sys.argv[1]), Path(sys.argv[2]))))

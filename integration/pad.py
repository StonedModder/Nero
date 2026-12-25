"""One application gesture. Coordinates are percentages; positive is right/down."""
from dataclasses import dataclass
from struct import pack


BUTTON_NAMES = ('cross', 'circle', 'triangle', 'square', 'up', 'down', 'left', 'right',
                'l1', 'r1', 'l3', 'r3', 'options', 'create', 'touchpad', 'ps')
MASK = {name: 1 << i for i, name in enumerate(BUTTON_NAMES)}
RANGES = {'frame_id': (1, 0xffffffff), 'hold_ms': (1, 2000),
          'lx': (-100, 100), 'ly': (-100, 100), 'rx': (-100, 100), 'ry': (-100, 100),
          'l2': (0, 255), 'r2': (0, 255)}


@dataclass(frozen=True, slots=True)
class Pad:
    frame_id: int
    buttons: tuple[str, ...] = ()
    lx: int = 0
    ly: int = 0
    rx: int = 0
    ry: int = 0
    l2: int = 0
    r2: int = 0
    hold_ms: int = 50

    def __post_init__(self):
        for key, (lo, hi) in RANGES.items():
            value = getattr(self, key)
            if type(value) is not int or not lo <= value <= hi:
                raise ValueError(key)
        keys = self.buttons
        if (type(keys) is not tuple or len(keys) > len(MASK)
                or any(type(k) is not str or k not in MASK for k in keys)
                or len(keys) != len(set(keys)) or {'up', 'down'} <= set(keys)
                or {'left', 'right'} <= set(keys)
                or not (keys or self.lx or self.ly or self.rx or self.ry or self.l2 or self.r2)):
            raise ValueError('Invalid or empty gesture')

    @classmethod
    def parse(cls, args):
        fields = dict(args)
        keys = fields.pop('buttons', [])
        if (type(keys) is not list or len(keys) > len(MASK) or 'frame_id' not in fields
                or fields.keys() - RANGES.keys()):
            raise ValueError('Expected a frame and a gesture')
        return cls(buttons=tuple(keys), **fields)

    def wire(self, session):
        state = pack('>H6BH', sum(MASK[k] for k in self.buttons), self.lx + 100,
                     self.ly + 100, self.rx + 100, self.ry + 100, self.l2, self.r2, self.hold_ms)
        return f'PAD {session} {self.frame_id:08x} {state.hex()}\n'.encode('ascii')


def pad_tool(scope):
    props = {key: {'type': 'integer', 'minimum': lo, 'maximum': hi}
             for key, (lo, hi) in RANGES.items()}
    props['hold_ms']['default'] = 50
    props['timeout_ms'] = {'type': 'integer', 'minimum': 1, 'maximum': 3000, 'default': 3000}
    props.update(version={'type': 'integer', 'const': 1}, scope={'type': 'string', 'const': scope},
                 image={'type': 'boolean', 'default': False},
                 buttons={'type': 'array', 'uniqueItems': True, 'maxItems': len(MASK),
                          'items': {'type': 'string', 'enum': list(BUTTON_NAMES)}})
    return {'name': 'pad', 'description': 'App gesture on latest frame. +x right, +y down. '
            'Returns a fresh frame after release. Set image=true for PNG.',
            'inputSchema': {'type': 'object', 'properties': props, 'required': ['frame_id'],
                            'additionalProperties': False}}

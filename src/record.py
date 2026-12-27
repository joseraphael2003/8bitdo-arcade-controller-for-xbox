"""Codec for the 128-byte custom record of the 8BitDo Arcade Controller for Xbox.

Offline only: nothing here talks to hardware. The layout comes from static analysis
of Ultimate Software X 1.5.1.0; see docs/PROTOCOL.md for evidence and open questions.
"""
import struct
from dataclasses import dataclass, field

SIZE = 128
MAGIC = 0x20201123
EMPTY = bytes(SIZE)

# Slot order in the record, with each button's code.
BUTTONS = {
    'LSB': 0x2, 'RSB': 0x4, 'P1': 0x2000000, 'P2': 0x4000000,
    'Up': 0x200, 'Down': 0x100, 'Left': 0x80, 'Right': 0x40,
    'A': 0x2000, 'B': 0x1000, 'X': 0x10, 'Y': 0x20,
    'LB': 0x400, 'RB': 0x800, 'LT': 0x4000, 'RT': 0x8000,
}
# P1 and P2 are sources only; the app stores them as unassigned when used as targets.
TARGETS = {name: code for name, code in BUTTONS.items() if name not in ('P1', 'P2')}
_TARGET_NAMES = {code: name for name, code in TARGETS.items()} | {0: None}


class Unrecognised(ValueError):
    """The bytes are neither empty nor a setup this code understands."""


# crc, profile state, reserved, flags | flags, 16 keys | flags, settings, colours, pad | flags, mode, pad
_LAYOUT = struct.Struct('<HBBI I16I I2s36s2s IB3s')


def default_mapping():
    return {name: name if name in TARGETS else None for name in BUTTONS}


@dataclass
class Record:
    """Decoded settings. The defaults are the ones the official app uses."""
    mapping: dict = field(default_factory=default_mapping)
    colours: list = field(default_factory=lambda: [(250, 0, 0)] * 12)
    socd: int = 0
    profile_state: int = 0
    light_settings: bytes = b'\x3f\x04'
    reserved: int = 0
    light_padding: bytes = bytes(2)
    socd_padding: bytes = bytes(3)

    def encode(self, crc=0):
        """Serialize with the given CRC field; see seal()."""
        if self.mapping.keys() != BUTTONS.keys():
            raise ValueError('mapping must cover exactly the 16 buttons')
        if len(self.colours) != 12 or any(len(c) != 3 for c in self.colours):
            raise ValueError('expected 12 RGB colours')
        if not 0 <= self.socd <= 3:
            raise ValueError('SOCD mode must be 0-3')
        if (len(self.light_settings), len(self.light_padding), len(self.socd_padding)) != (2, 2, 3):
            raise ValueError('wrong length for a preserved field')
        keys = []
        for name in BUTTONS:
            target = self.mapping[name]
            if isinstance(target, int):  # a code decode() had no name for
                keys.append(target)
                continue
            if target is not None and target not in TARGETS:
                raise ValueError(f'{name} cannot be mapped to {target!r}')
            keys.append(TARGETS[target] if target else 0)
        return _LAYOUT.pack(
            crc, self.profile_state, self.reserved, MAGIC, MAGIC, *keys,
            MAGIC, self.light_settings, bytes(v for c in self.colours for v in c),
            self.light_padding, MAGIC, self.socd, self.socd_padding)


def decode(data):
    """Return a Record, or None for an empty profile: all zeros after the CRC and profile state.

    A mapping code without a name is kept as its number. Anything else that cannot be
    interpreted raises Unrecognised, so that it is never mistaken for an empty profile.
    """
    if len(data) != SIZE:
        raise ValueError(f'expected {SIZE} bytes, got {len(data)}')
    if not any(data[3:]):
        return None
    f = _LAYOUT.unpack(data)
    _, state, reserved, flags, map_flags = f[:5]
    keys, (rgb_flags, settings, colours, rgb_pad, socd_flags, mode, socd_pad) = f[5:21], f[21:]
    if flags != MAGIC:
        raise Unrecognised('record has data but not the magic of a configured one')
    if (map_flags, rgb_flags, socd_flags) != (MAGIC,) * 3:
        raise Unrecognised('configured record has a section without the magic')
    if mode > 3:
        raise Unrecognised(f'unknown SOCD mode {mode}')
    return Record(
        mapping={name: _TARGET_NAMES.get(k, k) for name, k in zip(BUTTONS, keys)},
        colours=[tuple(colours[i:i + 3]) for i in range(0, 36, 3)],
        socd=mode, profile_state=state, light_settings=settings,
        reserved=reserved, light_padding=rgb_pad, socd_padding=socd_pad)


def untested(target, current):
    """Buttons that `target` maps to an unnamed code they do not already hold in `current`."""
    wanted = decode(target)
    if wanted is None:
        return []
    try:
        held = decode(current)
    except Unrecognised:
        held = None
    return [name for name, code in wanted.mapping.items()
            if isinstance(code, int) and (held is None or held.mapping[name] != code)]


def crc16(data):
    """CRC-16/MCRF4XX, as used by the app."""
    crc = 0xffff
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = crc >> 1 ^ (0x8408 if crc & 1 else 0)
    return crc


def seal(data):
    """Fill in the CRC as the firmware does on save: over everything after the profile state byte."""
    return struct.pack('<H', crc16(data[3:])) + data[2:]

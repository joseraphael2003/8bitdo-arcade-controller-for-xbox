"""Single settings as name=value text, the form used by `arcadectl set` and `show`."""
import re
from dataclasses import replace

from record import BUTTONS, TARGETS

_SOURCES = {name.lower(): name for name in BUTTONS}
_TARGET_NAMES = {name.lower(): name for name in TARGETS} | {'none': None}
# Colour slot order, confirmed on hardware. P1, P2, LSB and RSB have no slot.
COLOUR_KEYS = ('Left', 'Down', 'Right', 'X', 'Y', 'RB', 'LB', 'LT', 'RT', 'B', 'A', 'Up')
_COLOURS = {f'colour.{key.lower()}': i for i, key in enumerate(COLOUR_KEYS)}
# What is sent while opposite directions are held, by mode number: neither; Up (Left+Right
# stays neutral); the key pressed last; the key pressed first. Observed on hardware.
SOCD_MODES = ('neutral', 'up', 'last', 'first')


def describe(record):
    """Every setting by name, in values that apply() accepts."""
    return ({name: f'{target:#x}' if isinstance(target, int) else target or 'none'
             for name, target in record.mapping.items()}
            | {f'colour.{key}': bytes(colour).hex() for key, colour in zip(COLOUR_KEYS, record.colours)}
            | {'socd': SOCD_MODES[record.socd]})


def apply(record, changes):
    """Return a copy of the record with a list of name=value changes made."""
    mapping, colours, socd, seen = dict(record.mapping), list(record.colours), record.socd, set()
    for change in changes:
        name, _, value = change.lower().partition('=')
        if name in seen:
            raise ValueError(f'{name} is given twice')
        seen.add(name)
        if name in _SOURCES and re.fullmatch('0x[0-9a-f]+', value):
            held = record.mapping[_SOURCES[name]]
            if int(value, 16) != (held if isinstance(held, int) else TARGETS.get(held, 0)):
                raise ValueError(f'{change}: a code is only accepted if the button already holds it')
        elif name in _SOURCES:
            if value not in _TARGET_NAMES:
                raise ValueError(f'{change}: a button maps to one of {", ".join(TARGETS)} or none')
            mapping[_SOURCES[name]] = _TARGET_NAMES[value]
        elif name in _COLOURS or name == 'colours':
            if not re.fullmatch('#?[0-9a-f]{6}', value):
                raise ValueError(f'{change}: a colour is six hex digits, such as ff8000')
            colour = tuple(bytes.fromhex(value.lstrip('#')))
            if name == 'colours':
                colours = [colour] * 12
            else:
                colours[_COLOURS[name]] = colour
        elif name == 'socd':
            if value not in SOCD_MODES:
                raise ValueError(f'{change}: socd is one of {", ".join(SOCD_MODES)}')
            socd = SOCD_MODES.index(value)
        else:
            raise ValueError(f'{change}: unknown setting; use a button name, colours, socd '
                             f'or colour.KEY with KEY one of {", ".join(COLOUR_KEYS)}')
    if 'colours' in seen and seen & _COLOURS.keys():
        raise ValueError('use either colours or single key colours, not both')
    return replace(record, mapping=mapping, colours=colours, socd=socd)

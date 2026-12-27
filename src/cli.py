"""Command line for the Arcade Controller for Xbox. Run it through ./arcadectl."""
import argparse
import re
import sys
from pathlib import Path

import device
import settings
import store
from record import BUTTONS, EMPTY, Record, decode, seal
from session import CHUNK, SAVE, SIZE, WRITE, ProtocolError, Session, build_packet, guarded_write

_BUTTONS = {name.lower() for name in BUTTONS}


def load(source):
    """`empty`, `default` (the official app's defaults) or a 128-byte file."""
    if source == 'empty':
        return seal(EMPTY)
    if source == 'default':
        return seal(Record().encode())
    data = Path(source).read_bytes()
    if len(data) != SIZE:
        raise ValueError(f'{source}: expected {SIZE} bytes, got {len(data)}')
    return data


def backup(data):
    path = store.backup(data)
    print(f'Backed up current record to {path}')
    return path


def show(data):
    record = decode(data)
    if record is None:
        print('Empty profile')
        return
    print(f'Profile is {"on" if record.profile_state == 1 else "off"}')
    for name, value in settings.describe(record).items():
        print(f'{name}={value}')


def plan(target, save):
    """Preview the packets a write would send, assuming every chunk is accepted whole.

    An offline preview: it cannot know the controller's current on/off byte, so that
    byte may differ in a real write.
    """
    packets = [build_packet(n, WRITE, min(CHUNK, SIZE - at), SIZE, at, target[at:at + CHUNK])
               for n, at in enumerate(range(0, SIZE, CHUNK), 1)]
    return packets + [build_packet(len(packets) + 1, SAVE)] * save


def _check_changes(changes):
    """Reject malformed changes before opening the controller; `BUTTON=0x...` waits for the read."""
    precheck = []
    for change in changes:
        name, sep, value = change.lower().partition('=')
        if sep and name in _BUTTONS and re.fullmatch('0x[0-9a-f]+', value):
            change = f'{name}=none'
        precheck.append(change)
    settings.apply(Record(), precheck)


def change_settings(session, changes, save):
    """Apply single changes to what the controller holds; only previews unless `save` is set."""
    current = session.read()
    before = decode(current)
    if before is None:
        print("Profile is empty: starting from the official app's defaults")
    base = before or Record(profile_state=current[2])
    after = settings.apply(base, changes)
    old, new = settings.describe(base), settings.describe(after)
    for name in new:
        if new[name] != old[name]:
            print(f'{name}: {old[name]} -> {new[name]}')
    target = seal(after.encode())
    if target[3:] == current[3:]:
        print('Nothing to change')
    elif save:
        guarded_write(session, target, current, backup, True)
        print('Saved and verified')
    else:
        print('Preview only: add --save to write this to the controller')


def main(argv=None, connect=None):
    parser = argparse.ArgumentParser(prog='arcadectl')
    parser.add_argument('-v', '--verbose', action='store_true', help='print every packet')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('dump', help='read, back up and show the record')
    sub = commands.add_parser('show', help='show a record file; no hardware access')
    sub.add_argument('source', help='empty, default or a 128-byte file')
    sub = commands.add_parser('set', help='change single settings and keep the rest',
                              description='Changes: BUTTON=TARGET (P1=A, X=none), colour.KEY=RRGGBB '
                                          '(colour.Up=0000ff), colours=RRGGBB for all keys, '
                                          'socd=neutral, up, last or first.')
    sub.add_argument('changes', nargs='+', metavar='name=value')
    sub.add_argument('--save', action='store_true', help='write it; without this, only preview')
    for name, text in (('plan', 'preview the write packets; no hardware access. '
                                'The on/off byte is unknown and may differ'),
                       ('write', 'replace the whole record on the controller')):
        sub = commands.add_parser(name, help=text)
        sub.add_argument('target', help='empty, default or a 128-byte file')
        sub.add_argument('--save', action='store_true', help='also send the save command')
        if name == 'write':
            sub.add_argument('--expect', default='empty',
                             help='what the controller must hold now (default: empty)')
    args = parser.parse_args(argv)

    try:
        if args.command == 'show':
            show(load(args.source))
            return 0
        if args.command == 'plan':
            for packet in plan(load(args.target), args.save):
                print(packet.hex())
            return 0
        if args.command == 'write':
            target, expected = load(args.target), load(args.expect)
        if args.command == 'set':
            _check_changes(args.changes)
        real = connect is None
        connect = device.controller if real else connect
        log = print if args.verbose else (lambda line: None)
        opened = False
        try:
            with connect(log) as session:
                opened = True
                if args.command == 'dump':
                    data = session.read()
                    backup(data)
                    try:
                        show(data)
                    except ValueError:
                        print(data.hex())
                        raise
                elif args.command == 'set':
                    change_settings(session, args.changes, args.save)
                else:
                    guarded_write(session, target, expected, backup, args.save)
                    print('Saved and verified' if args.save else 'Accepted by the controller, NOT saved')
        except (ProtocolError, OSError, ValueError) as error:
            print(f'error: {error}', file=sys.stderr)
            code = 1
        else:
            code = 0
        if real and not device.input_returned():
            print('warning: xpad did not come back; replug the controller', file=sys.stderr)
            return 1
        if real and opened:
            print('xpad is attached')
        return code
    except (ProtocolError, OSError, ValueError) as error:
        print(f'error: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())

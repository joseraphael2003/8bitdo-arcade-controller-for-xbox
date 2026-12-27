"""Decode direction bits from usbmon text on stdin. Usage: ... | watch_dpad.py BUS DEV"""
import sys, time
address = f'Ii:{int(sys.argv[1])}:{int(sys.argv[2]):03}:1'
BITS = {1: 'Up', 2: 'Down', 4: 'Left', 8: 'Right'}
FACE = {0x10: 'A', 0x20: 'B', 0x40: 'X', 0x80: 'Y'}
print('Watching raw reports', flush=True)
last, start = None, time.monotonic()
for line in iter(sys.stdin.readline, ''):
    f = line.split()
    if len(f) < 8 or f[2] != 'C' or f[3] != address or f[6] != '=':
        continue
    data = bytes.fromhex(''.join(f[7:]))
    if data[0] != 0x20 or len(data) < 6:
        continue
    state = [n for b, n in BITS.items() if data[5] & b] + [n for b, n in FACE.items() if data[4] & b]
    if state != last:
        print(f'{time.monotonic() - start:8.3f} {"+".join(state) or "-"}', flush=True)
        last = state

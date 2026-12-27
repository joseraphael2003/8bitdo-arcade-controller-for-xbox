"""Passively print button events from the wired controller's evdev node."""
import glob, struct, sys, time
from pathlib import Path
NAMES = {304: 'A', 305: 'B', 307: 'X', 308: 'Y', 310: 'LB', 311: 'RB', 314: 'View', 315: 'Menu',
         316: 'Xbox', 317: 'LSB', 318: 'RSB', 167: 'Share'}
AXES = {2: 'LT', 5: 'RT', 16: 'DpadX', 17: 'DpadY'}
for d in Path('/sys/bus/usb/devices').iterdir():
    try:
        if (d / 'idVendor').read_text().strip() + (d / 'idProduct').read_text().strip() == '2dc8202c':
            break
    except OSError:
        pass
else:
    sys.exit('controller not found')
node = '/dev/input/' + Path(glob.glob(f'{d}/{d.name}:1.0/input/input*/event*')[0]).name
event = struct.Struct('llHHi')
with open(node, 'rb', buffering=0) as f:
    print(f'Watching {node}', flush=True)
    start = time.monotonic()
    while data := f.read(event.size):
        _, _, kind, code, value = event.unpack(data)
        if kind in (1, 3):
            name = (NAMES if kind == 1 else AXES).get(code, f'type{kind}:{code}')
            print(f'{time.monotonic() - start:8.3f} {name} {value}', flush=True)

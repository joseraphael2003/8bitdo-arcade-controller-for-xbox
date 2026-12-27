"""Find, lock and open the Arcade Controller for Xbox."""
import errno
import fcntl
import os
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

from session import ProtocolError, Session
from usb_link import open_link

VENDOR, PRODUCT = '2dc8', '202c'
RULE = Path(__file__).resolve().parents[1] / 'packaging' / '70-8bitdo-arcade.rules'
PERMISSION_HELP = f'''No permission to use the controller.
Install the udev rule for your user, then unplug and replug the controller:

sudo install -m644 "{RULE}" /etc/udev/rules.d/
sudo udevadm control --reload
sudo udevadm trigger --action=add --subsystem-match=usb --attr-match=idVendor=2dc8 --attr-match=idProduct=202c'''


class DeviceError(OSError):
    pass


def find(root=Path('/sys/bus/usb/devices'), dev=Path('/dev/bus/usb')):
    """Return `(status, node)` for the Arcade Controller, reading only files.

    `status` is `absent`, `several`, `no_permission`, `unbound` or `ready`. `node` is
    the /dev path when there is one controller and its numbers can be read, else None.
    Binding is checked before permission.
    """
    try:
        entries = list(Path(root).iterdir())
    except OSError:
        entries = []
    devices = []
    for entry in entries:
        try:
            vendor = (entry / 'idVendor').read_text().strip()
            product = (entry / 'idProduct').read_text().strip()
        except OSError:
            continue
        if (vendor, product) == (VENDOR, PRODUCT):
            devices.append(entry)
    if not devices:
        return 'absent', None
    if len(devices) > 1:
        return 'several', None
    device = devices[0]
    try:
        bus = int((device / 'busnum').read_text())
        number = int((device / 'devnum').read_text())
    except (OSError, ValueError):
        return 'absent', None
    node = Path(dev) / f'{bus:03d}' / f'{number:03d}'
    driver = device / f'{device.name}:1.0' / 'driver'
    try:
        bound = Path(os.readlink(driver)).name == 'xpad'
    except OSError:
        if not device.exists():
            return 'absent', None
        bound = False
    if not bound:
        return 'unbound', node
    if not os.access(node, os.R_OK | os.W_OK):
        if not device.exists():
            return 'absent', None
        return 'no_permission', node
    return 'ready', node


@contextmanager
def _lock():
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    if not runtime:
        raise DeviceError('XDG_RUNTIME_DIR is not set; cannot lock the controller')
    path = Path(runtime) / 'arcadectl.lock'
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    except OSError as error:
        raise DeviceError(f'cannot open the lock file {path}: {error}') from error
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK):
                raise DeviceError('the controller is in use by another program') from error
            raise DeviceError(f'cannot lock {path}: {error}') from error
        yield
    finally:
        os.close(fd)


def _failure(status):
    if status == 'absent':
        return DeviceError('expected one controller on USB, found 0')
    if status == 'several':
        return DeviceError('Connect only one controller')
    if status == 'no_permission':
        return DeviceError(PERMISSION_HELP)
    if status == 'unbound':
        return DeviceError('xpad is not bound to the controller')
    raise ValueError(status)


@contextmanager
def controller(log, node=None):
    """Take the lock, require a ready controller, open it and yield a synced Session.

    With `node`, only that device path is opened; if `find()` now reports another path
    the controller was reconnected and nothing is opened.
    """
    with _lock():
        status, found = find()
        if status != 'ready':
            raise _failure(status)
        if node is not None and Path(node) != found:
            raise DeviceError('The controller was reconnected. Nothing was written.')
        path = found if node is None else Path(node)
        with ExitStack() as stack:
            try:
                link = stack.enter_context(open_link(path))
            except OSError as error:
                raise DeviceError(f'cannot open the controller: {error}') from error
            try:
                session = Session(link, log)
                session.sync()
            except (OSError, ProtocolError) as error:
                raise DeviceError(f'cannot initialise the controller: {error}') from error
            yield session


def input_returned(timeout=2):
    """Wait until xpad is bound again; a controller that is gone counts as fine."""
    end = time.monotonic() + timeout
    while True:
        status = find()[0]
        if status != 'unbound':
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.05)

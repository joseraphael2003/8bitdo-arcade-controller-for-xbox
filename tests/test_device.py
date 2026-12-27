import contextlib
import ctypes
import fcntl
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import device
import store
import usb_link
from record import EMPTY, Record, Unrecognised, seal


class FakeUsb:
    def __init__(self, claim=0, release=-1, on_release=None):
        self.claim, self.release, self.on_release = claim, release, on_release
        self.calls = []

    def libusb_init(self, context):
        self.calls.append('init')
        return 0

    def libusb_wrap_sys_device(self, context, fd, handle):
        self.fd = fd
        self.calls.append('wrap')
        ctypes.cast(handle, ctypes.POINTER(ctypes.c_void_p))[0] = 0x1234
        return 0

    def libusb_get_device(self, handle):
        return None

    def libusb_get_device_descriptor(self, device, descriptor):
        data = bytes(8) + struct.pack('<HH', 0x2dc8, 0x202c) + bytes(6)
        ctypes.memmove(descriptor, data, len(data))
        return 0

    def libusb_kernel_driver_active(self, handle, interface):
        return 1

    def libusb_set_auto_detach_kernel_driver(self, handle, flag):
        return 0

    def libusb_claim_interface(self, handle, interface):
        self.calls.append('claim')
        return self.claim

    def libusb_release_interface(self, handle, interface):
        self.calls.append('release')
        if self.on_release:
            self.on_release()
        return self.release

    def libusb_error_name(self, code):
        return b'usb error'

    def libusb_close(self, handle):
        os.fstat(self.fd)  # raises if the descriptor was closed too early
        self.calls.append('close')

    def libusb_exit(self, context):
        self.calls.append('exit')


class StubSession:
    def __init__(self, link, log):
        self.link, self.log = link, log

    def sync(self):
        pass


def make_device_tree(base, *, devices=1, driver='xpad', node=True):
    base = Path(base)
    root, dev = base / 'sys', base / 'dev'
    root.mkdir(parents=True)
    drivers = []
    for number in range(1, devices + 1):
        entry = root / f'1-{number}'
        entry.mkdir()
        (entry / 'idVendor').write_text('2dc8\n')
        (entry / 'idProduct').write_text('202c\n')
        (entry / 'busnum').write_text(str(number))
        (entry / 'devnum').write_text(str(number))
        interface = entry / f'{entry.name}:1.0'
        interface.mkdir()
        if driver is not None:
            os.symlink(f'/bus/usb/drivers/{driver}', interface / 'driver')
        drivers.append(interface / 'driver')
        if node:
            target = dev / f'{number:03d}' / f'{number:03d}'
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b'')
    return root, dev, drivers[0]


@contextlib.contextmanager
def fake_controller(root, dev, usb, runtime):
    real_find = device.find
    with mock.patch.object(device, 'find', lambda: real_find(root, dev)), \
         mock.patch.object(device, 'Session', StubSession), \
         mock.patch.object(usb_link, '_load', lambda: usb), \
         mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(runtime)}):
        yield


def lock_free(path):
    with Path(path).open('a+b') as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        fcntl.flock(f, fcntl.LOCK_UN)
        return True


class Find(unittest.TestCase):
    def test_find_reports_each_status(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            self.assertEqual(device.find(base / 'missing', base / 'dev'), ('absent', None))

            (base / 'empty' / 'sys').mkdir(parents=True)
            self.assertEqual(device.find(base / 'empty' / 'sys', base / 'dev'), ('absent', None))

            half = base / 'half'
            entry = half / 'sys' / '1-1'
            entry.mkdir(parents=True)
            (entry / 'idVendor').write_text('2dc8\n')
            (entry / 'idProduct').write_text('202c\n')
            self.assertEqual(device.find(half / 'sys', half / 'dev'), ('absent', None))

            root, dev, _ = make_device_tree(base / 'several', devices=2, node=False)
            self.assertEqual(device.find(root, dev), ('several', None))

            root, dev, _ = make_device_tree(base / 'unbound', driver='usbhid', node=False)
            self.assertEqual(device.find(root, dev), ('unbound', dev / '001' / '001'))

            root, dev, _ = make_device_tree(base / 'unbound-none', driver=None, node=False)
            self.assertEqual(device.find(root, dev), ('unbound', dev / '001' / '001'))

            root, dev, _ = make_device_tree(base / 'no-permission', node=False)
            self.assertEqual(device.find(root, dev), ('no_permission', dev / '001' / '001'))

            root, dev, _ = make_device_tree(base / 'ready')
            self.assertEqual(device.find(root, dev), ('ready', dev / '001' / '001'))


class Controller(unittest.TestCase):
    def test_lock_refuses_a_second_holder(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            runtime = base / 'run'
            runtime.mkdir()
            with (runtime / 'arcadectl.lock').open('wb') as held:
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with mock.patch.object(device, 'find', side_effect=AssertionError('found')), \
                     mock.patch.object(device, 'open_link', side_effect=AssertionError('opened')), \
                     mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(runtime)}):
                    with self.assertRaisesRegex(device.DeviceError, 'in use by another program'):
                        with device.controller(lambda line: None):
                            pass
            with mock.patch.object(device, 'find', side_effect=AssertionError('found')), \
                 mock.patch.object(device, 'open_link', side_effect=AssertionError('opened')), \
                 mock.patch.dict(os.environ):
                os.environ.pop('XDG_RUNTIME_DIR', None)
                with self.assertRaisesRegex(device.DeviceError, 'XDG_RUNTIME_DIR'):
                    with device.controller(lambda line: None):
                        pass

    def test_controller_checks_node_and_lock_on_open_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            runtime = base / 'run'
            runtime.mkdir()
            root, dev, _ = make_device_tree(base)
            with mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(runtime)}):
                real_find = device.find
                with mock.patch.object(device, 'find', lambda: real_find(root, dev)), \
                     mock.patch.object(device, 'open_link', side_effect=AssertionError('opened')):
                    with self.assertRaisesRegex(device.DeviceError, 'reconnected'):
                        with device.controller(lambda line: None, node=dev / '009' / '009'):
                            pass
                self.assertTrue(lock_free(runtime / 'arcadectl.lock'))

                usb = FakeUsb(claim=-1)
                with fake_controller(root, dev, usb, runtime):
                    with self.assertRaisesRegex(device.DeviceError, 'cannot open'):
                        with device.controller(lambda line: None):
                            pass
                self.assertIn('close', usb.calls)
                self.assertIn('exit', usb.calls)
                self.assertTrue(lock_free(runtime / 'arcadectl.lock'))

    def test_release_error_does_not_replace_result_or_input_returned(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            runtime = base / 'run'
            runtime.mkdir()
            root, dev, driver = make_device_tree(base)
            usb = FakeUsb(on_release=driver.unlink)
            with fake_controller(root, dev, usb, runtime):
                with device.controller(lambda line: None) as session:
                    result = session
                self.assertIsInstance(result, StubSession)
                self.assertIn('close', usb.calls)
                self.assertFalse(device.input_returned(timeout=0))
                os.symlink('/bus/usb/drivers/xpad', driver)
                self.assertTrue(device.input_returned(timeout=0))
                root.rename(base / 'sys-gone')
                self.assertTrue(device.input_returned(timeout=0))

        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            runtime = base / 'run'
            runtime.mkdir()
            root, dev, _ = make_device_tree(base)
            usb = FakeUsb()
            with fake_controller(root, dev, usb, runtime):
                with self.assertRaisesRegex(ValueError, 'job failed'):
                    with device.controller(lambda line: None):
                        raise ValueError('job failed')
                self.assertIn('close', usb.calls)


class Store(unittest.TestCase):
    def test_profile_names_and_replace(self):
        good = seal(Record().encode())
        data = bytes([0x12, 0x34, 1]) + good[3:]
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, {'XDG_DATA_HOME': folder}):
            for bad in ('', '   ', '.hidden', 'a/b', 'a\nb', 'a\x7fb', 'x' * 81):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    store.save_profile(bad, good)
            self.assertFalse((Path(folder) / 'arcadectl').exists())

            path = store.save_profile('  My Setup  ', data)
            self.assertEqual(path, Path(folder) / 'arcadectl' / 'profiles' / 'My Setup.bin')
            self.assertEqual(path.read_bytes(), bytes([0x12, 0x34, 0]) + good[3:])
            with self.assertRaises(FileExistsError):
                store.save_profile('My Setup', good)
            self.assertEqual(path.read_bytes(), bytes([0x12, 0x34, 0]) + good[3:])

            other = seal(Record(socd=1).encode())
            self.assertEqual(store.save_profile('My Setup', other, replace=True), path)
            self.assertEqual(path.read_bytes(), other[:2] + b'\0' + other[3:])

            longest = 'x' * 80
            store.save_profile(longest, good)
            self.assertEqual(store.profiles(), [
                ('My Setup', path, other[:2] + b'\0' + other[3:]),
                (longest, Path(folder) / 'arcadectl' / 'profiles' / f'{longest}.bin', good),
            ])
            store.delete_profile('My Setup')
            self.assertFalse(path.exists())

    def test_profiles_refuse_empty_and_unrecognised_files(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, {'XDG_DATA_HOME': folder}):
            profiles = Path(folder) / 'arcadectl' / 'profiles'
            profiles.mkdir(parents=True)
            empty = profiles / 'Empty.bin'
            empty.write_bytes(EMPTY)
            with self.assertRaisesRegex(ValueError, r'This profile is empty\. '
                                                    r'Use Factory Setting to clear the controller\.'):
                store.read_profile(empty)
            odd = bytearray(Record().encode())
            odd[0x7c] = 4
            odd_file = profiles / 'Odd.bin'
            odd_file.write_bytes(bytes(odd))
            with self.assertRaises(Unrecognised):
                store.read_profile(odd_file)
            with self.assertRaisesRegex(ValueError, 'This profile is empty'):
                store.save_profile('EmptySave', EMPTY)
            with self.assertRaises(Unrecognised):
                store.save_profile('OddSave', bytes(odd))

            good = seal(Record().encode())
            good_file = profiles / 'Good.bin'
            good_file.write_bytes(good)
            (profiles / 'Short.bin').write_bytes(b'short')
            (profiles / 'empty-list.bin').write_bytes(EMPTY)
            self.assertEqual(store.read_profile(good_file), good)
            self.assertEqual(store.profiles(), [('Good', good_file, good)])

    def test_backups_are_exact_newest_configured_and_deduplicated(self):
        base = b'\x12\x34' + Record().encode()[2:]
        same = bytes([0x55, 0x66, 1]) + base[3:]
        other = seal(Record(socd=1).encode())
        odd = bytearray(Record().encode())
        odd[0x7c] = 4
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(store, 'BACKUPS', Path(folder)):
            (Path(folder) / 'notes.txt').write_text('ignore')
            self.assertEqual(store.backups(), [])
            times = iter([100, 200, 300, 400, 500, 600])
            with mock.patch.object(store.time, 'time_ns', side_effect=lambda: next(times)):
                p_empty = store.backup(EMPTY)
                p_odd = store.backup(bytes(odd))
                p_base = store.backup(base)
                p_same = store.backup(same)
                p_other = store.backup(other)
                store.backup(b'short')
            self.assertEqual(p_empty.read_bytes(), EMPTY)
            self.assertEqual(p_odd.read_bytes(), bytes(odd))
            self.assertEqual(p_base.read_bytes(), base)
            self.assertEqual(p_same.read_bytes(), same)
            self.assertEqual(store.backups(), [(p_other, other), (p_same, same)])


if __name__ == '__main__':
    unittest.main()

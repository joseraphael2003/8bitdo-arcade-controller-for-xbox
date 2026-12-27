"""libusb link to the controller's GIP interface, using a device path."""
import ctypes as c
import os
import struct
import time
from contextlib import contextmanager

VENDOR, PRODUCT = 0x2dc8, 0x202c
_INTERFACE, _IN, _OUT = 0, 0x81, 0x01
_TIMED_OUT = -7


def _load():
    usb = c.CDLL('libusb-1.0.so.0')
    usb.libusb_wrap_sys_device.argtypes = [c.c_void_p, c.c_ssize_t, c.POINTER(c.c_void_p)]
    usb.libusb_get_device.restype = c.c_void_p
    usb.libusb_get_device.argtypes = [c.c_void_p]
    usb.libusb_get_device_descriptor.argtypes = [c.c_void_p, c.c_void_p]
    usb.libusb_error_name.restype = c.c_char_p
    usb.libusb_interrupt_transfer.argtypes = [
        c.c_void_p, c.c_ubyte, c.c_void_p, c.c_int, c.POINTER(c.c_int), c.c_uint]
    return usb


class UsbLink:
    def __init__(self, usb, handle):
        self._usb, self._handle = usb, handle

    def _check(self, code):
        if code < 0:
            raise OSError(self._usb.libusb_error_name(code).decode())
        return code

    def send(self, packet):
        size = c.c_int()
        self._check(self._usb.libusb_interrupt_transfer(
            self._handle, _OUT, packet, len(packet), c.byref(size), 1000))
        if size.value != len(packet):
            raise OSError(f'short USB transfer: {size.value} of {len(packet)} bytes')

    def receive(self, timeout):
        end = time.monotonic() + timeout
        buffer, size = c.create_string_buffer(64), c.c_int()
        while time.monotonic() < end:
            code = self._usb.libusb_interrupt_transfer(
                self._handle, _IN, buffer, 64, c.byref(size), 100)
            if code != _TIMED_OUT:
                self._check(code)
                yield buffer.raw[:size.value]


@contextmanager
def open_link(node):
    """Open `node` read-write without following symlinks and borrow the interface from xpad."""
    usb, handle = _load(), c.c_void_p()
    link = UsbLink(usb, handle)
    link._check(usb.libusb_init(None))
    fd = None
    try:
        fd = os.open(node, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
        link._check(usb.libusb_wrap_sys_device(None, fd, c.byref(handle)))
        descriptor = c.create_string_buffer(18)
        link._check(usb.libusb_get_device_descriptor(usb.libusb_get_device(handle), descriptor))
        if struct.unpack_from('<HH', descriptor, 8) != (VENDOR, PRODUCT):
            raise OSError('descriptor is not an Arcade Controller for Xbox')
        if link._check(usb.libusb_kernel_driver_active(handle, _INTERFACE)) != 1:
            raise OSError('no kernel driver is bound; refusing to take over')
        link._check(usb.libusb_set_auto_detach_kernel_driver(handle, 1))
        link._check(usb.libusb_claim_interface(handle, _INTERFACE))
        try:
            yield link
        finally:
            try:
                link._check(usb.libusb_release_interface(handle, _INTERFACE))
            except Exception:
                pass
    finally:
        if handle:
            usb.libusb_close(handle)
        if fd is not None:
            os.close(fd)  # libusb needs it until the handle is closed
        usb.libusb_exit(None)

"""Configuration protocol for the Arcade Controller for Xbox, independent of USB.

A link provides send(packet) and receive(timeout), which yields raw packets until the
timeout expires. Reading, writing and saving are proven on hardware; see docs/PROTOCOL.md.
"""
import struct

from record import SIZE, decode, seal, untested

HEADER = struct.Struct('<HHIII')  # command, parameter, chunk length, total length, offset
WRITE, READ, SAVE = 1, 2, 6
REPLY = 4
CHUNK = 41
# Seconds. The app allows 300 for a write reply, 3 for a read and 2 for a save.
TIMEOUTS = {WRITE: 60.0, READ: 5.0, SAVE: 10.0}
_BACKGROUND = (0x03, 0x07, 0x20)  # status, Xbox button and gameplay reports


class ProtocolError(Exception):
    pass


class NoReply(ProtocolError):
    pass


class ControllerChanged(ProtocolError):
    """The controller holds other settings than expected; nothing was written."""

    def __init__(self, message, current):
        super().__init__(message)
        self.current = current


class UntestedMapping(ProtocolError):
    """The target has mapping codes never tried on this controller; nothing was written."""


class NotSaved(ProtocolError):
    """The transfer failed before the save command; the saved record is untouched."""


class Unverified(ProtocolError):
    """The save command was sent, but the stored record is unknown or not the wanted one."""


def build_packet(seq, command, length=0, total=0, offset=0, data=b''):
    if command not in (WRITE, READ, SAVE):
        raise ValueError(f'command {command:#x} is not allowed')
    body = b'\x04' + HEADER.pack(command, 0, length, total, offset) + data
    return bytes([0x13, 0x20, seq, 60]) + body.ljust(60, b'\0')


def parse_packet(packet):
    """Split a GIP packet into its command and payload, ignoring USB padding."""
    if len(packet) < 4 or packet[1] & 0xc0 or 4 + packet[3] > len(packet):
        raise ProtocolError(f'unexpected GIP framing: {packet.hex()}')
    end = 4 + packet[3]
    if any(packet[end:]):
        raise ProtocolError(f'data after the declared GIP length: {packet.hex()}')
    return packet[0], packet[4:end]


class Session:
    def __init__(self, link, log=lambda line: None):
        self.link, self.log, self._seq = link, log, 0

    def sync(self):
        """Absorb the first reply after the interface changed hands.

        The host often drops the controller's first packet, which fits a USB data toggle
        mismatch left by the driver change. No later packet has been lost.
        """
        try:
            self._exchange(READ, timeout=1.0, length=CHUNK, total=SIZE)
        except NoReply:
            self.log('First reply was lost; continuing')

    def _exchange(self, command, timeout=None, **fields):
        """Send one request and return its reply. Never retries: a lost reply is an error."""
        timeout = timeout or TIMEOUTS[command]
        self._seq = self._seq % 255 + 1
        packet = build_packet(self._seq, command, **fields)
        self.log(f'OUT {packet.hex()}')
        self.link.send(packet)
        for raw in self.link.receive(timeout):
            kind, payload = parse_packet(raw)
            if kind in _BACKGROUND:
                continue
            self.log(f'IN  {raw.hex()}')
            if kind != 0x12:
                continue
            if len(payload) < HEADER.size:
                raise ProtocolError(f'short reply: {raw.hex()}')
            reply, param, length, total, offset = HEADER.unpack_from(payload)
            if (reply, param) != (REPLY, command):
                raise ProtocolError(f'unexpected reply to command {command}: {raw.hex()}')
            return length, total, offset, payload[HEADER.size:]
        raise NoReply(f'no reply to command {command} within {timeout:g} s')

    def _transfer(self, command, offset, data=b''):
        size = min(CHUNK, SIZE - offset)
        length, total, at, body = self._exchange(
            command, length=size, total=SIZE, offset=offset, data=data)
        if (total, at) != (SIZE, offset) or not 0 < length <= size:
            raise ProtocolError(f'reply does not match the request at offset {offset}')
        return length, body

    def read(self):
        record = b''
        while len(record) < SIZE:
            length, body = self._transfer(READ, len(record))
            if len(body) < length:
                raise ProtocolError(f'truncated data at offset {len(record)}')
            record += body[:length]
        return record

    def write(self, record):
        """Transfer a record without saving it."""
        if len(record) != SIZE:
            raise ValueError(f'expected {SIZE} bytes')
        offset = 0
        while offset < SIZE:
            offset += self._transfer(WRITE, offset, record[offset:offset + CHUNK])[0]

    def save(self):
        self._exchange(SAVE)


def differences(a, b):
    return ', '.join(f'{i:#04x}: {x:02x} -> {y:02x}' for i, (x, y) in enumerate(zip(a, b)) if x != y)


def guarded_write(session, target, expected, backup, save):
    """Replace the record only if its settings currently equal those in `expected`.

    The CRC and the profile state are left out of comparisons: the firmware owns the
    first, and the profile button can change the second at any time. A configured target
    takes over the current profile state, so that writing never switches the profile.

    `backup` receives the current record before anything is sent. The controller buffers
    unsaved writes and keeps returning the saved record, so the result can only be read
    back after saving. Saving therefore relies on a matching reply for every chunk.

    Returns the record read back after saving, or None without `save`. Only NotSaved and
    Unverified mean that anything was sent beyond reads.
    """
    empty = decode(target) is None
    current = session.read()
    backup(current)
    latest = session.read()
    if latest[3:] != current[3:]:
        raise ProtocolError('two reads differ; nothing was written')
    if current[3:] != expected[3:]:
        raise ControllerChanged('current record is not the expected one; nothing was written. '
                                f'Differences: {differences(expected, current)}', current)
    buttons = untested(target, current)
    if buttons:
        raise UntestedMapping('mapping codes not tested on this controller; nothing was written: '
                              + ', '.join(buttons))
    target = target[:2] + (b'\0' if empty else latest[2:3]) + target[3:]
    try:
        session.write(target)
    except Exception as error:
        raise NotSaved(f'write was interrupted and NOT saved: {error}') from error
    if not save:
        return None
    try:
        session.save()
        stored = session.read()
    except Exception as error:
        raise Unverified(f'save was sent but its result is unknown: {error}') from error
    wanted = seal(target)
    if (stored[:2], stored[3:]) != (wanted[:2], wanted[3:]):
        raise Unverified('record differs from the expected one after saving: '
                         f'{differences(wanted, stored)}')
    return stored

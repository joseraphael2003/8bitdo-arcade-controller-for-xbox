import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import cli
import session
from record import EMPTY, Record, seal
from session import (ControllerChanged, NotSaved, ProtocolError, Session, UntestedMapping, Unverified,
                     guarded_write)

DEFAULT = cli.load('default')
GAMEPLAY = bytes([0x20, 0, 7, 0x20]) + bytes(32)


class FakeController:
    """Parses raw packets on its own terms. `fault(command, offset)` may return a replacement reply."""

    def __init__(self, record=EMPTY, accept=41, fault=lambda command, offset: None):
        self.buffer, self.flash = bytearray(128), bytes(record)
        self.accept, self.fault, self.commands, self.pending = accept, fault, [], []

    def send(self, packet):
        assert len(packet) == 64 and packet[:2] == b'\x13\x20' and packet[2] and packet[3:5] == b'\x3c\x04'
        command, param, length, total, offset = struct.unpack_from('<HHIII', packet, 5)
        assert param == 0
        self.commands.append(command)
        self.pending = [GAMEPLAY]
        override = self.fault(command, offset)
        if override is not None:
            self.pending += override
            return
        data = b''
        if command == 6:
            assert (length, total, offset) == (0, 0, 0)
            self.flash = seal(bytes(self.buffer))
        else:
            assert total == 128 and offset + length <= 128
            length = min(length, self.accept)
            if command == 1:
                self.buffer[offset:offset + length] = packet[21:21 + length]
            else:
                data = self.flash[offset:offset + length]
        self.pending.append(reply(command, length, total, offset, data))

    def receive(self, timeout):
        yield from self.pending


def reply(command, length, total, offset, data=b'', kind=4):
    payload = struct.pack('<HHIII', kind, command, length, total, offset) + data
    return (bytes([0x12, 0, 9, len(payload)]) + payload).ljust(64, b'\0')


def run(controller, target=DEFAULT, expected=EMPTY, save=True):
    backups = []
    guarded_write(Session(controller), target, expected, backups.append, save)
    return backups


class Packets(unittest.TestCase):
    def test_write_and_save_bytes(self):
        data = bytes(range(41))
        self.assertEqual(session.build_packet(1, session.WRITE, 41, 128, 82, data),
                         bytes.fromhex('1320013c 04 0100 0000 29000000 80000000 52000000') + data + bytes(2))
        self.assertEqual(session.build_packet(5, session.SAVE),
                         bytes.fromhex('1320053c 04 0600') + bytes(57))

    def test_read_matches_packet_sent_to_real_hardware(self):
        self.assertEqual(session.build_packet(4, session.READ, 5, 128, 123).hex(),
                         '1320043c040200000005000000800000007b' + '0' * 92)

    def test_other_commands_are_refused(self):
        with self.assertRaises(ValueError):
            session.build_packet(1, 0x0c)


class Reading(unittest.TestCase):
    def test_read_sends_only_read_commands(self):
        for accept in (41, 7):
            fake = FakeController(DEFAULT, accept)
            self.assertEqual(Session(fake).read(), DEFAULT)
            self.assertEqual(set(fake.commands), {2})

    def test_sync_tolerates_only_a_missing_first_reply(self):
        lost = [[]]
        fake = FakeController(DEFAULT, fault=lambda *_: lost.pop() if lost else None)
        s = Session(fake)
        s.sync()
        self.assertEqual(s.read(), DEFAULT)
        self.assertEqual(set(fake.commands), {2})
        with self.assertRaises(ProtocolError):
            Session(FakeController(fault=lambda *_: [reply(2, 0, 0, 0, kind=5)])).sync()

    def test_bad_replies_are_rejected(self):
        for bad in ([], [reply(2, 41, 128, 41, bytes(41))], [reply(2, 41, 64, 0, bytes(41))],
                    [reply(2, 0, 128, 0)], [reply(2, 42, 128, 0, bytes(42))], [reply(2, 41, 128, 0, bytes(40))],
                    [reply(1, 41, 128, 0, bytes(41))], [reply(2, 41, 128, 0, bytes(41), kind=5)],
                    [b'\x12\0\1\2\4\0'], [b'\x12\x80\1\0'], [b'\x12\0\1\x3d' + bytes(20)]):
            with self.subTest(bad=bad), self.assertRaises(ProtocolError):
                Session(FakeController(fault=lambda *_: bad)).read()


class GuardedWrite(unittest.TestCase):
    def test_round_trip_and_undo(self):
        for accept in (41, 10):
            fake = FakeController(accept=accept)
            self.assertEqual(run(fake), [EMPTY])
            self.assertEqual(fake.flash, DEFAULT)
            self.assertEqual(run(fake, EMPTY, DEFAULT), [DEFAULT])
            self.assertEqual(fake.flash, seal(EMPTY))
            run(fake)  # an empty record with a CRC still counts as empty
            self.assertEqual(fake.flash, DEFAULT)

    def test_without_save_flash_is_untouched(self):
        fake = FakeController()
        run(fake, save=False)
        self.assertNotIn(6, fake.commands)
        self.assertEqual(fake.flash, EMPTY)

    def test_nothing_is_written_when_the_record_is_unexpected(self):
        fake, backups = FakeController(DEFAULT), []
        with self.assertRaisesRegex(ControllerChanged, 'nothing was written') as caught:
            guarded_write(Session(fake), EMPTY, EMPTY, backups.append, True)
        self.assertEqual((set(fake.commands), backups), ({2}, [DEFAULT]))
        self.assertEqual(caught.exception.current, DEFAULT)

    def test_untested_code_is_written_only_where_the_controller_holds_it(self):
        def holding(button, **fields):
            record = Record(**fields)
            record.mapping[button] = 0x8
            return seal(record.encode())
        fake = FakeController(DEFAULT)
        with self.assertRaisesRegex(UntestedMapping, 'P1'):
            run(fake, holding('P1'), DEFAULT)
        self.assertEqual(set(fake.commands), {2})
        fake = FakeController(holding('P1'))
        run(fake, holding('P1', socd=1), holding('P1'))
        self.assertEqual(fake.flash, holding('P1', socd=1))

    def test_a_write_never_switches_the_profile(self):
        on = seal(Record(profile_state=1).encode())
        fake = FakeController(on)
        target = seal(Record(socd=1).encode())
        stored = guarded_write(Session(fake), target, on, lambda _: None, True)
        self.assertEqual(stored, seal(Record(socd=1, profile_state=1).encode()))
        self.assertEqual(fake.flash, stored)
        run(fake, b'\0\0\1' + bytes(125), stored)
        self.assertEqual(fake.flash, seal(EMPTY))

    def test_nothing_is_written_when_the_backup_fails(self):
        def fail(_):
            raise OSError('disk full')
        fake = FakeController()
        with self.assertRaises(OSError):
            guarded_write(Session(fake), DEFAULT, EMPTY, fail, True)
        self.assertEqual(set(fake.commands), {2})

    def test_invalid_target_sends_nothing(self):
        for target in (b'', DEFAULT[:-1], EMPTY[:-1] + b'\1', DEFAULT[:8] + b'\0' + DEFAULT[9:]):
            fake = FakeController()
            with self.subTest(target=target), self.assertRaises(ValueError):
                run(fake, target)
            self.assertEqual(fake.commands, [])

    def test_failed_write_is_never_saved_or_retried(self):
        for bad in ([], [reply(1, 41, 128, 41, kind=5)], [reply(1, 0, 128, 41)], [reply(1, 41, 128, 0)]):
            fake = FakeController(fault=lambda command, at: bad if (command, at) == (1, 41) else None)
            with self.subTest(bad=bad), self.assertRaisesRegex(NotSaved, 'NOT saved'):
                run(fake)
            self.assertEqual(fake.commands.count(1), 2)
            self.assertNotIn(6, fake.commands)

    def test_acknowledged_but_ignored_write_is_reported_after_saving(self):
        fake = FakeController(fault=lambda command, at:
                              [reply(1, min(41, 128 - at), 128, at)] if command == 1 else None)
        with self.assertRaisesRegex(Unverified, 'differs from the expected one after saving'):
            run(fake)
        self.assertEqual(fake.commands.count(6), 1)

    def test_lost_save_reply_is_reported_as_unknown_and_not_retried(self):
        fake = FakeController(fault=lambda command, at: [] if command == 6 else None)
        with self.assertRaisesRegex(Unverified, 'unknown'):
            run(fake)
        self.assertEqual(fake.commands.count(6), 1)


class Plan(unittest.TestCase):
    def test_plan_matches_a_write_to_a_controller_that_is_off(self):
        sent = []
        fake = FakeController()
        original = fake.send
        fake.send = lambda packet: (sent.append(packet), original(packet))
        run(fake)
        strip = lambda packets: [p[:2] + p[3:] for p in packets]  # sequence numbers differ
        self.assertEqual(strip(p for p in sent if p[5] in (1, 6)), strip(cli.plan(DEFAULT, True)))


if __name__ == '__main__':
    unittest.main()

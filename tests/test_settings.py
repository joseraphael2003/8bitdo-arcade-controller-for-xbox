import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src'), str(Path(__file__).resolve().parent)]
import cli
import settings
import store
from record import EMPTY, Record, decode, seal
from session import Session
from test_session import FakeController


class Apply(unittest.TestCase):
    def test_changes_only_what_is_named(self):
        base = Record()
        new = settings.apply(base, ['p1=lt', 'X=NONE', 'colour.x=#0000FF', 'socd=LAST'])
        old, now = settings.describe(base), settings.describe(new)
        self.assertEqual({k: v for k, v in now.items() if old[k] != v},
                         {'P1': 'LT', 'X': 'none', 'colour.X': '0000ff', 'socd': 'last'})
        self.assertEqual(base, Record())

    def test_bytes_land_in_the_right_places(self):
        raw = settings.apply(Record(), ['P2=B', 'colour.Up=010203', 'socd=first']).encode()
        self.assertEqual(raw[0x18:0x1c], bytes.fromhex('00100000'))
        self.assertEqual(raw[0x73:0x76], b'\1\2\3')
        self.assertEqual(raw[0x7c], 3)

    def test_description_can_be_applied_back(self):
        record = settings.apply(Record(), ['P1=A', 'A=none', 'colours=102030', 'socd=up'])
        text = [f'{k}={v}' for k, v in settings.describe(record).items()]
        self.assertEqual(settings.apply(Record(), text), record)

    def test_unknown_code_is_kept_but_cannot_be_assigned(self):
        record = Record()
        record.mapping['LSB'] = 3
        text = settings.describe(record)
        self.assertEqual(text['LSB'], '0x3')
        self.assertEqual(settings.apply(record, [f'{k}={v}' for k, v in text.items()]), record)
        for bad in ('P1=0x3', 'LSB=0x5', 'LSB=0x'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                settings.apply(record, [bad])

    def test_bad_changes_are_rejected(self):
        for bad in (['P1'], ['P1='], ['P1=P2'], ['P1=Xbox'], ['Menu=A'], ['colour.P1=000000'], ['colour.Down=red'],
                    ['colour.Down=fff'], ['socd=4'], ['socd=down'], ['socd='], ['nope=1'], ['P1=A', 'p1=B'],
                    ['colours=000000', 'colour.Down=ffffff']):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                settings.apply(Record(), bad)


class SetCommand(unittest.TestCase):
    def run_cli(self, fake, *argv):
        @contextlib.contextmanager
        def connect(log):
            session = Session(fake, log)
            session.sync()
            yield session

        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(store, 'BACKUPS', Path(folder)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(argv, connect)
            self.backups = [p.read_bytes() for p in Path(folder).iterdir()]
        return code, out.getvalue()

    def test_preview_sends_only_reads(self):
        fake = FakeController()
        code, out = self.run_cli(fake, 'set', 'P1=A')
        self.assertEqual((code, set(fake.commands), self.backups), (0, {2}, []))
        self.assertIn('P1: none -> A', out)

    def test_save_on_an_empty_profile_starts_from_defaults(self):
        fake = FakeController()
        self.assertEqual(self.run_cli(fake, 'set', 'P1=A', '--save')[0], 0)
        self.assertEqual(decode(fake.flash), settings.apply(Record(), ['P1=A']))
        self.assertEqual(self.backups, [EMPTY])

    def test_later_changes_keep_earlier_ones_and_unknown_bytes(self):
        start = bytearray(settings.apply(Record(), ['P1=A', 'socd=up']).encode())
        start[0x03], start[0x50:0x52], start[0x7d] = 7, b'\x11\x22', 9
        fake = FakeController(seal(bytes(start)))
        self.assertEqual(self.run_cli(fake, 'set', 'colour.Left=00ff00', '--save')[0], 0)
        start[0x52:0x55] = b'\0\xff\0'
        self.assertEqual(fake.flash, seal(bytes(start)))

    def test_active_profile_can_be_changed_even_if_saving_switches_it_off(self):
        fake = FakeController(seal(Record(profile_state=1).encode()))
        original = fake.send

        def send(packet):
            original(packet)
            if packet[5] == 6:
                fake.flash = fake.flash[:2] + b'\0' + fake.flash[3:]
        fake.send = send
        self.assertEqual(self.run_cli(fake, 'set', 'socd=up', '--save')[0], 0)
        self.assertEqual(decode(fake.flash).socd, 1)

    def test_no_change_writes_nothing(self):
        fake = FakeController(seal(Record().encode()))
        code, out = self.run_cli(fake, 'set', 'A=A', '--save')
        self.assertEqual((code, set(fake.commands)), (0, {2}))
        self.assertIn('Nothing to change', out)

    def test_bad_input_never_reaches_the_controller(self):
        fake = FakeController()
        self.assertEqual(self.run_cli(fake, 'set', 'P1=Xbox', '--save')[0], 1)
        self.assertEqual(fake.commands, [])

    def test_unrecognised_record_is_left_alone(self):
        odd = bytearray(Record().encode())
        odd[0x7c] = 4
        fake = FakeController(bytes(odd))
        self.assertEqual(self.run_cli(fake, 'set', 'P1=A', '--save')[0], 1)
        self.assertEqual(set(fake.commands), {2})


if __name__ == '__main__':
    unittest.main()

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import record
from record import EMPTY, Record, Unrecognised, decode

MAGIC = bytes.fromhex('23112020')


class Layout(unittest.TestCase):
    def test_default_record_matches_hand_built_bytes(self):
        keys = [2, 4, 0, 0, 0x200, 0x100, 0x80, 0x40, 0x2000, 0x1000, 0x10, 0x20,
                0x400, 0x800, 0x4000, 0x8000]
        expected = (bytes(4) + MAGIC
                    + MAGIC + b''.join(k.to_bytes(4, 'little') for k in keys)
                    + MAGIC + b'\x3f\x04' + b'\xfa\0\0' * 12 + bytes(2)
                    + MAGIC + bytes(4))
        self.assertEqual(Record().encode(), expected)

    def test_each_setting_lands_at_its_offset(self):
        r = Record(socd=2, profile_state=1)
        r.mapping['P1'] = 'A'
        r.colours[11] = (1, 2, 3)
        raw = r.encode(crc=0xBEEF)
        self.assertEqual(raw[:2], b'\xef\xbe')
        self.assertEqual(raw[0x02], 1)
        self.assertEqual(raw[0x14:0x18], bytes.fromhex('00200000'))
        self.assertEqual(raw[0x73:0x76], b'\1\2\3')
        self.assertEqual(raw[0x7c], 2)

    def test_round_trip_preserves_every_byte_except_crc(self):
        raw = bytearray(Record().encode())
        raw[0x03], raw[0x76:0x78], raw[0x7d:0x80] = 9, b'\5\6', b'\7\x08\x09'
        self.assertEqual(decode(raw).encode(), bytes(raw))


class Decoding(unittest.TestCase):
    def test_zeros_are_empty_whatever_the_checksum_and_state(self):
        self.assertIsNone(decode(EMPTY))
        self.assertIsNone(decode(b'\x7f\x0e\1' + bytes(125)))

    def test_data_without_the_main_magic_is_not_empty(self):
        for raw in (bytes(3) + b'\1' + bytes(124), bytes(4) + bytes(4) + Record().encode()[8:]):
            with self.assertRaises(Unrecognised):
                decode(raw)

    def test_unknown_mapping_code_survives_a_round_trip(self):
        raw = bytearray(Record().encode())
        raw[0x0c:0x10] = b'\3\0\0\x80'
        self.assertEqual(decode(raw).mapping['LSB'], 0x80000003)
        self.assertEqual(decode(raw).encode(), bytes(raw))

    def test_malformed_records_are_rejected(self):
        good = Record().encode()
        for offset, value in ((0x08, 0), (0x4c, 0), (0x78, 0), (0x7c, 4)):
            bad = bytearray(good)
            bad[offset] = value
            with self.subTest(offset=hex(offset)), self.assertRaises(Unrecognised):
                decode(bad)
        with self.assertRaises(ValueError):
            decode(good[:-1])


class Encoding(unittest.TestCase):
    def test_invalid_settings_are_rejected(self):
        for change in ({'socd': 4}, {'colours': [(0, 0, 0)] * 11}, {'colours': [(256, 0, 0)] * 12},
                       {'mapping': {'A': 'B'}}, {'socd_padding': b''},
                       {'mapping': record.default_mapping() | {'P1': 'P2'}},
                       {'mapping': record.default_mapping() | {'P1': 'Xbox'}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                Record(**change).encode()


class Checksum(unittest.TestCase):
    def test_algorithm_against_published_check_value(self):
        self.assertEqual(record.crc16(b'123456789'), 0x6F91)

    def test_seal_matches_what_the_controller_stored_for_an_empty_record(self):
        self.assertEqual(record.seal(EMPTY), b'\x7f\x0e' + bytes(126))

    def test_seal_ignores_the_profile_state(self):
        self.assertEqual(record.seal(Record(profile_state=1).encode())[:2], record.seal(Record().encode())[:2])


if __name__ == '__main__':
    unittest.main()

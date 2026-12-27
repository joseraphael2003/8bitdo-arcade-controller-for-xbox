import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import assets


def _make_appx_bytes(omit=(), extra=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for rel in assets.REQUIRED:
            if rel in omit:
                continue
            z.writestr(f'Assets/{rel}', f'data:{rel}'.encode())
        for zip_name, content in extra:
            z.writestr(zip_name, content)
    return buf.getvalue()


def _make_bundle(path, appx_bytes):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('UWPAdvance_1.5.1.0_x64.appx', appx_bytes)
        z.writestr('UWPAdvance_1.5.1.0_language-en.appx', b'ignored')


class AssetsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old_xdg = os.environ.get('XDG_DATA_HOME')
        os.environ['XDG_DATA_HOME'] = str(self.root / 'data')

    def tearDown(self):
        if self.old_xdg is None:
            os.environ.pop('XDG_DATA_HOME', None)
        else:
            os.environ['XDG_DATA_HOME'] = self.old_xdg
        self.tmp.cleanup()

    def test_import_from_bundle(self):
        bundle = self.root / 'pkg.appxbundle'
        appx = _make_appx_bytes(extra=[
            ('Assets/Home/Home_USB1.png', b'usb1'),
            ('Assets/XboxWired/mapping/mapping_Swap.png', b'swap'),
            ('Assets/XboxWired/mapping/Unrelated.png', b'nope'),
            ('Assets/XboxWired/tabBar/vibration_Normal.png', b'nope'),
            ('Assets/../escape.png', b'nope'),
        ])
        _make_bundle(bundle, appx)

        assets.import_package(bundle)

        self.assertTrue(assets.ready())
        self.assertEqual(assets.path('Home/Home_USB1.png').read_bytes(), b'usb1')
        self.assertEqual(assets.path('XboxWired/mapping/mapping_Swap.png').read_bytes(), b'swap')
        self.assertFalse(assets.path('XboxWired/mapping/Unrelated.png').exists())
        self.assertFalse(assets.path('XboxWired/tabBar/vibration_Normal.png').exists())
        self.assertFalse((assets.data_dir() / 'escape.png').exists())

    def test_import_from_bare_appx(self):
        appx_path = self.root / 'pkg.appx'
        appx_path.write_bytes(_make_appx_bytes())

        assets.import_package(appx_path)

        self.assertTrue(assets.ready())
        self.assertEqual(assets.path('GT.ttf').read_bytes(), b'data:GT.ttf')

    def test_missing_file_leaves_existing_artwork_unchanged(self):
        good = self.root / 'good.appx'
        good.write_bytes(_make_appx_bytes())
        assets.import_package(good)
        sentinel = assets.path('GT.ttf').read_bytes()

        bad = self.root / 'missing.appx'
        bad.write_bytes(_make_appx_bytes(omit=('GT.ttf',)))
        with self.assertRaises(ValueError):
            assets.import_package(bad)

        self.assertTrue(assets.ready())
        self.assertEqual(assets.path('GT.ttf').read_bytes(), sentinel)

    def test_damaged_archive_leaves_existing_artwork_unchanged(self):
        good = self.root / 'good.appx'
        good.write_bytes(_make_appx_bytes())
        assets.import_package(good)
        sentinel = assets.path('GT.ttf').read_bytes()

        damaged = self.root / 'broken.appxbundle'
        damaged.write_bytes(b'not a zip archive at all')
        with self.assertRaises(ValueError):
            assets.import_package(damaged)

        corrupt_buf = io.BytesIO()
        with zipfile.ZipFile(corrupt_buf, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            for rel in assets.REQUIRED:
                if rel == 'GT.ttf':
                    z.writestr(f'Assets/{rel}', bytes(range(256)) * 8)
                else:
                    z.writestr(f'Assets/{rel}', f'data:{rel}'.encode())
        raw = bytearray(corrupt_buf.getvalue())
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            info = z.getinfo('Assets/GT.ttf')
            data_start = info.header_offset + 30 + len(info.filename)
            raw[data_start + 5] ^= 0xFF
        corrupt = self.root / 'corrupt_member.appx'
        corrupt.write_bytes(raw)
        with self.assertRaises(ValueError):
            assets.import_package(corrupt)

        self.assertTrue(assets.ready())
        self.assertEqual(assets.path('GT.ttf').read_bytes(), sentinel)


if __name__ == '__main__':
    unittest.main()

import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from model import Editor
from record import EMPTY, Record, seal
import row_pages
import store
import theme


def _app():
    return QApplication.instance() or QApplication([])


def _configured_bytes(**kwargs):
    rec = Record()
    if 'mapping' in kwargs:
        rec.mapping.update(kwargs['mapping'])
    if 'socd' in kwargs:
        rec.socd = kwargs['socd']
    if 'profile_state' in kwargs:
        rec.profile_state = kwargs['profile_state']
    return seal(rec.encode())


class RowPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old_xdg = os.environ.get('XDG_DATA_HOME')
        os.environ['XDG_DATA_HOME'] = str(self.root / 'data')
        self.old_backups = store.BACKUPS
        store.BACKUPS = self.root / 'backups'

    def tearDown(self):
        store.BACKUPS = self.old_backups
        if self.old_xdg is None:
            os.environ.pop('XDG_DATA_HOME', None)
        else:
            os.environ['XDG_DATA_HOME'] = self.old_xdg
        self.tmp.cleanup()

    def _host(self):
        host = QWidget()
        host.resize(1080, 620)
        return host

    def test_load_changes_edited_setup_without_touching_raw(self):
        editor = Editor()
        initial_raw = _configured_bytes(socd=0)
        editor.presence_changed('ready')
        editor.read_done(initial_raw)

        saved_data = _configured_bytes(mapping={'P1': 'X'}, socd=2, profile_state=1)
        store.save_profile('Combo', saved_data)

        host = self._host()
        page = row_pages.ProfilesPage(editor, store, host)
        page.refresh(editor, editor.view())
        changes = []
        page.changed.connect(lambda: changes.append(True))

        rows = page.findChildren(row_pages._ProfileRow)
        self.assertEqual(len(rows), 1)
        rows[0].load_btn.click()

        self.assertEqual(editor.record.mapping['P1'], 'X')
        self.assertEqual(editor.record.socd, 2)
        self.assertEqual(editor.raw, initial_raw)
        self.assertEqual(len(changes), 1)

        # Highlight matches by settings even when unexplained bytes differ.
        alt_rec = Record(light_settings=b'\x00\x00', reserved=9)
        alt_rec.mapping['P1'] = 'X'
        alt_rec.socd = 2
        store.save_profile('DiffBytes', seal(alt_rec.encode()))
        page.refresh(editor, editor.view())
        refreshed = [w for w in page._saved_body.findChildren(row_pages._ProfileRow)
                     if w.parent() is page._saved_body]
        self.assertEqual(len(refreshed), 2)
        self.assertTrue(all(r._selected for r in refreshed))

    def test_load_over_edits_asks_first(self):
        editor = Editor()
        editor.edit(mapping={'P1': 'A'})
        self.assertTrue(editor.pending)

        saved_data = _configured_bytes(mapping={'P1': 'Y'}, socd=3)
        store.save_profile('Other', saved_data)

        host = self._host()
        page = row_pages.ProfilesPage(editor, store, host)
        page.refresh(editor, editor.view())

        rows = page.findChildren(row_pages._ProfileRow)
        rows[0].load_btn.click()
        overlays = host.findChildren(theme.Overlay)
        self.assertEqual(len(overlays), 1)
        self.assertFalse(overlays[0].keep)
        # Still holds the unsaved edit until confirmed
        self.assertEqual(editor.record.mapping['P1'], 'A')

        # Cancel leaves edits intact
        buttons = {b.text(): b for b in overlays[0].card.findChildren(theme.FlatButton)}
        buttons['Cancel'].click()
        self.assertEqual(editor.record.mapping['P1'], 'A')

        # Confirming Load applies the profile
        rows[0].load_btn.click()
        ov2 = [o for o in host.findChildren(theme.Overlay) if not o.dismissed][0]
        buttons2 = {b.text(): b for b in ov2.card.findChildren(theme.FlatButton)}
        buttons2['Load'].click()
        self.assertEqual(editor.record.mapping['P1'], 'Y')
        self.assertEqual(editor.record.socd, 3)

    def test_import_empty_unrecognised_and_wrong_sized_files(self):
        editor = Editor()
        host = self._host()
        page = row_pages.ProfilesPage(editor, store, host)
        page.refresh(editor, editor.view())

        empty_file = self.root / 'empty.bin'
        empty_file.write_bytes(EMPTY)

        bad_socd = bytearray(_configured_bytes())
        bad_socd[0x7C] = 4
        unrec_file = self.root / 'unrecognised.bin'
        unrec_file.write_bytes(bad_socd)

        short_file = self.root / 'short.bin'
        short_file.write_bytes(b'\x00' * 10)

        for path, expected_word in (
            (empty_file, 'empty'),
            (unrec_file, 'SOCD'),
            (short_file, '128'),
        ):
            ov = page.import_file(path)
            self.assertIsNotNone(ov)
            self.assertTrue(ov.keep)
            texts = ' '.join(lbl.text() for lbl in ov.card.findChildren(QLabel))
            self.assertIn(expected_word, texts)
            ov.dismiss()

        self.assertEqual(store.profiles(), [])

    def test_focus_survives_refresh_unchanged_and_highlight_change(self):
        editor = Editor()
        data_a = _configured_bytes(mapping={'P1': 'A'}, socd=0)
        data_b = _configured_bytes(mapping={'P1': 'B'}, socd=1)
        store.save_profile('Alpha', data_a)
        store.save_profile('Beta', data_b)

        host = self._host()
        page = row_pages.ProfilesPage(editor, store, host)
        page.setGeometry(0, 0, 1080, 560)
        host.show()
        host.activateWindow()
        page.refresh(editor, editor.view())

        rows = [w for w in page._saved_body.findChildren(row_pages._ProfileRow)
                if w.parent() is page._saved_body]
        rows[0].load_btn.setFocus()
        self.app.processEvents()
        self.assertIs(host.focusWidget(), rows[0].load_btn)

        # Refresh with nothing changed keeps focus on the same button instance.
        page.refresh(editor, editor.view())
        self.app.processEvents()
        self.assertIs(host.focusWidget(), rows[0].load_btn)

        # Refresh where the highlighted row changes rebuilds rows and restores focus.
        editor.edit(mapping={'P1': 'B'}, socd=1)
        page.refresh(editor, editor.view())
        self.app.processEvents()
        new_rows = [w for w in page._saved_body.findChildren(row_pages._ProfileRow)
                    if w.parent() is page._saved_body]
        self.assertIs(host.focusWidget(), new_rows[0].load_btn)
        host.close()


if __name__ == '__main__':
    unittest.main()

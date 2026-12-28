import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PySide6.QtWidgets import QApplication, QCheckBox, QLineEdit, QWidget

import drawings
from model import Editor
import photo_pages
from record import Record
from settings import COLOUR_KEYS
import theme


def _app():
    return QApplication.instance() or QApplication([])


class PhotoPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def _host(self):
        host = QWidget()
        host.resize(1080, 620)
        return host

    def test_choosing_target_changes_only_that_button(self):
        editor = Editor()
        host = self._host()
        page = photo_pages.MappingPage(editor, host)
        page.setGeometry(0, 0, 1080, 564)
        page.refresh(editor, editor.view())
        before = dict(editor.record.mapping)
        changes = []
        page.changed.connect(lambda: changes.append(True))

        ov = page.open_picker('P1')
        tiles = {t.target_name: t for t in ov.card.findChildren(photo_pages._PickerTile)}
        tiles['A'].click()

        after = editor.record.mapping
        self.assertEqual(after['P1'], 'A')
        for k, v in before.items():
            if k != 'P1':
                self.assertEqual(after[k], v)
        self.assertEqual(len(changes), 1)
        self.assertTrue(ov.dismissed)

    def test_view_and_menu_cannot_be_chosen(self):
        editor = Editor()
        host = self._host()
        page = photo_pages.MappingPage(editor, host)
        page.refresh(editor, editor.view())

        ov = page.open_picker('P1')
        tiles = {t.target_name: t for t in ov.card.findChildren(photo_pages._PickerTile)}
        self.assertFalse(tiles['View'].isEnabled())
        self.assertFalse(tiles['Menu'].isEnabled())
        self.assertEqual(tiles['View'].toolTip(), 'Not tested on this controller yet')
        self.assertEqual(tiles['Menu'].toolTip(), 'Not tested on this controller yet')
        tiles['View'].click()
        tiles['Menu'].click()
        self.assertIsNone(editor.record.mapping['P1'])
        self.assertFalse(ov.dismissed)
        ov.dismiss()

    def test_every_target_has_a_picture_without_imported_artwork(self):
        names = [icon for icon, _ in photo_pages._EXTRA_CODES.values()]
        for name in (*names, *photo_pages._PICKER_ORDER):
            for prefix in ('mapping_', 'settingMapping/settingMapping_'):
                picture = f'XboxWired/mapping/{prefix}{name}.png'
                self.assertIsNotNone(drawings.render(picture, 36, 36, theme.font), picture)

    def test_held_unknown_code_is_shown_and_kept(self):
        editor = Editor()
        rec = Record()
        rec.mapping['LSB'] = 3
        editor.load(rec)
        host = self._host()
        page = photo_pages.MappingPage(editor, host)
        page.refresh(editor, editor.view())

        btn = page._buttons['LSB']
        self.assertIn('0x3', btn.accessibleName())
        self.assertIn('0x3', btn.toolTip())

        # Editing another button keeps LSB's unknown code intact
        ov = page.open_picker('P1')
        tiles = {t.target_name: t for t in ov.card.findChildren(photo_pages._PickerTile)}
        tiles['B'].click()
        self.assertEqual(editor.record.mapping['LSB'], 3)
        self.assertEqual(editor.record.mapping['P1'], 'B')

    def test_choosing_swatch_changes_only_that_key(self):
        editor = Editor()
        host = self._host()
        page = photo_pages.LightPage(editor, host)
        page.refresh(editor, editor.view())
        before = list(editor.record.colours)

        ov = page.open_color_card('Up')
        swatches = {s.hex_colour: s for s in ov.card.findChildren(photo_pages._SwatchButton)}
        swatches['#0000FA'].click()

        up_idx = COLOUR_KEYS.index('Up')
        for i, col in enumerate(editor.record.colours):
            if i == up_idx:
                self.assertEqual(col, (0, 0, 250))
            else:
                self.assertEqual(col, before[i])
        self.assertTrue(ov.dismissed)

    def test_apply_to_all_keys_changes_twelve(self):
        editor = Editor()
        host = self._host()
        page = photo_pages.LightPage(editor, host)
        page.refresh(editor, editor.view())

        ov = page.open_color_card('Left')
        cb = ov.card.findChild(QCheckBox)
        self.assertFalse(cb.isChecked())
        cb.setChecked(True)
        swatches = {s.hex_colour: s for s in ov.card.findChildren(photo_pages._SwatchButton)}
        swatches['#00FF00'].click()

        self.assertEqual(editor.record.colours, [(0, 255, 0)] * 12)

    def test_invalid_hex_changes_nothing(self):
        editor = Editor()
        host = self._host()
        page = photo_pages.LightPage(editor, host)
        page.refresh(editor, editor.view())
        before = list(editor.record.colours)

        ov = page.open_color_card('A')
        hex_edit = ov.card.findChild(QLineEdit)
        hex_edit.setText('not-a-color')
        hex_edit.returnPressed.emit()

        self.assertEqual(editor.record.colours, before)
        self.assertFalse(ov.dismissed)
        ov.dismiss()


if __name__ == '__main__':
    unittest.main()

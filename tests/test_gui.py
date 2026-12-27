import contextlib
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src'), str(Path(__file__).resolve().parent)]
from PySide6.QtCore import Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

import store
import theme
from gui import Window
from model import Editor
from record import Record, decode, seal
from session import Session
from test_session import FakeController

app = QApplication.instance() or QApplication([])


def raw(state=0, **fields):
    return seal(Record(profile_state=state, **fields).encode())


class Device:
    """Stands in for the device module, with controllers plugged in at paths."""
    PERMISSION_HELP = 'help'

    def __init__(self, fake=None, node='/dev/1'):
        self.status, self.node, self.fake = 'ready' if fake else 'absent', node, fake
        self.opened, self.returns = 0, True
        self.hold = threading.Event()  # jobs wait for this, so a test can act while one runs
        self.hold.set()

    def plug(self, fake, node):
        self.status, self.fake, self.node = 'ready', fake, node

    def unplug(self):
        self.status = 'absent'

    def find(self):
        return self.status, None if self.status == 'absent' else self.node

    @contextlib.contextmanager
    def controller(self, log, node=None):
        self.hold.wait(5)
        if self.status != 'ready' or node != self.node:
            raise OSError('The controller was reconnected. Nothing was written.')
        self.opened += 1
        yield Session(self.fake, log)

    def input_returned(self):
        return self.returns


class Page(QWidget):
    changed = Signal()
    artwork_requested = Signal()

    def refresh(self, editor, view):
        pass


class WindowTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.backups = Path(folder.name)
        patch = mock.patch.object(store, 'BACKUPS', self.backups)
        patch.start()
        self.addCleanup(patch.stop)

    def open(self, device):
        self.device, self.editor = device, Editor()
        self.exported = []
        window = Window(self.editor, device, store, [Page() for _ in range(4)],
                        lambda parent, data: self.exported.append(data))
        window.show()
        window.activateWindow()
        window.check()
        self.window = window
        self.addCleanup(self.discard)
        self.settle()
        return window

    def discard(self):
        self.device.hold.set()
        self.settle()
        self.window._timer.stop()
        self.window.deleteLater()
        app.processEvents()

    def settle(self):
        end = time.monotonic() + 5
        while self.editor.busy and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.001)
        self.assertIsNone(self.editor.busy)
        app.processEvents()

    def edit(self, **settings):
        self.editor.edit(**settings)
        self.window.pages[0].changed.emit()

    def press(self, key, modifier=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.window, key, modifier)
        self.settle()

    def sync(self):
        self.press(Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)

    def answer(self, text):
        button = next(b for o in self.window._overlays() for b in o.findChildren(theme.FlatButton) if b.text() == text)
        button.click()
        self.settle()

    def test_edit_and_sync(self):
        fake = FakeController(raw(1))
        self.open(Device(fake))
        self.edit(mapping={'P1': 'A'})
        self.assertEqual(self.window.status.text(), 'Unsaved changes: 1')
        self.sync()
        self.assertEqual(decode(fake.flash).mapping['P1'], 'A')
        self.assertEqual([p.read_bytes() for p in self.backups.iterdir()], [raw(1)])
        self.window._sync_shown()
        self.assertEqual(self.window.status.text(), 'Connected · Profile on')

    def test_unplug_during_a_read(self):
        device = Device(FakeController(raw(socd=1)))

        def gone(command, offset):
            device.unplug()
            raise OSError('gone')
        window = self.open(device)
        self.edit(socd=2)
        device.fake.fault = gone
        window.read()
        self.settle()
        self.assertEqual((window.status.text(), self.editor.socd), ('Controller disconnected. Changes kept.', 2))

    def test_unplug_during_a_sync(self):
        for at, writes, saves in ((1, 1, 0), (6, 4, 1)):
            with self.subTest(command=at):
                fake = FakeController(raw())
                device = Device(fake)

                def gone(command, offset):
                    if command == at:
                        device.unplug()
                        raise OSError('gone')
                fake.fault = gone
                self.open(device)
                self.edit(socd=2)
                self.sync()
                self.assertEqual(self.window.status.text(), 'Controller disconnected. Changes kept.')
                self.assertEqual(self.editor.socd, 2)
                again = FakeController(raw(socd=2) if at == 6 else raw())
                device.plug(again, '/dev/2')
                self.window.check()
                self.settle()
                self.assertEqual(self.editor.pending, at != 6)
                self.assertEqual((fake.commands.count(1), fake.commands.count(6)), (writes, saves))
                self.assertEqual(set(again.commands), {2})

    def test_shortcut_cannot_answer_a_question(self):
        device = Device(FakeController(raw()))
        window = self.open(device)
        self.edit(socd=1)
        device.unplug()
        window.check()
        other = FakeController(raw(socd=3))
        device.plug(other, '/dev/2')
        window.check()
        self.settle()
        self.assertEqual(len(window._overlays()), 1)
        self.sync()
        self.assertEqual(set(other.commands), {2})
        self.answer('Keep my changes')
        self.sync()
        self.assertEqual(decode(other.flash).socd, 1)

    def test_question_returns_after_a_second_controller_was_plugged_in(self):
        device = Device(FakeController(raw()))
        window = self.open(device)
        self.edit(socd=1)
        device.unplug()
        window.check()
        device.plug(FakeController(raw(socd=3)), '/dev/2')
        window.check()
        self.settle()
        for status in ('several', 'ready'):
            device.status = status
            window.check()
            self.settle()
            self.assertEqual(len(window._overlays()), status == 'ready')

    def test_factory_setting(self):
        fake = FakeController(raw(1, socd=1))
        window = self.open(Device(fake))
        self.edit(socd=2)
        window.factory_button.click()
        self.answer('Yes')
        self.assertIsNone(decode(fake.flash))
        self.assertEqual((self.editor.pending, window._overlays()), (False, []))

    def test_swapped_controller_is_never_written(self):
        first, second = FakeController(raw(socd=1)), FakeController(raw(socd=1))
        device = Device(first)
        window = self.open(device)
        window.factory_button.click()
        device.plug(second, '/dev/2')
        window.check()  # notices the swap
        self.settle()
        self.assertEqual(window._overlays(), [])
        self.edit(socd=2)
        third = FakeController(raw(socd=1))
        device.plug(third, '/dev/3')
        self.sync()     # before the presence check notices
        for fake in (first, second, third):
            self.assertLessEqual(set(fake.commands), {2})
        self.assertEqual(self.editor.socd, 2)

    def test_closing_waits_for_a_write(self):
        for fault, visible in ((None, False), ([], True)):
            with self.subTest(fails=visible):
                fake = FakeController(raw(1))
                device = Device(fake)
                window = self.open(device)
                self.edit(socd=1)
                fake.fault = lambda command, offset: fault if command == 1 else None
                device.hold.clear()
                window.sync()
                window.close()
                app.processEvents()
                self.assertTrue(window.isVisible())
                device.hold.set()
                self.settle()
                self.assertEqual(window.isVisible(), visible)

    def test_window_stays_open_when_input_does_not_return(self):
        device = Device(FakeController(raw(1)))
        window = self.open(device)
        self.edit(socd=1)
        device.returns = False
        device.hold.clear()
        window.sync()
        window.close()
        device.hold.set()
        self.settle()
        self.assertTrue(window.isVisible())
        self.assertIn('Replug', window.status.text())

    def test_closing_with_edits_asks(self):
        window = self.open(Device(FakeController(raw())))
        self.edit(socd=1)
        window.close()
        self.answer('Go back')
        self.assertTrue(window.isVisible())
        window.close()
        self.answer('Discard changes')
        self.assertFalse(window.isVisible())

    def test_idle_never_opens_the_controller(self):
        device = Device(FakeController(raw()))
        window = self.open(device)
        for _ in range(10):
            window._timer.timeout.emit()
            self.settle()
        self.assertEqual(device.opened, 1)

    def test_missing_permission(self):
        device = Device(FakeController(raw()))
        device.status = 'no_permission'
        window = self.open(device)
        self.assertFalse(window.actions['Help'].isVisible())  # still settling
        window._waiting -= 5
        window.check()
        self.assertTrue(window.actions['Help'].isVisible() and window.actions['Retry'].isVisible())
        self.assertEqual(device.opened, 0)
        device.status = 'ready'
        window.actions['Retry'].click()
        self.settle()
        self.assertEqual((device.opened, window.status.text()), (1, 'Connected · Profile off'))


if __name__ == '__main__':
    unittest.main()

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from model import Editor
from record import EMPTY, Record, decode, seal
from session import ControllerChanged, NotSaved, Unverified


def raw(state=0, code=None, **fields):
    record = Record(profile_state=state, **fields)
    if code:
        record.mapping['LSB'] = code
    return seal(record.encode())


ODD = raw()[:0x7c] + b'\4' + raw()[0x7d:]


def connected(data, **edits):
    editor = Editor()
    plug(editor, data)
    if edits:
        editor.edit(**edits)
    return editor


def plug(editor, data):
    editor.presence_changed('ready')
    editor.job_started('reading')
    return editor.read_done(data)


def failed(editor, kind, error):
    editor.job_started(kind)
    editor.job_failed(error)
    return editor


class States(unittest.TestCase):
    def test_every_state(self):
        def starting():
            editor = Editor()
            editor.presence_changed('starting')
            return editor

        def busy(kind):
            editor = connected(raw(), socd=1)
            editor.job_started(kind)
            return editor

        def presence(status):
            editor = connected(raw(), socd=1)
            editor.presence_changed(status)
            return editor

        def offline():
            editor = Editor()
            editor.edit_offline()
            return editor

        def input_lost():
            editor = connected(raw(), socd=1)
            editor.input_lost = True
            return editor

        def loaded(code):
            editor = connected(raw())
            editor.load(decode(raw(code=code)))
            return editor

        def synced():
            editor = connected(raw(), socd=1)
            editor.job_started('syncing')
            editor.write_done(raw(socd=1))
            return editor

        reading = 'Reading… controller input pauses briefly'
        lost = 'Controller input did not return. Replug the controller.'
        # status, actions, factory, sync, editable
        for editor, *expected in (
                (starting(), reading, (), False, False, False),
                (busy('reading'), reading, (), False, False, False),
                (busy('syncing'), 'Syncing… do not unplug', (), False, False, False),
                (presence('several'), 'Connect only one controller', (), False, False, True),
                (Editor(), 'Connect 8BitDo Arcade Controller via USB', (), False, False, True),
                (offline(), 'No controller connected', (), False, False, True),
                (presence('absent'), 'Controller disconnected. Changes kept.', (), False, False, True),
                (presence('no_permission'), 'No permission to use the controller', ('Help', 'Retry'),
                 False, False, True),
                (presence('unbound'), lost, (), False, False, True),
                (input_lost(), lost, (), False, False, True),
                (failed(connected(raw(), socd=1), 'reading', OSError('x')), 'Read failed, please try again!',
                 ('Details', 'Refresh'), False, False, True),
                (failed(connected(raw(), socd=1), 'syncing', Unverified('x')), 'Sync result unknown',
                 ('Details', 'Refresh'), False, False, True),
                (failed(connected(raw(), socd=1), 'syncing', NotSaved('x')), 'Write failed, please try again!',
                 ('Details',), True, True, True),
                (failed(connected(ODD), 'syncing', OSError('x')), 'Write failed, please try again!',
                 ('Details', 'Export', 'Refresh'), True, False, False),
                (connected(ODD), 'The controller holds a setup this app does not recognise',
                 ('Export', 'Refresh'), True, False, False),
                (loaded(8), '1 mapping is not tested on this controller', (), True, False, True),
                (synced(), 'Sync Complete', (), True, False, True),
                (connected(EMPTY), 'Empty profile · defaults shown', ('Refresh',), False, True, True),
                (connected(EMPTY, socd=1), 'Unsaved changes: 1', (), False, True, True),
                (connected(raw(), socd=1, mapping={'P1': 'A'}, colours={'Up': (1, 2, 3)}), 'Unsaved changes: 3',
                 (), True, True, True),
                (connected(raw()), 'Connected · Profile off', ('Refresh',), True, False, True),
                (connected(raw(1)), 'Connected · Profile on', ('Refresh',), True, False, True)):
            view = editor.view()
            with self.subTest(status=expected[0]):
                self.assertEqual([view.status, view.actions, view.factory, view.sync, view.editable], expected)
        self.assertTrue(Editor().view().connect_page)
        self.assertFalse(offline().view().connect_page)


class Reconnecting(unittest.TestCase):
    def test_unplugging_keeps_only_edits(self):
        editor = connected(raw(socd=2))
        editor.presence_changed('absent')
        self.assertTrue(editor.view().connect_page)
        self.assertEqual(editor.record, Record())
        editor = connected(raw(socd=2), socd=1)
        editor.presence_changed('absent')
        self.assertEqual(plug(editor, raw(1, socd=2)), 'ok')
        self.assertEqual((editor.socd, editor.view().status), (1, 'Unsaved changes: 1'))

    def test_a_different_setup_asks(self):
        for answer, socd, pending in (('keep', 1, True), ('reload', 3, False)):
            editor = connected(raw(), socd=1)
            editor.presence_changed('absent')
            self.assertEqual(plug(editor, raw(socd=3)), 'ask')
            self.assertEqual((editor.view().sync, editor.view().factory), (False, False))
            getattr(editor, answer)()
            self.assertEqual((editor.socd, editor.pending, editor.view().sync), (socd, pending, pending))

    def test_an_unanswered_question_is_asked_again(self):
        editor = connected(raw(), socd=1)
        editor.presence_changed('absent')
        plug(editor, raw(socd=3))
        editor.presence_changed('absent')
        self.assertEqual(plug(editor, raw(socd=3)), 'ask')

    def test_edits_equal_to_the_defaults_survive_a_controller_without_a_setup(self):
        for other, sync in ((EMPTY, False), (ODD, False)):
            editor = connected(raw(socd=1), socd=0)
            editor.presence_changed('absent')
            plug(editor, other)
            self.assertEqual((editor.pending, editor.undecided, editor.view().sync), (True, True, sync))
            editor.presence_changed('absent')
            self.assertEqual(plug(editor, raw(socd=1)), 'ask')
            self.assertEqual(editor.socd, 0)

    def test_kept_edits_use_the_new_controllers_unexplained_bytes(self):
        editor = connected(raw(), socd=1)
        editor.presence_changed('absent')
        plug(editor, raw(socd=3, light_settings=b'\1\2'))
        editor.keep()
        self.assertEqual(editor.target(), raw(socd=1, light_settings=b'\1\2'))


class Writing(unittest.TestCase):
    def test_changed_controller(self):
        error = ControllerChanged('changed', raw(socd=3))
        editor = connected(raw(), socd=1)
        editor.job_started('syncing')
        self.assertEqual(editor.job_failed(error), 'ask')
        editor = connected(raw())
        editor.job_started('syncing')  # Factory Setting
        self.assertEqual(editor.job_failed(error), 'ok')
        self.assertEqual((editor.socd, editor.view().status), (3, 'Write failed, please try again!'))

    def test_unverified_save_is_settled_by_the_next_read(self):
        for data, status in ((raw(socd=1), 'Connected · Profile off'), (raw(), 'Unsaved changes: 1')):
            editor = failed(connected(raw(), socd=1), 'syncing', Unverified('x'))
            self.assertEqual(plug(editor, data), 'ok')
            self.assertEqual(editor.view().status, status)

    def test_untested_code_can_be_replaced(self):
        editor = connected(raw())
        editor.load(decode(raw(code=8, light_settings=b'\1\2')))
        self.assertEqual(editor.untested, ['LSB'])
        editor.edit(mapping={'LSB': 'A'})
        self.assertTrue(editor.view().sync)
        self.assertEqual(decode(editor.target()).light_settings, b'\x3f\x04')


if __name__ == '__main__':
    unittest.main()

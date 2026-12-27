"""What the window edits and shows, without Qt or I/O.

The window reports events to an Editor and displays its view(). Two rules matter most:
unsaved edits never disappear unasked, and nothing is synced to a setup the user has
not been told about.
"""
from dataclasses import dataclass, replace

from record import EMPTY, Record, Unrecognised, decode, seal, untested
from session import ControllerChanged, NotSaved, Unverified
from settings import COLOUR_KEYS


@dataclass(frozen=True)
class View:
    status: str
    actions: tuple = ()
    factory: bool = False
    sync: bool = False
    editable: bool = True
    connect_page: bool = False


def _settings(record):
    return record.mapping, record.colours, record.socd


class Editor:
    def __init__(self):
        self.presence = 'absent'  # absent, several, starting, no_permission, unbound, ready
        self.busy = None          # reading, syncing
        self.raw = None           # the last record read
        self.pending = False      # there are unsaved edits
        self.undecided = False    # "Keep my changes / Load from controller" needs an answer
        self.offline = False
        self.problem = None       # read_failed, not_saved, unverified
        self.detail = ''
        self.input_lost = False
        self.synced = False
        self._take_over()

    # What the controller holds

    @property
    def recognised(self):
        try:
            decode(self.raw or EMPTY)
        except Unrecognised:
            return False
        return True

    @property
    def configured(self):
        """The decoded raw record, or None if it is empty, unrecognised or missing."""
        return decode(self.raw) if self.raw and self.recognised else None

    @property
    def empty(self):
        return self.raw is not None and self.recognised and self.configured is None

    @property
    def base(self):
        return self.configured or Record()

    # What is being edited

    @property
    def record(self):
        """The edited setup. Derived, so that bytes nobody can edit always follow `base`."""
        return replace(self.base, mapping=dict(self.mapping), colours=list(self.colours), socd=self.socd)

    @property
    def changes(self):
        """How many settings differ from `base`. For display only: see `pending`."""
        base = self.base
        return (sum(base.mapping[name] != target for name, target in self.mapping.items())
                + sum(a != b for a, b in zip(base.colours, self.colours)) + (base.socd != self.socd))

    @property
    def untested(self):
        return untested(self.target(), self.raw or EMPTY)

    def target(self):
        return seal(self.record.encode())

    def _take_over(self, record=None):
        record = record or self.base
        self.mapping, self.colours, self.socd = dict(record.mapping), list(record.colours), record.socd

    # Edits

    def edit(self, mapping=(), colours=(), socd=None):
        """Change some settings: mapping by button name, colours by key name, SOCD by mode number."""
        self.mapping |= dict(mapping)
        for key, colour in dict(colours).items():
            self.colours[COLOUR_KEYS.index(key)] = tuple(colour)
        if socd is not None:
            self.socd = socd
        self._edited()

    def load(self, record):
        self._take_over(record)
        self._edited()

    def _edited(self):
        self.pending = self.changes > 0
        self._new_action()

    def _new_action(self):
        self.synced = False
        if self.problem == 'not_saved':
            self.problem = None

    def edit_offline(self):
        self.offline = True

    def sync_shown(self):
        self.synced = False

    # The controller

    def presence_changed(self, status):
        if status == 'absent' != self.presence:
            self.offline = self.pending
            self.input_lost = False
            if not self.pending:
                self.raw = None
                self._take_over()
        self.presence = status

    def job_started(self, kind):
        self.busy = kind
        self._new_action()

    def read_done(self, raw):
        """Return 'ask' if the user has to choose between their edits and the controller's setup."""
        before = self.raw is not None and not self.recognised, self.configured
        self.raw, self.busy, self.problem, self.offline = raw, None, None, False
        now = self.configured
        if not self.pending:
            self._take_over()
            self.undecided = False
        elif now and _settings(now) == _settings(self.record):
            self.pending = self.undecided = False
        elif not self.recognised:
            self.undecided = True
        elif self.undecided or before[0] or not self._same(before[1], now):
            self.undecided = True
            return 'ask'
        return 'ok'

    @staticmethod
    def _same(a, b):
        return a is b is None or bool(a and b) and _settings(a) == _settings(b)

    def keep(self):
        self.undecided = False

    def reload(self):
        self._take_over()
        self.pending = self.undecided = False

    def write_done(self, stored):
        self.raw, self.busy, self.problem, self.synced = stored, None, None, True
        self.reload()

    def job_failed(self, error):
        """Record what a failed job means. Return 'ask' as read_done() does."""
        reading, had_edits = self.busy == 'reading', self.pending
        self.busy = None
        if isinstance(error, ControllerChanged):
            answer = self.read_done(error.current)
            if not had_edits:
                self.problem = 'not_saved'
                self.detail = "The controller's setup had changed. Nothing was written."
            return answer
        if isinstance(error, Unverified):
            self.problem = 'unverified'
        elif isinstance(error, NotSaved) or not reading:
            self.problem = 'not_saved'
        else:
            self.problem = 'read_failed'
        self.detail = str(error) or type(error).__name__
        return None

    # What to show

    def view(self):
        editable = self.presence == 'absent' or self.recognised
        # Blocking states come first: both buttons are off in all of them.
        if self.busy == 'syncing':
            return View('Syncing… do not unplug', editable=False)
        if self.busy == 'reading' or self.presence == 'starting':
            return View('Reading… controller input pauses briefly', editable=False)
        if self.presence == 'several':
            return View('Connect only one controller', editable=editable)
        if self.presence == 'absent':
            if self.pending:
                return View('Controller disconnected. Changes kept.' if self.raw else
                            'No controller connected. Changes kept.')
            if self.offline:
                return View('No controller connected')
            return View('Connect 8BitDo Arcade Controller via USB', connect_page=True)
        if self.presence == 'no_permission':
            return View('No permission to use the controller', ('Help', 'Retry'), editable=editable)
        if self.presence == 'unbound' or self.input_lost:
            return View('Controller input did not return. Replug the controller.', editable=editable)
        if self.problem == 'read_failed':
            return View('Read failed, please try again!', ('Details', 'Refresh'), editable=editable)
        if self.problem == 'unverified':
            return View('Sync result unknown', ('Details', 'Refresh'), editable=editable)
        if self.raw is None:  # connected, and the first read is about to start
            return View('Reading… controller input pauses briefly', editable=False)

        untested_buttons = self.untested
        factory = not self.empty and (not self.undecided or not self.recognised)
        sync = (self.recognised and not self.undecided and not untested_buttons
                and (self.pending or self.empty))
        actions = ()
        if self.problem == 'not_saved':
            status = 'Write failed, please try again!'
            actions = ('Details',) if self.recognised else ('Details', 'Export', 'Refresh')
        elif not self.recognised:
            status = 'The controller holds a setup this app does not recognise'
            actions = ('Export', 'Refresh')
        elif untested_buttons:
            count = len(untested_buttons)
            status = (f'{count} mappings are' if count > 1 else '1 mapping is') + ' not tested on this controller'
        elif self.synced:
            status = 'Sync Complete'
        elif self.pending:
            status = f'Unsaved changes: {self.changes}' if self.changes else 'Unsaved changes'
        elif self.empty:
            status, actions = 'Empty profile · defaults shown', ('Refresh',)
        else:
            status, actions = f'Connected · Profile {"on" if self.raw[2] == 1 else "off"}', ('Refresh',)
        return View(status, actions, factory, sync, editable)

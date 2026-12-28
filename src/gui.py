"""The main window: tabs, bottom bar, connect page, and the jobs that use the controller.

A job runs on a worker thread and never touches widgets. It opens the controller, does
one thing and closes it again, because games get no input in the meantime.
"""
import threading
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QPainter, QPalette, QShortcut
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

import assets
import drawings
import theme
from record import EMPTY, Unrecognised, decode
from session import ControllerChanged, guarded_write

TABS = (('Mapping', 'mapping'), ('Light', 'light'), ('SOCD', 'Socd'), ('Profiles', 'platform'))
PROFILES = 3
SETTLE = 3  # seconds a new controller gets for xpad and its permission to appear


class TabButton(theme.FlatButton):
    def __init__(self, text, icon, parent):
        super().__init__(text, parent, font_size=theme.TAB_FONT_SIZE)
        self.icon = icon
        self.setCheckable(True)
        self.setFixedSize(theme.TAB_WIDTH, theme.TAB_BAR_HEIGHT)

    def nextCheckState(self):
        pass  # the window decides which tab is active

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        colour = QColor(theme.ACCENT if self.isChecked() else theme.TEXT)
        width, height = theme.TAB_ICON_SIZE
        ratio = self.devicePixelRatioF()
        image = theme.scaled_pixmap(f'XboxWired/tabBar/{self.icon}_{"Selection" if self.isChecked() else "Normal"}.png',
                                    width, height, ratio)
        p.drawPixmap(QPointF((width - image.width() / ratio) / 2, (height - image.height() / ratio) / 2), image)
        text = QRectF(0, height, width, 24)
        p.setFont(theme.font(theme.TAB_FONT_SIZE))
        p.setPen(colour)
        p.drawText(text, Qt.AlignmentFlag.AlignCenter, self.text())
        if self.isChecked():
            p.fillRect(0, self.height() - 3, self.width(), 1, colour)
        if self.hasFocus():
            p.setPen(QColor(theme.WHITE))
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))


class StatusLabel(QLabel):
    """One line that is cut with an ellipsis when space runs out."""

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setPen(QColor(theme.TEXT))
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)


class UsbPicture(QWidget):
    """A cable with three arrows that fade in and out."""
    WIDTH, HEIGHT = 42, 275

    def __init__(self, parent):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMaximumHeight(self.HEIGHT)
        self.fade = QVariantAnimation(self, duration=1200, loopCount=-1, startValue=1.0, endValue=1.0)
        self.fade.setKeyValueAt(0.5, 0.0)
        self.fade.valueChanged.connect(self.update)

    def sizeHint(self):
        return QSize(self.WIDTH, self.HEIGHT)

    def showEvent(self, event):
        self.fade.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.fade.stop()
        super().hideEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        scale = min(1, self.height() / self.HEIGHT)
        p.translate((self.width() - self.WIDTH * scale) / 2, self.height() - self.HEIGHT * scale)
        p.scale(scale, scale)
        ratio = self.devicePixelRatioF()

        def draw(name, x, y, width, height):
            image = theme.scaled_pixmap(name, width * scale, height * scale, ratio)
            p.drawPixmap(QRectF(x, y, width, height), image, QRectF(image.rect()))
        draw('Home/Home_USB.png', 0, 66, 42, 209)
        p.setOpacity(self.fade.currentValue())
        for i in (1, 2, 3):
            draw(f'Home/Home_USB{i}.png', 5.5, 17 * (i - 1), 31, 17)


class ConnectPage(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.title = QLabel(self, alignment=Qt.AlignmentFlag.AlignCenter, wordWrap=True)
        self.offline = theme.FlatButton('Edit offline', self, font_size=16, min_size=(140, 40))
        self.artwork = theme.FlatButton('Artwork…', self, font_size=16, min_size=(140, 40))
        buttons = QHBoxLayout(spacing=14, alignment=Qt.AlignmentFlag.AlignCenter)
        buttons.addWidget(self.offline)
        buttons.addWidget(self.artwork)
        layout = QVBoxLayout(self, spacing=20)
        layout.setContentsMargins(24, 24, 24, 18)
        layout.addStretch(1)
        layout.addWidget(self.title)
        layout.addLayout(buttons)
        layout.addStretch(1)
        layout.addWidget(UsbPicture(self), 4)

    def refresh(self, editor, view):
        self.title.setFont(theme.font(22))
        self.title.setStyleSheet(f'color: {theme.TEXT}')
        self.title.setText(view.status)
        self.update()


class Window(QWidget):
    _job_done = Signal(object, bool)

    def __init__(self, editor, device, store, pages, export):
        super().__init__()
        self.editor, self.device, self.store, self.pages, self.export = editor, device, store, pages, export
        self._node = None         # the device path last seen
        self._read_node = None    # the path already read automatically
        self._raw_node = None     # the path editor.raw came from
        self._job_node = None
        self._waiting = None      # since when the controller has been present but not usable
        self._prompted = False    # the profile-off prompt has been shown
        self._close_after_job = self._discard = False
        self._close_question = None

        self.setWindowTitle('8BitDo Arcade Controller for Xbox')
        self.resize(*theme.WINDOW_SIZE)
        self.setMinimumSize(*theme.WINDOW_MIN)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(theme.BG))
        self.setPalette(palette)
        self.setAutoFillBackground(True)
        self._build()
        self._job_done.connect(self._finish_job, Qt.ConnectionType.QueuedConnection)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setFocus()  # no outline on the first tab until the keyboard is used
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self.check)
        self._synced_timer = QTimer(self, interval=3000, singleShot=True)
        self._synced_timer.timeout.connect(self._sync_shown)
        self.show_tab(0)

    def _build(self):
        self.tabs = [TabButton(text, icon, self) for text, icon in TABS]
        bar = QHBoxLayout(spacing=theme.TAB_SPACING, alignment=Qt.AlignmentFlag.AlignCenter)
        for i, tab in enumerate(self.tabs):
            tab.clicked.connect(lambda _=False, i=i: self.show_tab(i))
            QShortcut(QKeySequence(f'Ctrl+{i + 1}'), self, lambda i=i: self._overlays() or self.show_tab(i))
            bar.addWidget(tab)
        for key, action in (('Ctrl+S', self.sync), ('F5', self.read)):
            shortcut = QShortcut(QKeySequence(key), self, lambda action=action: self._overlays() or action())
            shortcut.setAutoRepeat(False)  # a held key must not start another job

        self.unofficial = QLabel('Unofficial', self)
        self.unofficial.setToolTip('Not made or endorsed by 8BitDo or Microsoft')
        self.unofficial.setStyleSheet(f'color: {theme.DISABLED_TEXT}')

        self.connect_page = ConnectPage(self)
        self.connect_page.offline.clicked.connect(self._edit_offline)
        self.connect_page.artwork.clicked.connect(self.ask_artwork)
        self.stack = QStackedWidget(self)
        for page in (*self.pages, self.connect_page):
            self.stack.addWidget(page)
        for page in self.pages:
            page.changed.connect(self.refresh)
        self.pages[PROFILES].artwork_requested.connect(self.ask_artwork)

        self.bottom = bottom = QWidget(self)
        self.status = StatusLabel(bottom)  # placed by _arrange_bottom()
        run = {'Help': self._help, 'Retry': self._retry, 'Refresh': self.read, 'Details': self._details,
               'Export': lambda: self.export(self, self.editor.raw)}
        self.actions = {}
        for name in ('Help', 'Retry', 'Details', 'Export', 'Refresh'):
            button = theme.FlatButton(name, self, font_size=16, min_size=(64, 45))
            button.setFixedWidth(72)
            button.clicked.connect(run[name])
            self.actions[name] = button
        self.factory_button = theme.FlatButton('Factory Setting', self)
        self.factory_button.clicked.connect(self.ask_factory)
        self.sync_button = theme.FlatButton('Sync to Controller', self)
        self.sync_button.clicked.connect(self.sync)
        bottom.setFixedHeight(theme.BOTTOM_BAR_HEIGHT)
        row = QHBoxLayout(bottom, spacing=10)
        row.setContentsMargins(50, 0, 35, theme.BOTTOM_BAR_HEIGHT - theme.BOTTOM_BUTTON_SIZE[1])
        row.addStretch(1)
        for button in self.actions.values():
            row.addWidget(button)
        row.addWidget(self.factory_button)
        row.addSpacing(6)
        row.addWidget(self.sync_button)

        layout = QVBoxLayout(self, spacing=0)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self.stack, 1)
        layout.addWidget(bottom)

    def start(self):
        """Look for the controller and keep watching."""
        self.check()
        self._timer.start()

    # Display

    def show_tab(self, index):
        self.tab = index
        self.refresh()

    def refresh(self):
        view = self.editor.view()
        connect = view.connect_page and self.tab != PROFILES
        self.stack.setCurrentWidget(self.connect_page if connect else self.pages[self.tab])
        for i, tab in enumerate(self.tabs):
            tab.setChecked(i == self.tab)
        for page in (*self.pages, self.connect_page):
            page.refresh(self.editor, view)
        self.status.setFont(theme.font(18))
        self.status.setText('' if connect else view.status)
        self.status.setToolTip(self.status.text())
        for name, button in self.actions.items():
            button.setVisible(name in view.actions)
        self.factory_button.setEnabled(view.factory)
        self.sync_button.setEnabled(view.sync)
        self.unofficial.setFont(theme.font(14))
        self._arrange_bottom()

    def _arrange_bottom(self):
        """Put the status beside the buttons, or on its own line below them if it does not fit there."""
        actions = 82 * sum(not button.isHidden() for button in self.actions.values())
        room = self.width() - 85  # between the bar's margins
        width = min(theme.BOTTOM_BUTTON_SIZE[0], (room - 26 - actions) // 2)
        for button in (self.factory_button, self.sync_button):
            button.setFixedWidth(width)
        beside = room - 26 - actions - 2 * width
        height = theme.BOTTOM_BUTTON_SIZE[1]
        if self.status.fontMetrics().horizontalAdvance(self.status.text()) <= beside:
            self.status.setGeometry(50, 0, beside, height)
        else:
            self.status.setGeometry(50, height, room, self.bottom.height() - height)
        self.unofficial.adjustSize()
        self.unofficial.move(self.width() - self.unofficial.width() - 16, 12)

    def resizeEvent(self, event):
        self._arrange_bottom()
        super().resizeEvent(event)

    def _overlays(self):
        return [o for o in self.findChildren(theme.Overlay) if not o.dismissed]

    def _dismiss_cards(self):
        """Close everything that asks about a controller or setup that may be gone."""
        for overlay in self._overlays():
            if not overlay.keep:
                overlay.dismiss()

    # Watching for the controller

    def check(self):
        """Look at /sys once. Never opens the device, except to read a new controller."""
        if self.editor.busy:
            return
        status, node = self.device.find()
        before = self.editor.presence
        if status == 'absent' or node and self._node and node != self._node:
            self._read_node = self._waiting = None
            if before != 'absent':
                self._dismiss_cards()
                self.editor.presence_changed('absent')
        elif status == 'several' != before:
            self._dismiss_cards()
            self._read_node = None  # read again afterwards, which also repeats a dismissed question
        self._node = node or self._node
        if status in ('unbound', 'no_permission'):
            self._waiting = self._waiting or time.monotonic()
            if time.monotonic() - self._waiting < SETTLE:
                status = 'starting'
        else:
            self._waiting = None
        self.editor.presence_changed(status)
        if status == 'ready' and node != self._read_node:
            self._read_node = node
            self.read()
        elif status != before:
            self.refresh()

    def _retry(self):
        self.check()
        if not self.editor.busy:
            self.read()

    # Jobs

    def read(self):
        editor = self.editor
        if editor.busy or editor.presence != 'ready' or editor.input_lost:
            return

        def work(session):
            raw = session.read()
            try:
                decode(raw)
            except Unrecognised:
                self.store.backup(raw)
            return raw
        self._dismiss_cards()
        self._start_job('reading', work, self._node)

    def sync(self):
        if self.editor.view().sync:
            self._write(self.editor.target(), self.editor.raw, self._raw_node)

    def ask_factory(self):
        editor, raw, node = self.editor, self.editor.raw, self._raw_node
        text = 'This erases the profile saved on the controller. A backup is saved first.'
        if not editor.recognised:
            text += ' This app cannot restore it later.'
        if editor.pending:
            text += ' Your unsaved changes will be discarded.'

        def done(answer):
            if answer == 'Yes' and (editor.raw, self._raw_node) == (raw, node) and editor.view().factory:
                self._write(EMPTY, raw, node)
        theme.ask(self, 'Factory Reset the Controller', text, ('Yes', 'No'), on_done=done, default='No')

    def _write(self, target, expected, node):
        self._start_job('syncing', lambda session: guarded_write(
            session, target, expected, self.store.backup, True), node)
        self._writing_setup = target != EMPTY

    def _start_job(self, kind, work, node):
        def run():
            try:
                with self.device.controller(lambda line: None, node) as session:
                    result = work(session)
            except Exception as error:
                result = error
            self._job_done.emit(result, self.device.input_returned())
        self._job_node = node
        self.editor.job_started(kind)
        self.refresh()
        threading.Thread(target=run).start()

    def _finish_job(self, result, input_returned):
        editor, kind, answer = self.editor, self.editor.busy, None
        failed = isinstance(result, Exception)
        if failed:
            answer = editor.job_failed(result)
        elif kind == 'reading':
            answer = editor.read_done(result)
        else:
            editor.write_done(result)
            self._synced_timer.start()
        if not failed or isinstance(result, ControllerChanged):
            self._raw_node = self._job_node
        if not input_returned:
            editor.input_lost = True
            self._waiting = time.monotonic() - SETTLE
        self.check()
        self.refresh()
        if self._close_after_job:
            self._close_after_job = False
            self.setEnabled(True)
            if not failed and not editor.pending and not editor.input_lost:
                self.close()
                return
            if editor.pending and answer != 'ask':
                self.close()  # asks about the unsaved changes
        if editor.busy or editor.presence != 'ready':
            return
        if answer == 'ask':
            self._ask_keep_or_load()
        elif kind == 'syncing' and not failed and self._writing_setup and result[2] != 1 and not self._prompted:
            self._prompted = True
            self._profile_prompt()

    def _sync_shown(self):
        self.editor.sync_shown()
        self.refresh()

    # Questions and cards

    def _ask_keep_or_load(self):
        def done(answer):
            if answer == 'keep':
                self.editor.keep()
            else:
                self.editor.reload()
            self.refresh()
        theme.ask(self, 'The controller holds a different setup',
                  'You have unsaved changes. What do you want to continue with?',
                  (('keep', 'Keep my changes'), ('load', 'Load from controller')),
                  cancelable=False, on_done=done)

    def _profile_prompt(self):
        overlay = theme.Overlay(self)
        room = QSize(610, 464).boundedTo(self.size() - QSize(80, 170))
        ratio = self.devicePixelRatioF()
        image = theme.pixmap('XboxWired/statusBar/Hitbox_Tisp.png')
        if image:
            # The top seventh only holds the original's own sentence; the card's text replaces it.
            image = image.copy(0, image.height() // 7, image.width(), image.height() * 6 // 7)
            image = image.scaled(room * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            image.setDevicePixelRatio(ratio)
        else:
            image = theme.scaled_pixmap(drawings.PROMPT, room.width(), room.height(), ratio)
        picture = QLabel()
        picture.setPixmap(image)
        self._fill_card(overlay, picture, 'Press the profile button to turn the profile on', ('OK', overlay.cancel))

    def _fill_card(self, overlay, picture, text, *buttons, selectable=False):
        card = QFrame(overlay)
        card.setObjectName('card')
        card.setStyleSheet(f'#card {{ background: {theme.CARD_BG} }}')
        layout = QVBoxLayout(card, spacing=18)
        layout.setContentsMargins(24, 24, 24, 24)
        label = QLabel(text, card, wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        label.setFont(theme.font(16))
        label.setStyleSheet(f'color: {theme.TEXT}')
        if selectable:
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setMinimumWidth(min(620, self.width() - 100))
        else:
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(label)
        if picture:
            layout.addWidget(picture, 0, Qt.AlignmentFlag.AlignCenter)
        row = QHBoxLayout(spacing=14, alignment=Qt.AlignmentFlag.AlignCenter)
        for name, action in buttons:
            button = theme.FlatButton(name, card, font_size=16, min_size=(130, 40))
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)
        overlay.set_card(card)
        overlay.open()

    def _help(self):
        overlay = theme.Overlay(self)
        overlay.keep = True
        text = self.device.PERMISSION_HELP
        self._fill_card(overlay, None, text, ('Copy', lambda: QGuiApplication.clipboard().setText(text)),
                        ('Close', overlay.cancel), selectable=True)

    def _details(self):
        text = self.editor.detail
        theme.ask(self, 'Details', text if len(text) < 600 else text[:600] + '…', ('Close',)).keep = True

    def _edit_offline(self):
        self.editor.edit_offline()
        self.refresh()

    def ask_artwork(self):
        def done(answer):
            if answer == 'choose':
                self._import_artwork()
        theme.ask(self, 'Artwork', "This app has its own pictures. To use the original ones and their font instead, choose "
                  "your own copy of Ultimate Software X (.appxbundle or .appx).",
                  (('choose', 'Choose file…'), ('skip', 'Cancel')), on_done=done).keep = True

    def _import_artwork(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Choose the Ultimate Software X package', '',
                                              'App packages (*.appxbundle *.appx)')
        if not path:
            return
        try:
            assets.import_package(path)
        except (OSError, ValueError) as error:
            theme.ask(self, 'The artwork could not be imported', str(error), ('Close',)).keep = True
            return
        theme.reload()
        self.refresh()
        self.update()

    # Closing

    def closeEvent(self, event):
        if self.editor.busy:
            self._close_after_job = True
            self.setEnabled(False)
            event.ignore()
        elif self.editor.pending and not self._discard:
            event.ignore()
            if not self._close_question or self._close_question.dismissed:
                self._close_question = theme.ask(
                    self, 'Close without syncing?', 'Your unsaved changes will be lost.',
                    (('close', 'Discard changes'), ('stay', 'Go back')), on_done=self._close_answered,
                    default='stay')
        else:
            self._timer.stop()
            event.accept()

    def _close_answered(self, answer):
        if answer == 'close':
            self._discard = True
            self.close()

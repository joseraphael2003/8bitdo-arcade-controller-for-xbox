"""Shared colours, dimensions, font/pixmap cache, and base widgets."""
from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import assets
import drawings

# Colours (RGB / hex)
BG = '#171717'
TEXT = '#BBBBBB'
ACCENT = '#80D5FF'
WHITE = '#FFFFFF'
BUTTON_FILL = '#505050'
BUTTON_HOVER = '#616161'
BUTTON_PRESSED = '#404040'
BUTTON_DISABLED_FILL = '#2D2D2D'
DISABLED_TEXT = '#747474'
LEADER_COLOR = '#747474'
CARD_BG = '#232323'
DIVIDER = '#404040'
ROW_SELECTED = '#296785'
ROW_BG = '#232323'
DIM_COLOR = QColor(0, 0, 0, 153)        # black at 60%
PICKER_BG = QColor(0, 0, 0, 204)        # black at 80%
HOVER_TINT = QColor(128, 213, 255, 102) # #80D5FF at 40%
ROW_BG_IDLE = QColor(35, 35, 35, 153)   # #232323 at 60%
ROW_BG_HOVER = QColor(35, 35, 35, 255)

SWATCHES = (
    '#FA0000', '#FB4D00', '#0000FA',
    '#F000FF', '#00FFE4', '#FD0B67',
    '#874CE8', '#00FF00', '#FF9C00',
)

# Sizes (pixels at the 1080x780 design size)
WINDOW_SIZE = (1080, 780)
WINDOW_MIN = (640, 480)
TAB_BAR_HEIGHT = 89
BOTTOM_BAR_HEIGHT = 95
TAB_WIDTH = 88
TAB_SPACING = 20
TAB_ICON_SIZE = (88, 55)
TAB_FONT_SIZE = 16
BOTTOM_BUTTON_SIZE = (191, 45)
BOTTOM_BUTTON_FONT_SIZE = 20

MAPPING_PAGE_SIZE = (1080, 564)
MAPPING_PHOTO_BOX = (552, 463)
MAPPING_ICON_SIZE = 36
LEADER_WIDTH = 2
LEADER_GAP = 5

PICKER_SIZE = (468, 326)
PICKER_MARGIN = 30
PICKER_TILE_SIZE = 56
PICKER_TILE_GAP = 14
PICKER_NULL_WIDTH = 126

LIGHT_PAGE_SIZE = (1080, 585)
LIGHT_PHOTO_BOX = (600, 439)
LIGHT_PHOTO_OFFSET_Y = -10
LIGHT_RING_WIDTH = 2

COLOUR_CARD_WIDTH = 328
COLOUR_CARD_HEIGHT = 432
COLOUR_SWATCH_SIZE = 40
COLOUR_SWATCH_ORIGIN = (84, 114)
COLOUR_SWATCH_STEP = 60

SOCD_PAGE_SIZE = (1080, 585)
ROW_WIDTH = 868
ROW_HEIGHT = 60
ROW_RADIUS = 12
ROW_STEP = 72
ROW_FONT_SIZE = 20

_FONT = Path(__file__).resolve().parents[1] / 'fonts' / 'BarlowSemiCondensed-Medium.ttf'

_font_id = -1
_font_family = None
_pixmap_cache = {}
_scaled_pixmap_cache = {}


def load_font():
    """Load the imported artwork's font, else the bundled one, else use the system font."""
    global _font_id, _font_family
    if _font_family is not None:
        return _font_family

    for ttf in (assets.path('GT.ttf'), _FONT):
        loaded_id = QFontDatabase.addApplicationFont(str(ttf)) if ttf.is_file() else -1
        if loaded_id < 0:
            continue
        families = QFontDatabase.applicationFontFamilies(loaded_id)
        if families:
            _font_id = loaded_id
            _font_family = families[0]
            return _font_family
        QFontDatabase.removeApplicationFont(loaded_id)

    app = QApplication.instance()
    _font_family = app.font().family() if app is not None else QFont().family()
    return _font_family


def font(size, bold=False):
    f = QFont(load_font())
    f.setPixelSize(int(size))
    f.setBold(bold)
    return f


def pixmap(name):
    """Return the cached imported picture at a path under assets/, or None."""
    if name in _pixmap_cache:
        return _pixmap_cache[name]
    file_path = assets.path(name)
    pm = QPixmap(str(file_path)) if Path(file_path).is_file() else QPixmap()
    result = pm if not pm.isNull() else None
    _pixmap_cache[name] = result
    return result


def scaled_pixmap(name, width, height, dpr=1.0):
    """Return the imported picture, or our own drawing of it, sized for physical pixels.

    None if there is neither. Only the latest size is cached.
    """
    pw = max(1, int(round(width * dpr)))
    ph = max(1, int(round(height * dpr)))
    size, cached = _scaled_pixmap_cache.get(name, (None, None))
    if size == (pw, ph, dpr):
        return cached
    pm = pixmap(name)
    if pm is None:
        scaled = drawings.render(name, pw, ph, font)
        if scaled is None:
            return None
    else:
        scaled = pm.scaled(pw, ph, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
    scaled.setDevicePixelRatio(dpr)
    _scaled_pixmap_cache[name] = (pw, ph, dpr), scaled
    return scaled


def reload():
    """Clear cached artwork and reload the application font after an import."""
    global _font_id, _font_family
    _pixmap_cache.clear()
    _scaled_pixmap_cache.clear()
    if _font_id >= 0:
        QFontDatabase.removeApplicationFont(_font_id)
        _font_id = -1
    _font_family = None
    return load_font()


class ActionButton(QAbstractButton):
    """Base button with hover tracking, cursor toggling and non-repeating Return/Enter."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hovered = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def setEnabled(self, enabled):
        super().setEnabled(enabled)
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat() and self.isEnabled():
                self.click()
            event.accept()
            return
        super().keyPressEvent(event)


class FlatButton(ActionButton):
    """Flat rectangular button matching the original's states and keyboard feel."""

    def __init__(self, text='', parent=None, *, font_size=BOTTOM_BUTTON_FONT_SIZE,
                 fill=BUTTON_FILL, text_color=WHITE, min_size=None):
        super().__init__(parent)
        self._font_size = font_size
        self._fill = QColor(fill)
        self._text_color = QColor(text_color)
        self.setText(text)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        if min_size is not None:
            self.setMinimumSize(*min_size)
        else:
            self.setMinimumHeight(BOTTOM_BUTTON_SIZE[1])

    def sizeHint(self):
        fm = QFontMetrics(font(self._font_size))
        w = max(88, fm.horizontalAdvance(self.text()) + 32)
        h = max(36, BOTTOM_BUTTON_SIZE[1])
        return QSize(w, h)

    def minimumSizeHint(self):
        return QSize(60, 32)

    def _fit_font(self, max_width):
        size = self._font_size
        f = font(size)
        while size > 8 and QFontMetrics(f).horizontalAdvance(self.text()) > max_width:
            size -= 1
            f.setPixelSize(size)
        return f

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())

        if not self.isEnabled():
            bg = QColor(BUTTON_DISABLED_FILL)
            fg = QColor(DISABLED_TEXT)
        elif self.isDown():
            bg = self._fill.darker(118)
            fg = self._text_color
        elif self._hovered:
            bg = self._fill.lighter(118)
            fg = self._text_color
        else:
            bg = self._fill
            fg = self._text_color

        p.fillRect(rect, bg)

        if self.hasFocus() and self.isEnabled():
            p.setPen(QPen(QColor(WHITE), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(rect.adjusted(1, 1, -1, -1))

        text = self.text()
        if text:
            p.setFont(self._fit_font(max(8, self.width() - 16)))
            p.setPen(fg)
            p.drawText(rect.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignCenter, text)
        p.end()


class Overlay(QWidget):
    """Dimmed modal layer with a centred card inside its parent window."""

    def __init__(self, parent, *, cancelable=True, on_cancel=None):
        super().__init__(parent)
        self._cancelable = cancelable
        self._on_cancel = on_cancel
        self._closed = False
        self.keep = False
        self._previous_focus = parent.focusWidget() if parent is not None else None
        self._card = None
        self._nested_dialogs = []

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        outer = QVBoxLayout(self)
        margin = 12 if (parent is not None and parent.height() < 520) else 24
        outer.setContentsMargins(margin, margin, margin, margin)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._outer = outer

        if parent is not None:
            self.setGeometry(parent.rect())
            parent.installEventFilter(self)

    @property
    def dismissed(self):
        return self._closed

    @property
    def card(self):
        return self._card

    def set_card(self, widget):
        if self._card is not None:
            self._outer.removeWidget(self._card)
            self._card.setParent(None)
        self._card = widget
        self._outer.addWidget(widget, 0, Qt.AlignmentFlag.AlignCenter)

    def open(self, initial_focus=None):
        self.show()
        self.raise_()
        target = initial_focus if (initial_focus is not None and initial_focus.isEnabled()) else self._first_focusable()
        if target is not None:
            target.setFocus(Qt.FocusReason.PopupFocusReason)
        else:
            self.setFocus(Qt.FocusReason.PopupFocusReason)

    def guard(self, callback):
        """Wrap a callback so it is ignored after dismiss() or close."""
        def wrapped(*args, **kwargs):
            if self._closed:
                return None
            return callback(*args, **kwargs)
        return wrapped

    def finish(self, callback=None, *args, **kwargs):
        """Close the overlay and invoke callback once if still active."""
        if self._closed:
            return
        self._close_internal()
        if callback is not None:
            callback(*args, **kwargs)

    def cancel(self):
        """Close the overlay via user cancel (Esc or outside click)."""
        if self._closed or not self._cancelable:
            return
        cb = self._on_cancel
        self._close_internal()
        if cb is not None:
            cb()

    def dismiss(self):
        """Close the overlay without calling any callback."""
        if self._closed:
            return
        self._close_internal()

    def track_dialog(self, dialog):
        """Close a nested dialog automatically when this overlay closes."""
        self._nested_dialogs.append(dialog)

    def _close_internal(self):
        self._closed = True
        for dlg in self._nested_dialogs:
            try:
                dlg.close()
            except RuntimeError:
                pass
        self._nested_dialogs.clear()
        parent = self.parentWidget()
        if parent is not None:
            parent.removeEventFilter(self)
        self.hide()
        prev = self._previous_focus
        self._previous_focus = None
        if prev is not None:
            try:
                if prev.isVisible() and prev.isEnabled():
                    prev.setFocus(Qt.FocusReason.OtherFocusReason)
            except RuntimeError:
                pass
        self.deleteLater()

    def _focusables(self):
        if self._card is None:
            return []
        result = []
        for child in self._card.findChildren(QWidget):
            if (child.isVisibleTo(self) and child.isEnabled()
                    and child.focusPolicy() & Qt.FocusPolicy.TabFocus):
                result.append(child)
        return result

    def _first_focusable(self):
        items = self._focusables()
        return items[0] if items else None

    def focusNextPrevChild(self, next_child):
        items = self._focusables()
        if not items:
            return False
        current = self.focusWidget()
        if current in items:
            idx = items.index(current)
            target = items[(idx + (1 if next_child else -1)) % len(items)]
        else:
            target = items[0] if next_child else items[-1]
        target.setFocus(
            Qt.FocusReason.TabFocusReason if next_child else Qt.FocusReason.BacktabFocusReason
        )
        return True

    def eventFilter(self, obj, event):
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.setGeometry(obj.rect())
            margin = 12 if obj.height() < 520 else 24
            self._outer.setContentsMargins(margin, margin, margin, margin)
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event):
        if self._card is not None and self._card.geometry().contains(event.position().toPoint()):
            event.accept()
            return
        if self._cancelable:
            self.cancel()
        event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            if self._cancelable:
                self.cancel()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.focusNextPrevChild(event.key() == Qt.Key.Key_Tab)
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), DIM_COLOR)
        p.end()


def ask(parent, title, text, buttons, *, cancelable=True, on_done=None, default=None):
    """Show a centred modal question card and pass the chosen button key to on_done."""
    overlay = Overlay(
        parent,
        cancelable=cancelable,
        on_cancel=(lambda: on_done(None)) if (cancelable and on_done is not None) else None,
    )

    card = QFrame(overlay)
    card.setObjectName('overlayCard')
    card.setStyleSheet(
        f'QFrame#overlayCard {{ background-color: {CARD_BG}; }}'
    )
    card.setMinimumWidth(360)
    card.setMaximumWidth(520)

    layout = QVBoxLayout(card)
    layout.setContentsMargins(32, 28, 32, 28)
    layout.setSpacing(18)

    if title:
        title_label = QLabel(title, card)
        title_label.setFont(font(20))
        title_label.setStyleSheet(f'color: {WHITE}; background: transparent;')
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setWordWrap(True)
        layout.addWidget(title_label)

    if text:
        body_label = QLabel(text, card)
        body_label.setFont(font(16))
        body_label.setStyleSheet(f'color: {TEXT}; background: transparent;')
        body_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body_label.setWordWrap(True)
        layout.addWidget(body_label)

    btn_row = QHBoxLayout()
    btn_row.setSpacing(14)
    btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
    focus_btn = None
    for item in buttons:
        key, label = item if isinstance(item, tuple) else (item, item)
        btn = FlatButton(label, card, font_size=16)
        btn.setMinimumSize(130, 40)
        btn.clicked.connect(lambda _=False, k=key: overlay.finish(on_done, k))
        btn_row.addWidget(btn)
        if default is not None and key == default:
            focus_btn = btn
    layout.addLayout(btn_row)

    overlay.set_card(card)
    overlay.open(focus_btn)
    return overlay

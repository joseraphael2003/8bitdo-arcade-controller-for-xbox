"""Mapping and Light pages rendered over the leverless controller photo."""
import re

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from settings import COLOUR_KEYS
import theme

_PHOTO_ASSET = 'XboxWired/mapping/Mapping_bg_81jb.png'

# Extra mapping codes documented in docs/PROTOCOL.md (untested on hardware).
_EXTRA_CODES = {
    0x1: ('Menu', 'Menu'),
    0x8: ('View', 'View'),
    0x8000000: ('Swap', 'Swap'),
    0x10000000: ('LS_Up', 'LS Up'),
    0x20000000: ('LS_Down', 'LS Down'),
    0x80000: ('LS_Left', 'LS Left'),
    0x100000: ('LS_Right', 'LS Right'),
    0x8000001: ('RS_Up', 'RS Up'),
    0x8000002: ('RS_Down', 'RS Down'),
    0x8000004: ('RS_Left', 'RS Left'),
    0x8000008: ('RS_Right', 'RS Right'),
}

# Fallback pill shapes (cx, cy, w, h, rotation_deg) for the 4 non-lit keys without artwork.
_FALLBACK_EXTRA_KEYS = (
    (475, 167, 46, 28, 12),   # P1
    (522, 180, 46, 28, -12),  # LSB
    (488, 370, 28, 48, 15),   # P2
    (590, 340, 46, 28, -28),  # RSB
)

_PICKER_ORDER = (
    'A', 'B', 'X', 'Y', 'LB', 'LT',
    'LSB', 'RB', 'RT', 'RSB', 'View', 'Menu',
    'Up', 'Down', 'Left', 'Right', 'Null',
)
_PICKER_DISABLED = frozenset({'View', 'Menu'})

# (side, polyline points) relative to the 1080x564 Mapping page area.
_LEADER_LINES = (
    ('P1', 'above', ((475, 167), (475, 89))),
    ('LSB', 'above', ((522, 180), (522, 89))),
    ('X', 'above', ((569, 213), (569, 89))),
    ('Y', 'above', ((618, 175), (618, 89))),
    ('Down', 'left', ((430, 226), (363, 159), (220, 159))),
    ('Left', 'left', ((370, 226), (350, 206), (220, 206))),
    ('Right', 'left', ((480, 253), (220, 253))),
    ('A', 'left', ((530, 300), (220, 300))),
    ('P2', 'below', ((488, 370), (488, 460))),
    ('Up', 'below', ((535, 390), (535, 460))),
    ('RSB', 'below', ((590, 340), (590, 460))),
    ('B', 'below', ((617, 290), (637, 310), (637, 460))),
    ('RB', 'right', ((700, 193), (750, 143), (839, 143))),
    ('LB', 'right', ((760, 200), (839, 200))),
    ('LT', 'right', ((760, 257), (839, 257))),
    ('RT', 'right', ((700, 264), (750, 314), (839, 314))),
)

# Top-left (x, y) and diameter relative to the 1080x585 Light page area.
_LIGHT_KEYS = {
    'Left': (352, 196, 55),
    'Down': (419, 196, 55),
    'Right': (477, 232, 55),
    'Up': (506, 340, 65),
    'X': (538, 202, 55),
    'A': (533, 270, 55),
    'Y': (596, 167, 55),
    'B': (598, 235, 55),
    'RB': (664, 167, 55),
    'RT': (663, 235, 55),
    'LB': (728, 169, 55),
    'LT': (728, 237, 55),
}

_HEX_RE = re.compile(r'^#?([0-9a-fA-F]{6})$')
_SHORT_TEXT = {
    'Up': '↑', 'Down': '↓', 'Left': '←', 'Right': '→',
    'Null': 'N', 'View': 'V', 'Menu': 'M',
}


def _target_info(target):
    """Return (icon_name_or_None, display_label, is_untested) for a mapping value."""
    if target is None:
        return 'Null', 'Null', False
    if isinstance(target, int):
        if target in _EXTRA_CODES:
            icon, label = _EXTRA_CODES[target]
            return icon, label, True
        return None, hex(target), True
    return target, target, False


def _draw_label_text(painter, rect, text, color, pixel_size):
    size = max(8, int(pixel_size))
    f = theme.font(size)
    while size > 7 and QFontMetrics(f).horizontalAdvance(text) > rect.width() - 4:
        size -= 1
        f.setPixelSize(size)
    painter.setFont(f)
    painter.setPen(QColor(color))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


def _draw_controller_outline(painter, rect):
    """Fallback controller body drawn when 8BitDo artwork has not been imported."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    body = rect.adjusted(rect.width() * 0.04, rect.height() * 0.08,
                         -rect.width() * 0.04, -rect.height() * 0.08)
    painter.setPen(QPen(QColor(theme.LEADER_COLOR), 2))
    painter.setBrush(QColor('#1E1E1E'))
    painter.drawRoundedRect(body, 14, 14)

    # Top bezel line
    bezel_y = body.top() + body.height() * 0.14
    painter.setPen(QPen(QColor('#353535'), 1))
    painter.drawLine(QPointF(body.left() + 8, bezel_y), QPointF(body.right() - 8, bezel_y))
    painter.restore()


class _PhotoPage(QWidget):
    """Base widget that scales design coordinates uniformly over the controller photo."""

    changed = Signal()

    def __init__(self, editor, design_size, photo_box, photo_offset_y=0, parent=None):
        super().__init__(parent)
        self._editor = editor
        self._editable = True
        self._design_w, self._design_h = design_size
        self._photo_w, self._photo_h = photo_box
        self._photo_offset_y = photo_offset_y
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def _transform(self):
        scale = min(1.0, self.width() / self._design_w, self.height() / self._design_h)
        ox = (self.width() - self._design_w * scale) / 2
        oy = (self.height() - self._design_h * scale) / 2
        return scale, ox, oy

    def _photo_rect(self):
        scale, ox, oy = self._transform()
        x = ox + (self._design_w - self._photo_w) / 2 * scale
        y = oy + ((self._design_h - self._photo_h) / 2 + self._photo_offset_y) * scale
        return QRectF(x, y, self._photo_w * scale, self._photo_h * scale)

    def _paint_photo(self, painter):
        rect = self._photo_rect()
        dpr = painter.device().devicePixelRatioF() if painter.device() is not None else 1.0
        pm = theme.scaled_pixmap(_PHOTO_ASSET, rect.width(), rect.height(), dpr)
        if pm is not None:
            logical_w = pm.width() / dpr
            logical_h = pm.height() / dpr
            dst = QRectF(
                rect.left() + (rect.width() - logical_w) / 2,
                rect.top() + (rect.height() - logical_h) / 2,
                logical_w,
                logical_h,
            )
            painter.drawPixmap(dst.topLeft(), pm)
        else:
            _draw_controller_outline(painter, rect)

    def refresh(self, editor, view):
        self._editor = editor
        self._editable = bool(view.editable)
        self._layout_controls()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_controls()

    def _layout_controls(self):
        pass


class _PhotoCheckBox(QCheckBox):
    """QCheckBox with a high-contrast indicator, white focus outline and crisp tick."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setFont(theme.font(16))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        box_size = 18
        y = (self.height() - box_size) / 2
        box = QRectF(2, y, box_size, box_size)

        if self.isChecked():
            p.setBrush(QColor(theme.ROW_SELECTED))
            p.setPen(QPen(QColor(theme.WHITE if self.hasFocus() else theme.ACCENT), 2))
        else:
            p.setBrush(QColor('#141414'))
            p.setPen(QPen(QColor(theme.WHITE if self.hasFocus() else theme.TEXT), 2))
        p.drawRoundedRect(box, 3, 3)

        if self.isChecked():
            p.setPen(QPen(QColor(theme.WHITE), 2.2, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline(QPolygonF([
                QPointF(box.left() + 4, box.top() + 9.5),
                QPointF(box.left() + 7.5, box.top() + 13),
                QPointF(box.left() + 14, box.top() + 5.5),
            ]))

        p.setFont(self.font())
        p.setPen(QColor('#DDDDDD'))
        p.drawText(QRectF(box.right() + 10, 0, self.width() - box.right() - 12, self.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())
        p.end()


class _MappingLabelButton(theme.FlatButton):
    def __init__(self, button_name, parent=None):
        super().__init__('', parent, font_size=14, min_size=(18, 18))
        self.button_name = button_name
        self._target = None

    def set_target(self, target):
        self._target = target
        _, label, untested = _target_info(target)
        if target is None:
            self.setAccessibleName(f'{self.button_name} button, unassigned')
            self.setToolTip(f'{self.button_name} → Unassigned')
        elif untested:
            self.setAccessibleName(f'{self.button_name} button, mapped to {label} (untested)')
            self.setToolTip(f'{self.button_name} → {label} (not tested on this controller; kept unless replaced)')
        else:
            self.setAccessibleName(f'{self.button_name} button, mapped to {label}')
            self.setToolTip(f'{self.button_name} → {label}')
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(self.rect())

        icon_name, label, untested = _target_info(self._target)
        dpr = p.device().devicePixelRatioF() if p.device() is not None else 1.0
        asset = f'XboxWired/mapping/mapping_{icon_name}.png' if icon_name else None
        pm = theme.scaled_pixmap(asset, rect.width(), rect.height(), dpr) if asset else None

        if self._hovered and self.isEnabled():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.HOVER_TINT)
            p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)

        if pm is not None:
            p.setOpacity(1.0 if self.isEnabled() else 0.45)
            lw, lh = pm.width() / dpr, pm.height() / dpr
            p.drawPixmap(QPointF((rect.width() - lw) / 2, (rect.height() - lh) / 2), pm)
            p.setOpacity(1.0)
        else:
            bg = QColor('#3B3120') if untested else QColor(theme.CARD_BG)
            fg = QColor('#F5C451') if untested else (
                QColor(theme.WHITE) if self.isEnabled() else QColor(theme.DISABLED_TEXT)
            )
            p.setPen(QPen(QColor(theme.LEADER_COLOR), 1))
            p.setBrush(bg)
            p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
            short = _SHORT_TEXT.get(label, label)
            _draw_label_text(p, rect.adjusted(2, 2, -2, -2), short, fg, rect.height() * 0.44)

        if self.hasFocus() and self.isEnabled():
            p.setPen(QPen(QColor(theme.WHITE), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
        p.end()


class _PickerTile(theme.FlatButton):
    def __init__(self, target_name, selected=False, parent=None):
        super().__init__('', parent, font_size=18, min_size=(40, 40))
        self.target_name = target_name
        self._selected = selected
        self.setAccessibleName(f'Target {target_name}')
        if target_name in _PICKER_DISABLED:
            self.setEnabled(False)
            self.setToolTip('Not tested on this controller yet')

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(self.rect())

        dpr = p.device().devicePixelRatioF() if p.device() is not None else 1.0
        asset = f'XboxWired/mapping/settingMapping/settingMapping_{self.target_name}.png'
        pm = theme.scaled_pixmap(asset, rect.width(), rect.height(), dpr)

        if self._selected:
            p.fillRect(rect, QColor(theme.ROW_SELECTED))
        elif self._hovered and self.isEnabled():
            p.fillRect(rect, QColor(theme.BUTTON_HOVER))
        elif pm is None:
            p.fillRect(rect, QColor('#1D1D1D'))

        if pm is not None:
            p.setOpacity(1.0 if self.isEnabled() else 0.35)
            lw, lh = pm.width() / dpr, pm.height() / dpr
            p.drawPixmap(QPointF((rect.width() - lw) / 2, (rect.height() - lh) / 2), pm)
            p.setOpacity(1.0)
        else:
            fg = theme.WHITE if self.isEnabled() else theme.DISABLED_TEXT
            label = self.target_name
            if label in ('Up', 'Down', 'Left', 'Right'):
                label = _SHORT_TEXT[label]
            _draw_label_text(p, rect.adjusted(3, 0, -3, 0), label, fg, 16)

        if self.hasFocus() and self.isEnabled():
            p.setPen(QPen(QColor(theme.WHITE), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(rect.adjusted(1, 1, -1, -1))
        elif self._selected:
            p.setPen(QPen(QColor(theme.ACCENT), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(rect.adjusted(1, 1, -1, -1))
        p.end()


class MappingPage(_PhotoPage):
    def __init__(self, editor, parent=None):
        super().__init__(editor, theme.MAPPING_PAGE_SIZE, theme.MAPPING_PHOTO_BOX, 0, parent)
        self._buttons = {}
        for name, _side, _pts in _LEADER_LINES:
            btn = _MappingLabelButton(name, self)
            btn.clicked.connect(lambda _=False, n=name: self.open_picker(n))
            self._buttons[name] = btn
        self._sync_labels()
        self._layout_controls()

    def _sync_labels(self):
        mapping = self._editor.record.mapping
        for name, btn in self._buttons.items():
            btn.set_target(mapping[name])
            btn.setEnabled(self._editable)

    def refresh(self, editor, view):
        self._editor = editor
        self._editable = bool(view.editable)
        self._sync_labels()
        self._layout_controls()
        self.update()

    def _layout_controls(self):
        scale, ox, oy = self._transform()
        icon = theme.MAPPING_ICON_SIZE * scale
        gap = theme.LEADER_GAP * scale
        size = max(24, int(round(icon)))
        for name, side, pts in _LEADER_LINES:
            ax, ay = pts[-1]
            wx, wy = ox + ax * scale, oy + ay * scale
            if side == 'left':
                x, y = wx - gap - size, wy - size / 2
            elif side == 'right':
                x, y = wx + gap, wy - size / 2
            elif side == 'above':
                x, y = wx - size / 2, wy - gap - size
            else:
                x, y = wx - size / 2, wy + gap
            self._buttons[name].setGeometry(int(round(x)), int(round(y)), size, size)

    def open_picker(self, button_name):
        if not self._editable:
            return None
        host = self.window()
        overlay = theme.Overlay(host, cancelable=True)
        overlay.keep = False

        card = QFrame(overlay)
        card.setObjectName('pickerCard')
        card.setStyleSheet('QFrame#pickerCard { background-color: rgba(0, 0, 0, 204); }')
        pw, ph = theme.PICKER_SIZE
        card.setFixedSize(pw, ph)

        margin = theme.PICKER_MARGIN
        tile = theme.PICKER_TILE_SIZE
        gap = theme.PICKER_TILE_GAP
        current = self._editor.record.mapping[button_name]
        cx = cy = 0
        focus_tile = None
        for target_name in _PICKER_ORDER:
            w = theme.PICKER_NULL_WIDTH if target_name == 'Null' else tile
            if cx + w > pw - 2 * margin:
                cx = 0
                cy += tile + gap
            selected = (current is None and target_name == 'Null') or (current == target_name)
            btn = _PickerTile(target_name, selected=selected, parent=card)
            btn.setGeometry(margin + cx, margin + cy, w, tile)
            value = None if target_name == 'Null' else target_name
            btn.clicked.connect(
                overlay.guard(lambda _=False, v=value: self._apply_target(overlay, button_name, v))
            )
            if selected and btn.isEnabled():
                focus_tile = btn
            cx += w + gap

        overlay.set_card(card)
        overlay.open(focus_tile)
        return overlay

    def _apply_target(self, overlay, button_name, value):
        if overlay.dismissed or not self._editable:
            return
        self._editor.edit(mapping={button_name: value})
        overlay.finish()
        self.changed.emit()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._paint_photo(p)

        scale, ox, oy = self._transform()
        if theme.pixmap(_PHOTO_ASSET) is None:
            # Map the Light key circles into the Mapping photo box so lines land on keys.
            lw, lh = theme.LIGHT_PHOTO_BOX
            l_dx, l_dy = theme.LIGHT_PAGE_SIZE
            l_px = (l_dx - lw) / 2
            l_py = (l_dy - lh) / 2 + theme.LIGHT_PHOTO_OFFSET_Y
            m_rect = self._photo_rect()
            sx = m_rect.width() / lw
            sy = m_rect.height() / lh
            p.setPen(QPen(QColor('#3A3A3A'), 1))
            p.setBrush(QColor('#242424'))
            for _k, (lx, ly, d) in _LIGHT_KEYS.items():
                mx = m_rect.left() + (lx - l_px) * sx
                my = m_rect.top() + (ly - l_py) * sy
                p.drawEllipse(QRectF(mx, my, d * sx, d * sy))
            for cx, cy, pw, ph, angle in _FALLBACK_EXTRA_KEYS:
                p.save()
                p.translate(ox + cx * scale, oy + cy * scale)
                p.rotate(angle)
                p.drawRoundedRect(QRectF(-pw * scale / 2, -ph * scale / 2, pw * scale, ph * scale),
                                  12 * scale, 12 * scale)
                p.restore()

        pen = QPen(QColor(theme.LEADER_COLOR), max(1.0, theme.LEADER_WIDTH * scale))
        p.setPen(pen)
        for _name, _side, pts in _LEADER_LINES:
            poly = QPolygonF([QPointF(ox + x * scale, oy + y * scale) for x, y in pts])
            p.drawPolyline(poly)
        p.end()


class _LightKeyButton(theme.FlatButton):
    def __init__(self, key_name, parent=None):
        super().__init__('', parent, font_size=14, min_size=(20, 20))
        self.key_name = key_name
        self._rgb = (250, 0, 0)

    def set_colour(self, rgb):
        self._rgb = tuple(rgb)
        if self._rgb == (0, 0, 0):
            self.setAccessibleName(f'{self.key_name} key light, off')
            self.setToolTip(f'{self.key_name}: Off')
        else:
            hx = f'#{bytes(self._rgb).hex().upper()}'
            self.setAccessibleName(f'{self.key_name} key light, color {hx}')
            self.setToolTip(f'{self.key_name}: {hx}')
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        ring_rect = rect.adjusted(3, 3, -3, -3)

        if self._hovered and self.isEnabled():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.HOVER_TINT)
            p.drawEllipse(ring_rect)

        if theme.pixmap(_PHOTO_ASSET) is None:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor('#141414'))
            p.drawEllipse(ring_rect)
            small = rect.width() < 42
            inset = 3 if small else 6
            _draw_label_text(p, ring_rect.adjusted(inset, inset, -inset, -inset),
                             _SHORT_TEXT.get(self.key_name, self.key_name) if small else self.key_name,
                             theme.TEXT, rect.height() * (0.34 if small else 0.21))

        if self._rgb == (0, 0, 0):
            pen = QPen(QColor(theme.LEADER_COLOR), theme.LIGHT_RING_WIDTH, Qt.PenStyle.DashLine)
        else:
            pen = QPen(QColor(*self._rgb), theme.LIGHT_RING_WIDTH)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(ring_rect)

        if self.hasFocus() and self.isEnabled():
            p.setPen(QPen(QColor(theme.WHITE), 1.5))
            p.drawEllipse(rect.adjusted(0.75, 0.75, -0.75, -0.75))
        p.end()


class _SwatchButton(theme.FlatButton):
    def __init__(self, hex_colour, selected=False, is_off=False, parent=None):
        super().__init__('', parent, font_size=14, min_size=(32, 32))
        self.hex_colour = hex_colour
        self._selected = selected
        self._is_off = is_off
        self.setAccessibleName('Off' if is_off else f'Color {hex_colour}')

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(5, 5, -5, -5)

        if self._is_off:
            p.setBrush(QColor('#000000'))
            p.setPen(QPen(QColor(theme.WHITE if self._selected else theme.LEADER_COLOR),
                          3 if self._selected else 1.5))
            p.drawEllipse(rect)
            path = QPainterPath()
            path.addEllipse(rect)
            p.setClipPath(path)
            p.setPen(QPen(QColor(theme.TEXT), 2))
            p.drawLine(rect.bottomLeft(), rect.topRight())
        else:
            p.setBrush(QColor(self.hex_colour))
            p.setPen(QPen(QColor(theme.WHITE), 3) if self._selected else Qt.PenStyle.NoPen)
            p.drawEllipse(rect)

        if self.hasFocus():
            p.setClipping(False)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(theme.WHITE), 1.5))
            p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        p.end()


class LightPage(_PhotoPage):
    def __init__(self, editor, parent=None):
        super().__init__(
            editor,
            theme.LIGHT_PAGE_SIZE,
            theme.LIGHT_PHOTO_BOX,
            theme.LIGHT_PHOTO_OFFSET_Y,
            parent,
        )
        self._buttons = {}
        for key in _LIGHT_KEYS:
            btn = _LightKeyButton(key, self)
            btn.clicked.connect(lambda _=False, k=key: self.open_color_card(k))
            self._buttons[key] = btn
        self._sync_colours()
        self._layout_controls()

    def _sync_colours(self):
        colours = self._editor.record.colours
        for key, btn in self._buttons.items():
            idx = COLOUR_KEYS.index(key)
            btn.set_colour(colours[idx])
            btn.setEnabled(self._editable)

    def refresh(self, editor, view):
        self._editor = editor
        self._editable = bool(view.editable)
        self._sync_colours()
        self._layout_controls()
        self.update()

    def _layout_controls(self):
        scale, ox, oy = self._transform()
        pad = 2
        for key, (lx, ly, d) in _LIGHT_KEYS.items():
            size = max(20, int(round(d * scale)))
            self._buttons[key].setGeometry(
                int(round(ox + lx * scale)) - pad,
                int(round(oy + ly * scale)) - pad,
                size + 2 * pad,
                size + 2 * pad,
            )

    def open_color_card(self, key_name):
        if not self._editable:
            return None
        host = self.window()
        overlay = theme.Overlay(host, cancelable=True)
        overlay.keep = False

        card = QFrame(overlay)
        card.setObjectName('colorCard')
        card.setStyleSheet(f'QFrame#colorCard {{ background-color: {theme.CARD_BG}; }}')
        card.setFixedSize(theme.COLOUR_CARD_WIDTH, theme.COLOUR_CARD_HEIGHT)

        title = QLabel('Color', card)
        title.setFont(theme.font(20))
        title.setStyleSheet(f'color: {theme.WHITE}; background: transparent;')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setGeometry(0, 28, theme.COLOUR_CARD_WIDTH, 26)

        subtitle = QLabel(f'Select a color for the {key_name} Button', card)
        subtitle.setFont(theme.font(16))
        subtitle.setStyleSheet('color: #DDDDDD; background: transparent;')
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setGeometry(12, 66, theme.COLOUR_CARD_WIDTH - 24, 24)

        current_rgb = tuple(self._editor.record.colours[COLOUR_KEYS.index(key_name)])
        current_hex = f'#{bytes(current_rgb).hex().upper()}'

        apply_all_box = []

        def apply_rgb(rgb):
            if overlay.dismissed or not self._editable:
                return
            if apply_all_box and apply_all_box[0].isChecked():
                update = {k: rgb for k in COLOUR_KEYS}
            else:
                update = {key_name: rgb}
            self._editor.edit(colours=update)
            overlay.finish()
            self.changed.emit()

        sw_size = theme.COLOUR_SWATCH_SIZE
        sw_x0, sw_y0 = theme.COLOUR_SWATCH_ORIGIN
        sw_step = theme.COLOUR_SWATCH_STEP
        focus_widget = None
        for i, hx in enumerate(theme.SWATCHES):
            rgb = tuple(bytes.fromhex(hx[1:]))
            sw = _SwatchButton(hx, selected=(rgb == current_rgb), parent=card)
            sw.setGeometry(sw_x0 + sw_step * (i % 3) - 5, sw_y0 + sw_step * (i // 3) - 5,
                           sw_size + 10, sw_size + 10)
            sw.clicked.connect(overlay.guard(lambda _=False, c=rgb: apply_rgb(c)))
            if rgb == current_rgb:
                focus_widget = sw

        divider = QFrame(card)
        divider.setStyleSheet(f'background-color: {theme.DIVIDER};')
        divider.setGeometry(24, 298, theme.COLOUR_CARD_WIDTH - 48, 1)

        controls = QWidget(card)
        controls.setGeometry(24, 314, theme.COLOUR_CARD_WIDTH - 48, 50)
        row = QHBoxLayout(controls)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        off_btn = _SwatchButton('#000000', selected=(current_rgb == (0, 0, 0)), is_off=True, parent=controls)
        off_btn.setFixedSize(46, 46)
        off_btn.clicked.connect(overlay.guard(lambda: apply_rgb((0, 0, 0))))
        row.addWidget(off_btn)

        off_label = QLabel('Off', controls)
        off_label.setFont(theme.font(15))
        off_label.setStyleSheet(f'color: {theme.TEXT}; background: transparent;')
        off_label.setMinimumWidth(28)
        row.addWidget(off_label)

        hex_edit = QLineEdit(current_hex, controls)
        hex_edit.setFont(theme.font(15))
        hex_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hex_edit.setFixedSize(92, 36)
        hex_edit.setAccessibleName('Hex color code')
        hex_edit.setStyleSheet(
            f'QLineEdit {{ background: #141414; color: {theme.WHITE}; border: 1px solid {theme.LEADER_COLOR}; }}'
            f'QLineEdit:focus {{ border: 2px solid {theme.WHITE}; }}'
        )

        def submit_hex():
            if overlay.dismissed:
                return
            match = _HEX_RE.match(hex_edit.text().strip())
            if not match:
                hex_edit.setStyleSheet(
                    f'QLineEdit {{ background: #141414; color: {theme.WHITE}; border: 2px solid #FA4444; }}'
                )
                return
            apply_rgb(tuple(bytes.fromhex(match.group(1))))

        hex_edit.returnPressed.connect(overlay.guard(submit_hex))
        row.addWidget(hex_edit)

        pick_btn = theme.FlatButton('Pick…', controls, font_size=15, min_size=(68, 36))
        pick_btn.setFixedSize(72, 36)

        def open_dialog():
            dlg = QColorDialog(QColor(*current_rgb), overlay)
            dlg.setWindowTitle(f'Select a color for {key_name}')
            overlay.track_dialog(dlg)
            dlg.colorSelected.connect(
                overlay.guard(lambda qc: apply_rgb((qc.red(), qc.green(), qc.blue())) if qc.isValid() else None)
            )
            dlg.open()

        pick_btn.clicked.connect(overlay.guard(open_dialog))
        row.addWidget(pick_btn)

        # Created last so Tab order matches the visual layout top to bottom.
        apply_all = _PhotoCheckBox('Apply to all keys', card)
        apply_all.setChecked(False)
        apply_all.setGeometry(24, 378, theme.COLOUR_CARD_WIDTH - 48, 28)
        apply_all_box.append(apply_all)

        overlay.set_card(card)
        overlay.open(focus_widget or off_btn)
        return overlay

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._paint_photo(p)
        p.end()

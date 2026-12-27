"""SOCD and Profiles pages using shared rounded row styling and scrolling."""
from datetime import datetime
from pathlib import Path
import re

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from record import Record, decode
from settings import SOCD_MODES
import theme

_BACKUP_NS_RE = re.compile(r'record-(\d+)\.bin$')

_SOCD_ROWS = (
    (0, 'Default', 'Null', 'Null', 'N', 'N',
     'Up + Down sends neither. Left + Right sends neither.'),
    (1, 'Absolute Up Priority', 'Up', 'Null', '↑', 'N',
     'Up + Down sends Up. Left + Right sends neither.'),
    (2, 'Last Input Priority', 'Down', 'Right', '↓', '→',
     'While holding opposite directions, the key pressed last wins on both axes. '
     'The original icon suggests fixed directions.'),
    (3, 'First Input Priority', 'Up', 'Left', '↑', '←',
     'While holding opposite directions, the key pressed first wins on both axes. '
     'The original icon suggests fixed directions.'),
)


def _paint_row_surface(painter, rect, selected=False, hovered=False, focused=False):
    path = QPainterPath()
    path.addRoundedRect(rect.adjusted(1, 1, -1, -1), theme.ROW_RADIUS, theme.ROW_RADIUS)
    if selected:
        bg = QColor(theme.ROW_SELECTED)
    elif hovered:
        bg = theme.ROW_BG_HOVER
    else:
        bg = theme.ROW_BG_IDLE
    painter.fillPath(path, bg)
    if hovered or focused:
        painter.setPen(QPen(QColor(theme.WHITE), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


def _settings_key(rec):
    return (tuple(sorted(rec.mapping.items())), tuple(rec.colours), rec.socd)


def _same_settings(data, current_key):
    try:
        rec = decode(data)
    except ValueError:
        return False
    return rec is not None and _settings_key(rec) == current_key


def _make_scroll_area(parent):
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setStyleSheet(
        f'QScrollArea {{ background: {theme.BG}; border: none; }}'
        f'QScrollArea > QWidget > QWidget {{ background: {theme.BG}; }}'
        f'QScrollBar:vertical {{ background: transparent; width: 6px; margin: 4px 0px 4px 0px; }}'
        f'QScrollBar::handle:vertical {{ background: #4A4A4A; min-height: 28px; border-radius: 3px; }}'
        f'QScrollBar::handle:vertical:hover {{ background: #6A6A6A; }}'
        f'QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; width: 0px; }}'
        f'QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}'
    )
    return scroll


def _format_mapping_target(target):
    if target is None:
        return 'Null'
    if isinstance(target, int):
        return hex(target)
    return target


def _summarize(data):
    """Return a short one-line summary listing changed mappings and SOCD name."""
    rec = decode(data)
    if rec is None:
        return 'Empty profile'
    defaults = Record().mapping
    changed = [
        f'{btn} = {_format_mapping_target(target)}'
        for btn, target in rec.mapping.items()
        if target != defaults[btn]
    ]
    socd_name = _SOCD_ROWS[rec.socd][1] if 0 <= rec.socd < len(_SOCD_ROWS) else SOCD_MODES[rec.socd]
    parts = []
    if changed:
        shown = changed[:4]
        if len(changed) > 4:
            shown.append(f'+{len(changed) - 4} more')
        parts.append(', '.join(shown))
    parts.append(f'SOCD {socd_name}')
    return ' · '.join(parts)


def _backup_label(path):
    match = _BACKUP_NS_RE.search(path.name)
    if match:
        try:
            dt = datetime.fromtimestamp(int(match.group(1)) / 1_000_000_000)
            return dt.strftime('%Y-%m-%d %H:%M:%S')
        except (OSError, OverflowError, ValueError):
            pass
    return path.stem


def _show_error(parent, title, message, *, keep=True):
    ov = theme.ask(parent, title, message, [('ok', 'OK')], cancelable=True)
    ov.keep = keep
    return ov


def export(parent, raw, name='profile'):
    """Open a save dialog proposing `<name>.bin` and write the 128 bytes unchanged."""
    default_name = f'{name}.bin' if not str(name).lower().endswith('.bin') else str(name)
    dest, _ = QFileDialog.getSaveFileName(
        parent,
        'Export profile',
        default_name,
        'Profile files (*.bin);;All files (*)',
    )
    if not dest:
        return None
    try:
        Path(dest).write_bytes(bytes(raw))
    except OSError as exc:
        _show_error(parent, 'Export failed', str(exc), keep=True)
        return None
    return Path(dest)


class _ElidedLabel(QLabel):
    """Single-line label that elides with an ellipsis before forcing horizontal scroll."""

    def __init__(self, text='', parent=None, *, pixel_size=14, color=theme.TEXT):
        super().__init__(parent)
        self._full_text = text
        self._pixel_size = pixel_size
        self.setFont(theme.font(pixel_size))
        self.setStyleSheet(f'color: {color}; background: transparent;')
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setToolTip(text)

    def setText(self, text):
        self._full_text = text
        self.setToolTip(text)
        self._update_elide()

    def refresh_font(self):
        self.setFont(theme.font(self._pixel_size))
        self._update_elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_elide()

    def _update_elide(self):
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self._full_text, Qt.TextElideMode.ElideRight, max(20, self.width()))
        super().setText(elided)


class _PillButton(theme.FlatButton):
    """Compact rounded button used for Load, Export and Delete inside profile rows."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent, font_size=14, fill='#1A1A1A', text_color=theme.WHITE, min_size=(70, 32))
        self.setFixedSize(78, 32)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 15, 15)

        if not self.isEnabled():
            bg = QColor('#262626')
            fg = QColor(theme.DISABLED_TEXT)
            border = QColor('#3C3C3C')
        elif self.isDown():
            bg = QColor('#303030')
            fg = QColor(theme.WHITE)
            border = QColor(theme.WHITE)
        elif self._hovered:
            bg = QColor('#2C2C2C')
            fg = QColor(theme.WHITE)
            border = QColor(theme.WHITE)
        else:
            bg = QColor('#171717')
            fg = QColor(theme.WHITE)
            border = QColor('#4A4A4A')

        p.fillPath(path, bg)
        p.setPen(QPen(border, 2 if (self.hasFocus() and self.isEnabled()) else 1))
        p.drawPath(path)

        p.setFont(self._fit_font(max(8, self.width() - 12)))
        p.setPen(fg)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class _SocdRowButton(theme.ActionButton):
    def __init__(self, mode, title, up_icon, lr_icon, up_glyph, lr_glyph, tooltip, parent=None):
        super().__init__(parent)
        self.mode = mode
        self._title = title
        self._up_icon = up_icon
        self._lr_icon = lr_icon
        self._up_glyph = up_glyph
        self._lr_glyph = lr_glyph
        self._selected = False

        self.setFixedHeight(theme.ROW_HEIGHT)
        self.setMaximumWidth(theme.ROW_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(tooltip)
        self.setAccessibleName(f'{title} SOCD mode. {tooltip}')

    def set_selected(self, selected):
        self._selected = selected
        self.update()

    def _draw_icon(self, painter, asset, cx, cy, w, h, fallback_text, opacity=1.0):
        dpr = painter.device().devicePixelRatioF() if painter.device() is not None else 1.0
        pm = theme.scaled_pixmap(f'XboxWired/socd/{asset}.png', w, h, dpr)
        if pm is not None:
            lw, lh = pm.width() / dpr, pm.height() / dpr
            painter.setOpacity(opacity)
            painter.drawPixmap(QRectF(cx - lw / 2, cy - lh / 2, lw, lh).topLeft(), pm)
            painter.setOpacity(1.0)
        else:
            painter.setOpacity(opacity)
            painter.setPen(QColor(theme.WHITE if self._selected else theme.TEXT))
            painter.setFont(theme.font(16, bold=len(fallback_text) <= 2))
            painter.drawText(QRectF(cx - w / 2, cy - h / 2, w, h), Qt.AlignmentFlag.AlignCenter, fallback_text)
            painter.setOpacity(1.0)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(self.rect())
        hovered = self._hovered and self.isEnabled()
        focused = self.hasFocus() and self.isEnabled()
        _paint_row_surface(p, rect, selected=self._selected, hovered=hovered, focused=focused)

        active = self._selected or hovered or focused
        state = 'Selection' if self._selected else 'Normal'
        cy = rect.height() / 2
        compact = rect.width() < 760
        scale = min(1.0, rect.width() / theme.ROW_WIDTH)

        title_w = (rect.width() * 0.40) if compact else 360
        p.setFont(theme.font(17 if compact else theme.ROW_FONT_SIZE))
        if not self.isEnabled():
            title_color = QColor(theme.DISABLED_TEXT)
        elif active:
            title_color = QColor(theme.WHITE)
        else:
            title_color = QColor('#C2C2C2')
        p.setPen(title_color)
        p.drawText(QRectF(20, 0, title_w, rect.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._title)

        icon_opacity = 1.0 if (active and self.isEnabled()) else (0.45 if not self.isEnabled() else 0.65)
        center = rect.width() / 2
        for dx, asset, w, h, fb in (
            (0, 'Up_Down', 105, 25, '↑ + ↓ ='),
            (100, f'{self._up_icon}_{state}', 36, 36, self._up_glyph),
            (250, 'Left_Right', 105, 25, '← + → ='),
            (350, f'{self._lr_icon}_{state}', 36, 36, self._lr_glyph),
        ):
            self._draw_icon(p, asset, center + dx * scale, cy, w * scale, h * scale, fb, icon_opacity)
        p.end()


class SocdPage(QWidget):
    changed = Signal()

    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self._editor = editor
        self._editable = True
        self._rows = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = _make_scroll_area(self)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 10, 24, 10)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        for mode, title, up_icon, lr_icon, up_glyph, lr_glyph, tip in _SOCD_ROWS:
            btn = _SocdRowButton(mode, title, up_icon, lr_icon, up_glyph, lr_glyph, tip, container)
            btn.clicked.connect(lambda _=False, m=mode: self._select(m))
            layout.addWidget(btn)
            self._rows[mode] = btn

        layout.addStretch(1)
        scroll.setWidget(container)
        outer.addWidget(scroll)
        self._sync()

    def _select(self, mode):
        if not self._editable:
            return
        self._editor.edit(socd=mode)
        self._sync()
        self.changed.emit()

    def _sync(self):
        current = self._editor.record.socd
        for mode, btn in self._rows.items():
            btn.set_selected(mode == current)
            btn.setEnabled(self._editable)

    def refresh(self, editor, view):
        self._editor = editor
        self._editable = bool(view.editable)
        self._sync()


class _SubTabButton(theme.ActionButton):
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setText(text)
        self._active = False
        self.setFixedHeight(36)

    def set_active(self, active):
        self._active = active
        self.update()

    def sizeHint(self):
        fm = QFontMetrics(theme.font(17))
        return QSize(fm.horizontalAdvance(self.text()) + 14, 36)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(theme.font(17))
        fg = theme.ACCENT if self._active else (theme.WHITE if self._hovered else theme.TEXT)
        p.setPen(QColor(fg))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())
        if self._active:
            p.fillRect(QRectF(0, self.height() - 2, self.width(), 2), QColor(theme.ACCENT))
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.WHITE), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        p.end()


class _ProfileRow(QFrame):
    def __init__(self, row_key, title, summary, *, selected=False, editable=True,
                 on_load=None, on_export=None, on_delete=None, parent=None):
        super().__init__(parent)
        self.row_key = row_key
        self._selected = selected
        self._hovered = False
        self.setFixedHeight(theme.ROW_HEIGHT)
        self.setMaximumWidth(theme.ROW_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

        row = QHBoxLayout(self)
        row.setContentsMargins(20, 8, 16, 8)
        row.setSpacing(10)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        self._title_lbl = _ElidedLabel(title, self, pixel_size=18, color=theme.WHITE)
        summary_color = '#E6F2F8' if selected else theme.TEXT
        self._summary_lbl = _ElidedLabel(summary, self, pixel_size=13, color=summary_color)
        text_col.addWidget(self._title_lbl)
        text_col.addWidget(self._summary_lbl)
        row.addLayout(text_col, 1)

        self.load_btn = _PillButton('Load', self)
        self.load_btn.setEnabled(editable)
        self.load_btn.setAccessibleName(f'Load {title}')
        self.load_btn.clicked.connect(on_load)
        row.addWidget(self.load_btn)

        self.export_btn = _PillButton('Export', self)
        self.export_btn.setAccessibleName(f'Export {title}')
        self.export_btn.clicked.connect(on_export)
        row.addWidget(self.export_btn)

        self.delete_btn = None
        if on_delete is not None:
            self.delete_btn = _PillButton('Delete', self)
            self.delete_btn.setAccessibleName(f'Delete {title}')
            self.delete_btn.clicked.connect(on_delete)
            row.addWidget(self.delete_btn)

    def button(self, role):
        return {'load': self.load_btn, 'export': self.export_btn, 'delete': self.delete_btn}.get(role)

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _paint_row_surface(p, QRectF(self.rect()), selected=self._selected, hovered=self._hovered)
        p.end()


class ProfilesPage(QWidget):
    changed = Signal()
    artwork_requested = Signal()

    def __init__(self, editor, store, parent=None):
        super().__init__(parent)
        self._editor = editor
        self._store = store
        self._editable = True
        self._saved_sig = None
        self._backups_sig = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 16, 32, 12)
        outer.setSpacing(14)
        outer.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        header = QWidget(self)
        header.setMaximumWidth(theme.ROW_WIDTH)
        header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hlay = QHBoxLayout(header)
        hlay.setContentsMargins(0, 0, 0, 0)
        hlay.setSpacing(12)

        self._saved_tab = _SubTabButton('Saved Profiles', header)
        self._backups_tab = _SubTabButton('Backups', header)
        self._saved_tab.clicked.connect(lambda: self._switch_tab(0))
        self._backups_tab.clicked.connect(lambda: self._switch_tab(1))
        hlay.addWidget(self._saved_tab)
        hlay.addWidget(self._backups_tab)
        hlay.addStretch(1)

        self._artwork_btn = _SubTabButton('Artwork…', header)
        self._artwork_btn.setFixedHeight(36)
        self._artwork_btn.clicked.connect(self.artwork_requested.emit)
        hlay.addWidget(self._artwork_btn)

        self._import_btn = theme.FlatButton('Import…', header, font_size=16, min_size=(92, 38))
        self._import_btn.setFixedHeight(38)
        self._import_btn.clicked.connect(self._on_import)
        hlay.addWidget(self._import_btn)

        self._save_btn = theme.FlatButton('Save Current…', header, font_size=16, min_size=(128, 38))
        self._save_btn.setFixedHeight(38)
        self._save_btn.clicked.connect(self._on_save_current)
        hlay.addWidget(self._save_btn)

        outer.addWidget(header)

        self._stack = QStackedWidget(self)
        self._stack.setMaximumWidth(theme.ROW_WIDTH)
        self._stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._saved_scroll = _make_scroll_area(self._stack)
        self._saved_body = QWidget()
        self._saved_layout = QVBoxLayout(self._saved_body)
        self._saved_layout.setContentsMargins(0, 4, 0, 8)
        self._saved_layout.setSpacing(theme.ROW_STEP - theme.ROW_HEIGHT)
        self._saved_scroll.setWidget(self._saved_body)

        self._backups_scroll = _make_scroll_area(self._stack)
        self._backups_body = QWidget()
        self._backups_layout = QVBoxLayout(self._backups_body)
        self._backups_layout.setContentsMargins(0, 4, 0, 8)
        self._backups_layout.setSpacing(theme.ROW_STEP - theme.ROW_HEIGHT)
        self._backups_scroll.setWidget(self._backups_body)

        self._stack.addWidget(self._saved_scroll)
        self._stack.addWidget(self._backups_scroll)
        outer.addWidget(self._stack, 1)

        self._switch_tab(0)
        self._rebuild()

    def _switch_tab(self, idx):
        self._stack.setCurrentIndex(idx)
        self._saved_tab.set_active(idx == 0)
        self._backups_tab.set_active(idx == 1)

    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _empty_label(self, text, parent):
        lbl = QLabel(text, parent)
        lbl.setFont(theme.font(16))
        lbl.setStyleSheet(f'color: {theme.TEXT}; background: transparent;')
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        lbl.setContentsMargins(20, 40, 20, 40)
        return lbl

    def _capture_focus(self, body):
        focused = self.window().focusWidget() if self.window() is not None else None
        rows = [w for w in body.findChildren(_ProfileRow) if w.parent() is body]
        for idx, row in enumerate(rows):
            for role in ('load', 'export', 'delete'):
                btn = row.button(role)
                if btn is not None and (btn.hasFocus() or btn is focused):
                    return row.row_key, role, idx
        return None

    def _restore_focus(self, body, saved_focus):
        if saved_focus is None:
            return
        row_key, role, idx = saved_focus
        rows = [w for w in body.findChildren(_ProfileRow) if w.parent() is body]
        target_row = next((r for r in rows if r.row_key == row_key), None)
        if target_row is None and rows:
            target_row = rows[min(idx, len(rows) - 1)]
        if target_row is None:
            return
        for candidate_role in (role, 'load', 'export', 'delete'):
            btn = target_row.button(candidate_role)
            if btn is not None and btn.isEnabled():
                btn.setFocus(Qt.FocusReason.OtherFocusReason)
                return

    def _rebuild(self, force=False):
        current_key = _settings_key(self._editor.record)
        font_family = theme.load_font()
        self._save_btn.setEnabled(self._editable)

        saved = self._store.profiles()
        saved_sig = (tuple((name, data) for name, _p, data in saved), current_key, self._editable, font_family)
        if force or saved_sig != self._saved_sig:
            self._saved_sig = saved_sig
            saved_scroll_pos = self._saved_scroll.verticalScrollBar().value()
            saved_focus = self._capture_focus(self._saved_body)
            self._clear_layout(self._saved_layout)
            if not saved:
                self._saved_layout.addWidget(
                    self._empty_label(
                        'No saved profiles yet. Click Save Current… or Import… to add one.',
                        self._saved_body,
                    )
                )
            else:
                for name, _path, data in saved:
                    row = _ProfileRow(
                        name,
                        name,
                        _summarize(data),
                        selected=_same_settings(data, current_key),
                        editable=self._editable,
                        on_load=lambda _=False, d=data, n=name: self._request_load(d, n),
                        on_export=lambda _=False, d=data, n=name: export(self.window(), d, name=n),
                        on_delete=lambda _=False, n=name: self._request_delete(n),
                        parent=self._saved_body,
                    )
                    self._saved_layout.addWidget(row)
            self._saved_layout.addStretch(1)
            self._saved_scroll.verticalScrollBar().setValue(saved_scroll_pos)
            self._restore_focus(self._saved_body, saved_focus)

        backup_list = self._store.backups()
        backups_sig = (tuple((path.name, data) for path, data in backup_list), current_key, self._editable, font_family)
        if force or backups_sig != self._backups_sig:
            self._backups_sig = backups_sig
            backups_scroll_pos = self._backups_scroll.verticalScrollBar().value()
            backups_focus = self._capture_focus(self._backups_body)
            self._clear_layout(self._backups_layout)
            if not backup_list:
                self._backups_layout.addWidget(
                    self._empty_label(
                        'No backups yet. A backup is saved automatically before every sync.',
                        self._backups_body,
                    )
                )
            else:
                for path, data in backup_list:
                    label = _backup_label(path)
                    safe_name = label.replace(':', '-')
                    row = _ProfileRow(
                        path.name,
                        label,
                        _summarize(data),
                        selected=_same_settings(data, current_key),
                        editable=self._editable,
                        on_load=lambda _=False, d=data, n=label: self._request_load(d, n),
                        on_export=lambda _=False, d=data, n=safe_name: export(self.window(), d, name=n),
                        parent=self._backups_body,
                    )
                    self._backups_layout.addWidget(row)
            self._backups_layout.addStretch(1)
            self._backups_scroll.verticalScrollBar().setValue(backups_scroll_pos)
            self._restore_focus(self._backups_body, backups_focus)

    def refresh(self, editor, view):
        self._editor = editor
        self._editable = bool(view.editable)
        self._rebuild()

    def _request_load(self, data, label):
        if not self._editable:
            return None
        if self._editor.pending:
            def on_choice(choice):
                if choice == 'load' and self._editable:
                    self._apply_load(data)
            ov = theme.ask(
                self.window(),
                'Replace unsaved changes?',
                f'Loading "{label}" will discard your unsaved changes.',
                [('load', 'Load'), ('cancel', 'Cancel')],
                cancelable=True,
                default='cancel',
                on_done=on_choice,
            )
            ov.keep = False
            return ov
        self._apply_load(data)
        return None

    def _apply_load(self, data):
        rec = decode(data)
        if rec is None:
            return
        self._editor.load(rec)
        self._rebuild()
        self.changed.emit()

    def _request_delete(self, name):
        def on_choice(choice):
            if choice == 'delete':
                try:
                    self._store.delete_profile(name)
                except OSError as exc:
                    _show_error(self.window(), 'Delete failed', str(exc), keep=True)
                self._rebuild()
        ov = theme.ask(
            self.window(),
            'Delete profile?',
            f'Delete "{name}"? This cannot be undone.',
            [('delete', 'Delete'), ('cancel', 'Cancel')],
            cancelable=True,
            default='cancel',
            on_done=on_choice,
        )
        ov.keep = True
        return ov

    def _confirm_replace(self, name, data):
        def on_choice(choice):
            if choice == 'replace':
                try:
                    self._store.save_profile(name, data, replace=True)
                except (OSError, ValueError) as exc:
                    _show_error(self.window(), 'Save failed', str(exc), keep=True)
                self._rebuild()
        ov = theme.ask(
            self.window(),
            'Replace existing profile?',
            f'A profile named "{name}" already exists. Replace it?',
            [('replace', 'Replace'), ('cancel', 'Cancel')],
            cancelable=True,
            default='cancel',
            on_done=on_choice,
        )
        ov.keep = True
        return ov

    def _on_save_current(self):
        if not self._editable:
            return None
        data = self._editor.target()
        overlay = theme.Overlay(self.window(), cancelable=True)
        overlay.keep = True

        card = QFrame(overlay)
        card.setObjectName('saveProfileCard')
        card.setStyleSheet(f'QFrame#saveProfileCard {{ background-color: {theme.CARD_BG}; }}')
        card.setMinimumWidth(380)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(14)

        title = QLabel('Save Current Profile', card)
        title.setFont(theme.font(20))
        title.setStyleSheet(f'color: {theme.WHITE}; background: transparent;')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)

        name_edit = QLineEdit(card)
        name_edit.setPlaceholderText('Profile name')
        name_edit.setFont(theme.font(16))
        name_edit.setAccessibleName('Profile name')
        name_edit.setStyleSheet(
            f'QLineEdit {{ background: #141414; color: {theme.WHITE}; padding: 8px; '
            f'border: 1px solid {theme.LEADER_COLOR}; }}'
            f'QLineEdit:focus {{ border: 2px solid {theme.WHITE}; }}'
        )
        lay.addWidget(name_edit)

        err_lbl = QLabel('', card)
        err_lbl.setFont(theme.font(13))
        err_lbl.setStyleSheet('color: #FF6666; background: transparent;')
        err_lbl.setWordWrap(True)
        err_lbl.hide()
        lay.addWidget(err_lbl)

        btns = QHBoxLayout()
        btns.setSpacing(12)
        btns.setAlignment(Qt.AlignmentFlag.AlignCenter)
        save_btn = theme.FlatButton('Save', card, font_size=16, min_size=(120, 40))
        cancel_btn = theme.FlatButton('Cancel', card, font_size=16, min_size=(120, 40))
        btns.addWidget(save_btn)
        btns.addWidget(cancel_btn)
        lay.addLayout(btns)

        def submit():
            name = name_edit.text()
            try:
                self._store.save_profile(name, data, replace=False)
            except FileExistsError:
                overlay.finish()
                self._confirm_replace(name.strip(), data)
                return
            except (OSError, ValueError) as exc:
                err_lbl.setText(str(exc))
                err_lbl.show()
                return
            overlay.finish()
            self._rebuild()

        save_btn.clicked.connect(overlay.guard(submit))
        name_edit.returnPressed.connect(overlay.guard(submit))
        cancel_btn.clicked.connect(overlay.cancel)

        overlay.set_card(card)
        overlay.open(name_edit)
        return overlay

    def _on_import(self):
        src, _ = QFileDialog.getOpenFileName(
            self.window(),
            'Import profile',
            '',
            'Profile files (*.bin);;All files (*)',
        )
        if not src:
            return None
        return self.import_file(src)

    def import_file(self, src):
        """Validate and store a profile file under its stem (with on/off byte 0)."""
        path = Path(src)
        try:
            data = self._store.read_profile(path)
        except (OSError, ValueError) as exc:
            return _show_error(self.window(), 'Cannot import profile', str(exc), keep=True)
        name = path.stem
        try:
            self._store.save_profile(name, data, replace=False)
        except FileExistsError:
            return self._confirm_replace(name, data)
        except (OSError, ValueError) as exc:
            return _show_error(self.window(), 'Cannot import profile', str(exc), keep=True)
        self._rebuild()
        return None

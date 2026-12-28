"""This project's own pictures: the controller, button icons, tabs, SOCD symbols and cable.

They stand in for the original's artwork under the same names. The controller's keys sit where
they are on the device, so lines and light rings fit both this drawing and the original photo.
"""
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath, QPainterPathStroker, QPen,
                           QPixmap, QPolygonF, QRadialGradient)

CONTROLLER = 'XboxWired/mapping/Mapping_bg_81jb.png'
CONTROLLER_SIZE = (952, 636)
PROMPT = 'own/profile_prompt'
_PROMPT_SIZE = (952, 400)

ACCENT, WHITE, GREY = '#80D5FF', '#FFFFFF', '#BBBBBB'
_FACE = {'A': '#8BE04E', 'B': '#FF6252', 'X': '#5CC8FF', 'Y': '#FFD84A'}
_TURN = {'Up': 0, 'Right': 90, 'Down': 180, 'Left': 270}

# name: centre, radius, position of the printed label
_KEYS = {
    'Left': (219, 226, 44, 219, 288), 'Down': (327, 226, 44, 327, 288), 'Right': (419, 281, 44, 419, 343),
    'Up': (473, 460, 52, 496, 530), 'X': (516, 234, 44, 466, 204), 'Y': (609, 178, 44, 567, 137),
    'RB': (716, 178, 44, 670, 137), 'LB': (818, 182, 44, 865, 137), 'A': (509, 341, 44, 473, 392),
    'B': (611, 286, 44, 567, 339), 'RT': (715, 286, 44, 670, 339), 'LT': (818, 290, 44, 865, 343),
}
# The four curved keys, as the start, bend and end of a thick stroke, and the label position.
_CURVED = {
    'P1': ((317, 134), (358, 138), (380, 160), (283, 114)),
    'LSB': ((465, 165), (487, 143), (530, 142), (424, 122)),
    'P2': ((404, 397), (376, 420), (379, 457), (338, 490)),
    'RSB': ((572, 404), (590, 378), (630, 369), (612, 440)),
}


def _pen(colour, width):
    return QPen(QColor(colour), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin)


def _text(p, font, text, cx, cy, size, colour):
    p.setFont(font(size))
    p.setPen(QColor(colour))
    p.drawText(QRectF(cx - 100, cy - 60, 200, 120), Qt.AlignmentFlag.AlignCenter, text)


def _arrow(p, cx, cy, size, direction, colour, width):
    p.save()
    p.translate(cx, cy)
    p.rotate(_TURN[direction])
    p.setPen(_pen(colour, width))
    p.drawLine(QPointF(0, size / 2), QPointF(0, -size / 2))
    p.drawPolyline(QPolygonF([QPointF(-size * .36, -size * .12), QPointF(0, -size / 2),
                              QPointF(size * .36, -size * .12)]))
    p.restore()


def _slope(top, bottom, *stops):
    gradient = QLinearGradient(top, bottom)
    for at, colour in stops:
        gradient.setColorAt(at, QColor(colour))
    return gradient


# The controller

def _raised(p, well, cap):
    """A key: a dark well, a rim that catches light from above, and a domed cap."""
    p.fillPath(well.translated(0, 1.5), QColor(255, 255, 255, 22))
    p.fillPath(well, QColor('#0C0C0C'))
    box = cap.boundingRect()
    p.fillPath(cap, _slope(box.topRight(), box.bottomLeft(), (0, '#4C4C4C'), (.45, '#262626'), (1, '#141414')))
    p.setPen(QPen(_slope(box.topRight(), box.bottomLeft(), (0, '#8C8C8C'), (.5, '#3A3A3A'), (1, '#222222')), 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(cap)


def _circle(cx, cy, radius):
    path = QPainterPath()
    path.addEllipse(QPointF(cx, cy), radius, radius)
    return path


def _curved(start, bend, end, width):
    line = QPainterPath(QPointF(*start))
    line.quadTo(QPointF(*bend), QPointF(*end))
    stroker = QPainterPathStroker()
    stroker.setWidth(width)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    return stroker.createStroke(line).simplified()


def _small_button(p, cx, cy, lit=False):
    _raised(p, _circle(cx, cy, 25), _circle(cx, cy, 20))
    if lit:
        p.setPen(QPen(QColor(WHITE), 3))
        p.setBrush(QColor(255, 255, 255, 60))
        p.drawEllipse(QPointF(cx, cy), 12, 12)


def _controller(p, font, highlight_profile=False):
    width, height = CONTROLLER_SIZE
    body = QRectF(4, 4, width - 8, height - 8)
    p.setPen(QPen(QColor('#5E5E5E'), 2))
    p.setBrush(_slope(body.topLeft(), body.bottomRight(), (0, '#4B4B4B'), (.5, '#2D2D2D'), (1, '#1B1B1B')))
    p.drawRoundedRect(body, 30, 30)
    plate = QRectF(32, 30, width - 64, height - 62)
    p.setPen(QPen(QColor('#111111'), 3))
    p.setBrush(_slope(plate.topRight(), plate.bottomLeft(), (0, '#454545'), (.5, '#303030'), (1, '#232323')))
    p.drawRoundedRect(plate, 8, 8)
    p.fillRect(QRectF(34, 32, width - 68, 62), QColor(0, 0, 0, 60))
    p.fillRect(QRectF(34, 94, width - 68, 2), QColor('#141414'))
    p.fillRect(QRectF(34, 96, width - 68, 1), QColor(255, 255, 255, 25))

    for cx, angle in ((65, 0), (127, -45)):  # volume and lock
        _raised(p, _circle(cx, 63, 25), _circle(cx, 63, 21))
        p.save()
        p.translate(cx, 63)
        p.rotate(angle)
        p.setPen(_pen('#E6E04A', 3))
        p.drawLine(QPointF(0, -6), QPointF(0, -17))
        p.restore()
    for cx in (190, 253, 316):
        _small_button(p, cx, 63, lit=cx == 253)
    _raised(p, _circle(702, 63, 17), _circle(702, 63, 14))
    for cx in (760, 821, 882):
        for path, inset in (((well := QPainterPath()), 0), ((cap := QPainterPath()), 3)):
            path.addRoundedRect(QRectF(cx - 25, 50, 50, 26).adjusted(inset, inset, -inset, -inset), 13, 13)
        _raised(p, well, cap)
    p.setPen(_pen('#C8C8C8', 2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(752, 57, 9, 7))
    p.drawRect(QRectF(758, 62, 9, 7))
    p.drawPolyline(QPolygonF([QPointF(813, 64), QPointF(813, 69), QPointF(829, 69), QPointF(829, 64)]))
    p.drawLine(QPointF(821, 65), QPointF(821, 57))
    for y in (58, 63, 68):
        p.drawLine(QPointF(875, y), QPointF(889, y))

    for name, (start, bend, end, label) in _CURVED.items():
        _raised(p, _curved(start, bend, end, 58), _curved(start, bend, end, 45))
        _text(p, font, name, *label, 18, '#A8A8A8')
    for name, (cx, cy, radius, lx, ly) in _KEYS.items():
        _raised(p, _circle(cx, cy, radius), _circle(cx, cy, radius - 6))
        shine = QRadialGradient(QPointF(cx + radius * .3, cy - radius * .45), radius)
        shine.setColorAt(0, QColor(255, 255, 255, 34))
        shine.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillPath(_circle(cx, cy, radius - 7), shine)
        if name in _TURN:
            _arrow(p, lx, ly, 15, name, '#E0E0E0', 2.4)
        else:
            _text(p, font, name, lx, ly, 19, _FACE.get(name, '#E0E0E0'))

    if highlight_profile:
        p.fillRect(QRectF(0, 0, *_PROMPT_SIZE), QColor(0, 0, 0, 120))
        _small_button(p, 316, 63)
        p.setPen(QPen(QColor(ACCENT), 5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(316, 63), 34, 34)
        _arrow(p, 316, 165, 105, 'Up', ACCENT, 9)


# Icons. Button and SOCD icons are drawn in a 72x72 box.

def _button(name, picker):
    size = 28 if picker else 42  # about the same on screen: picker tiles are larger

    def draw(p, font):
        if name in _TURN:
            _arrow(p, 36, 36, size * .8, name, GREY, size / 8)
        elif name == 'Menu':
            p.setPen(_pen(GREY, size / 9))
            for y in (-.3, 0, .3):
                p.drawLine(QPointF(36 - size * .4, 36 + y * size), QPointF(36 + size * .4, 36 + y * size))
        elif name == 'View':
            p.setPen(_pen(GREY, size / 11))
            for x, y in ((-.45, -.35), (-.1, -.05)):
                p.drawRect(QRectF(36 + x * size, 36 + y * size, size * .55, size * .4))
        elif name == 'Swap':
            _arrow(p, 36, 36 - size * .25, size * .8, 'Right', GREY, size / 10)
            _arrow(p, 36, 36 + size * .25, size * .8, 'Left', GREY, size / 10)
        elif '_' in name:  # a stick direction, such as LS_Up
            stick, direction = name.split('_')
            _text(p, font, stick, 36, 20, size * .7, GREY)
            _arrow(p, 36, 50, size * .6, direction, GREY, size / 10)
        elif name == 'Null':
            _text(p, font, 'Null' if picker else 'N', 36, 36, size, GREY)
        else:
            _text(p, font, name, 36, 36, size if len(name) < 3 else min(size, 36), GREY)
    return draw


def _socd(name, selected):
    def draw(p, font):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(WHITE if selected else '#4A4A4A'))
        p.drawEllipse(QPointF(36, 36), 31, 31)
        colour = '#296785' if selected else '#E0E0E0'
        if name in _TURN:
            _arrow(p, 36, 36, 32, name, colour, 6)
        else:
            _text(p, font, 'N' if name == 'Null' else name, 36, 36, 34, colour)
    return draw


def _pair(first, second):
    def draw(p, font):  # 105x25
        _arrow(p, 13, 12.5, 18, first, WHITE, 2.4)
        _text(p, font, '+', 37, 12, 20, WHITE)
        _arrow(p, 61, 12.5, 18, second, WHITE, 2.4)
        _text(p, font, '=', 90, 12, 20, WHITE)
    return draw


def _tab(name, selected):
    colour = ACCENT if selected else GREY

    def draw(p, _font):  # 88x55, drawn around (44, 31)
        p.setPen(_pen(colour, 2))
        if name == 'mapping':
            p.drawRoundedRect(QRectF(24, 17, 40, 28), 5, 5)
            for x, y in ((32, 28), (40, 25), (48, 25), (56, 27), (44, 37)):
                p.drawEllipse(QPointF(x, y), 2.8, 2.8)
        elif name == 'light':
            p.drawEllipse(QPointF(44, 31), 7, 7)
            for angle in range(0, 360, 45):
                p.save()
                p.translate(44, 31)
                p.rotate(angle)
                p.drawLine(QPointF(0, -11.5), QPointF(0, -15.5))
                p.restore()
        elif name == 'Socd':
            for x, direction in ((34, 'Left'), (54, 'Right')):
                _arrow(p, x, 31, 14, direction, colour, 2)
            p.drawLine(QPointF(44, 18), QPointF(44, 44))
        else:  # profiles
            p.drawRoundedRect(QRectF(29, 22, 30, 23), 4, 4)
            p.drawLine(QPointF(33, 17.5), QPointF(55, 17.5))
            p.drawLine(QPointF(35, 30), QPointF(53, 30))
            p.drawLine(QPointF(35, 37), QPointF(47, 37))
    return draw


def _cable(p, _font):  # 42x209: a USB-C plug pointing up
    p.setPen(QPen(QColor('#8A8A8A'), 1.5))
    p.setBrush(_slope(QPointF(11, 0), QPointF(31, 0), (0, '#8E8E8E'), (.5, '#D8D8D8'), (1, '#7C7C7C')))
    p.drawRoundedRect(QRectF(11, 2, 20, 26), 5, 5)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_slope(QPointF(17, 0), QPointF(25, 0), (0, '#2C2C2C'), (.5, '#4A4A4A'), (1, '#262626')))
    p.drawRect(QRectF(17.5, 90, 7, 119))
    p.drawRoundedRect(QRectF(15, 72, 12, 32), 3, 3)
    p.setPen(QPen(QColor('#5A5A5A'), 1.5))
    p.setBrush(_slope(QPointF(4, 0), QPointF(38, 0), (0, '#2A2A2A'), (.4, '#4E4E4E'), (1, '#222222')))
    p.drawRoundedRect(QRectF(4, 26, 34, 52), 7, 7)


def _chevron(p, _font):  # 31x17
    p.setPen(_pen(ACCENT, 3))
    p.drawPolyline(QPolygonF([QPointF(6, 13), QPointF(15.5, 4), QPointF(25, 13)]))


_ICONS = (*_FACE, 'LB', 'RB', 'LT', 'RT', 'LSB', 'RSB', *_TURN, 'View', 'Menu', 'Null', 'Swap',
          *(f'{stick}_{direction}' for stick in ('LS', 'RS') for direction in _TURN))


def _drawing(name):
    """Return the (width, height) a picture is designed for and the function that draws it."""
    if name == CONTROLLER:
        return CONTROLLER_SIZE, _controller
    if name == PROMPT:
        return _PROMPT_SIZE, lambda p, font: _controller(p, font, highlight_profile=True)
    if name == 'Home/Home_USB.png':
        return (42, 209), _cable
    if re.fullmatch(r'Home/Home_USB[123]\.png', name):
        return (31, 17), _chevron
    if name in ('XboxWired/socd/Up_Down.png', 'XboxWired/socd/Left_Right.png'):
        return (105, 25), _pair(*name[15:-4].split('_'))
    if match := re.fullmatch(r'XboxWired/mapping/(?:(settingMapping/settingMapping_)|mapping_)(\w+)\.png', name):
        return ((72, 72), _button(match[2], bool(match[1]))) if match[2] in _ICONS else None
    if match := re.fullmatch(r'XboxWired/(socd|tabBar)/(\w+)_(Normal|Selection)\.png', name):
        selected = match[3] == 'Selection'
        return ((72, 72), _socd(match[2], selected)) if match[1] == 'socd' else ((88, 55), _tab(match[2], selected))
    return None


def render(name, width, height, font):
    """Draw a picture as large as fits in width x height pixels, or return None if there is none."""
    drawing = _drawing(name)
    if drawing is None:
        return None
    (design_width, design_height), draw = drawing
    scale = min(width / design_width, height / design_height)
    pm = QPixmap(max(1, round(design_width * scale)), max(1, round(design_height * scale)))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    p.scale(scale, scale)
    p.setBrush(Qt.BrushStyle.NoBrush)
    draw(p, font)
    p.end()
    return pm

# SPDX-License-Identifier: GPL-2.0-or-later
"""
"Direct Per-Key Control" page of the Lighting tab: paint a colour on every key, per layer,
for keyboards whose firmware has the kolbenhans/key_colors QMK module.

A Qt version of the key_colors WebGUI (kolbenhans/qmk-webgui) that talks over Vial's own
connection, draws the board with Vial's keyboard widget and has the rotate buttons.
"""
import json
import math

from PyQt5.QtCore import Qt, QEvent, QRect, QRectF, QSize, QPointF, QSettings, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPalette, QPen
from PyQt5.QtWidgets import QApplication, QCheckBox, QColorDialog, QFileDialog, QFrame, QGridLayout, \
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QRubberBand, QSlider, \
    QSizePolicy, QToolButton, QVBoxLayout, QWidget

from protocol.key_colors import LOCK_FLAG_BLINK, LOCK_FLAG_CAPS, LOCK_FLAG_NUM, LOCK_FLAG_SCRL
from util import tr, KeycodeDisplay
from widgets.flowlayout import FlowLayout
from widgets.keyboard_widget import KeyboardWidget, EncoderWidget
from widgets.square_button import SquareButton

EXPORT_FORMAT = "webgui-key-colors-v1"   # same file format as the key_colors WebGUI

PALETTE_BASE = ["#c00000", "#ff0000", "#ff8c00", "#ffd200", "#92d050",
                "#00b050", "#00b0f0", "#0070c0", "#002060", "#7030a0"]
DEFAULT_FAVORITES = ["#ff0000", "#00ff00", "#0050ff", "#ffd200", "#ff00c8", "#00ffff", "#ffffff", "#000000"]


def rotation_settings_key(device):
    """ Same QSettings key as the Keymap tab, so both tabs share one orientation """
    if device is None or getattr(device, "keyboard", None) is None:
        return None
    if device.keyboard.keyboard_id not in (-1, None):
        return "rotation/{:016x}".format(device.keyboard.keyboard_id)
    desc = getattr(device, "desc", {}) or {}
    if "vendor_id" in desc and "product_id" in desc:
        return "rotation/vid_{:04x}_pid_{:04x}".format(desc["vendor_id"], desc["product_id"])
    return "rotation/default"


def mix(color, target, amount):
    return QColor(round(color.red() + (target.red() - color.red()) * amount),
                  round(color.green() + (target.green() - color.green()) * amount),
                  round(color.blue() + (target.blue() - color.blue()) * amount))


def text_color_for(bg):
    lum = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
    return QColor(Qt.black) if lum > 140 else QColor(Qt.white)


def valid_hex(text):
    text = text.strip()
    if not text.startswith("#"):
        text = "#" + text
    if len(text) == 7 and all(c in "0123456789abcdefABCDEF" for c in text[1:]):
        return text.lower()
    return None


class _NoLayoutOptions:
    """ Stand-in for the layout editor when none is given (all layout options at their default) """

    def get_choice(self, index):
        return 0


class ColorWheel(QWidget):
    """ Hue (angle) / saturation (radius) disc, like the WebGUI's wheel """

    changed = pyqtSignal()      # while dragging
    released = pyqtSignal()     # mouse let go

    def __init__(self, size=150):
        super().__init__()
        self.setFixedSize(size, size)
        self.hue = 0.0      # 0..360
        self.sat = 0.0      # 0..1
        self._img = None
        self._dragging = False

    def _radius(self):
        return min(self.width(), self.height()) / 2.0 - 1

    def _render(self):
        w, h = self.width(), self.height()
        img = QImage(w, h, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        cx, cy, r = w / 2.0, h / 2.0, self._radius()
        for y in range(h):
            for x in range(w):
                dx, dy = x + 0.5 - cx, y + 0.5 - cy
                dist = math.hypot(dx, dy)
                if dist > r:
                    continue
                hue = math.degrees(math.atan2(dy, dx)) % 360.0
                img.setPixel(x, y, QColor.fromHsvF(hue / 360.0, min(dist / r, 1.0), 1.0).rgb())
        self._img = img

    def set_hue_sat(self, hue, sat):
        self.hue, self.sat = hue % 360.0, max(0.0, min(1.0, sat))
        self.update()

    def paintEvent(self, ev):
        if self._img is None or self._img.size() != self.size():
            self._render()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.drawImage(0, 0, self._img)
        r = self._radius()
        mx = self.width() / 2.0 + math.cos(math.radians(self.hue)) * self.sat * r
        my = self.height() / 2.0 + math.sin(math.radians(self.hue)) * self.sat * r
        qp.setBrush(Qt.NoBrush)
        qp.setPen(QPen(QColor(0, 0, 0, 160), 3))
        qp.drawEllipse(QPointF(mx, my), 5, 5)
        qp.setPen(QPen(Qt.white, 2))
        qp.drawEllipse(QPointF(mx, my), 5, 5)
        qp.end()

    def _pick(self, pos):
        dx, dy = pos.x() - self.width() / 2.0, pos.y() - self.height() / 2.0
        self.hue = math.degrees(math.atan2(dy, dx)) % 360.0
        self.sat = min(math.hypot(dx, dy) / self._radius(), 1.0)
        self.update()
        self.changed.emit()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._dragging = True
            self._pick(ev.pos())

    def mouseMoveEvent(self, ev):
        if self._dragging:
            self._pick(ev.pos())

    def mouseReleaseEvent(self, ev):
        if self._dragging:
            self._dragging = False
            self.released.emit()


class Swatch(QToolButton):
    """ Small coloured square button """

    def __init__(self, color, size=18, tooltip=None):
        super().__init__()
        self.color = QColor(color)
        self.setFixedSize(size, size)
        self.setAutoRaise(False)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(tooltip or self.color.name())
        self.set_color(self.color)

    def set_color(self, color):
        self.color = QColor(color)
        self.setStyleSheet("QToolButton {{ background-color: {}; border: 1px solid #777; border-radius: 3px; }}"
                           "QToolButton:hover {{ border: 1px solid palette(highlight); }}".format(self.color.name()))


class KeyColorsKeyboard(KeyboardWidget):
    """ Vial's keyboard drawing, with each key filled in its LED colour and multi-select """

    selection_changed = pyqtSignal()

    def __init__(self, layout_editor):
        super().__init__(layout_editor if layout_editor is not None else _NoLayoutOptions())
        self.led_of = {}         # key widget -> LED index
        self.colors = {}         # LED index -> QColor (current layer)
        self.flags = {}          # LED index -> lock/blink flags (current layer)
        self.selected = set()    # LED indices
        self._drag_origin = None
        self._drag_add = False
        self._rubber = QRubberBand(QRubberBand.Rectangle, self)

    def set_led_map(self, matrix_to_led):
        self.led_of = {}
        for w in self.common_widgets + self.widgets_for_layout:
            if isinstance(w, EncoderWidget) or w.desc.row is None:
                continue
            led = matrix_to_led.get((w.desc.row, w.desc.col))
            if led is not None:
                self.led_of[w] = led

    def all_leds(self):
        return set(self.led_of[w] for w in self.widgets if w in self.led_of)

    # ---- selection with the mouse ----------------------------------------

    def mousePressEvent(self, ev):
        if not self.enabled or ev.button() != Qt.LeftButton:
            return
        additive = bool(ev.modifiers() & (Qt.ControlModifier | Qt.MetaModifier | Qt.ShiftModifier))
        key, _ = self.hit_test(ev.pos())
        led = self.led_of.get(key) if key is not None else None
        if led is not None:
            if additive:
                self.selected ^= {led}
            else:
                self.selected = {led}
            self._drag_origin = None
            self.update()
            self.selection_changed.emit()
            return
        # empty space: start a rubber-band selection
        self._drag_origin = ev.pos()
        self._drag_add = additive
        self._rubber.setGeometry(QRect(ev.pos(), QSize()))
        self._rubber.show()

    def mouseMoveEvent(self, ev):
        if self._drag_origin is not None:
            self._rubber.setGeometry(QRect(self._drag_origin, ev.pos()).normalized())

    def mouseReleaseEvent(self, ev):
        if self._drag_origin is None:
            return
        rect = QRect(self._drag_origin, ev.pos()).normalized()
        self._rubber.hide()
        self._drag_origin = None
        if rect.width() < 4 and rect.height() < 4:
            if not self._drag_add:
                self.selected = set()
        else:
            s = self.scale
            area = QRectF(rect.x() / s, rect.y() / s, rect.width() / s, rect.height() / s)
            hits = set(self.led_of[w] for w in self.widgets
                       if w in self.led_of and w.polygon.boundingRect().intersects(area))
            self.selected = (self.selected | hits) if self._drag_add else hits
        self.update()
        self.selection_changed.emit()

    def event(self, ev):
        # no "any keycode" dialog on double click here
        if ev.type() == QEvent.MouseButtonDblClick:
            return True
        return super().event(ev)

    # ---- drawing -------------------------------------------------------------

    def paintEvent(self, event):
        qp = QPainter()
        qp.begin(self)
        qp.setRenderHint(QPainter.Antialiasing)

        pal = QApplication.palette()
        bg_brush = QBrush(pal.color(QPalette.Button))
        idle_brush = QBrush(pal.color(QPalette.Button).lighter(120))
        sel_pen = QPen(pal.color(QPalette.Highlight))
        sel_pen.setWidthF(3.0)
        text_pen_default = QPen(pal.color(QPalette.ButtonText))

        label_font = qp.font()
        label_font.setPointSizeF(max(6.0, label_font.pointSizeF() * 0.85))
        badge_font = QFont(label_font)
        badge_font.setPointSizeF(max(5.0, label_font.pointSizeF() * 0.7))
        badge_font.setBold(True)

        for key in self.widgets:
            qp.save()
            qp.scale(self.scale, self.scale)
            qp.translate(key.shift_x, key.shift_y)
            qp.translate(key.rotation_x, key.rotation_y)
            qp.rotate(key.rotation_angle)
            qp.translate(-key.rotation_x, -key.rotation_y)

            led = self.led_of.get(key)
            has_led = led is not None
            if not has_led:
                qp.setOpacity(0.45)

            selected = has_led and led in self.selected
            qp.setPen(sel_pen if selected else Qt.NoPen)
            qp.setBrush(bg_brush)
            qp.drawPath(key.background_draw_path)

            if has_led:
                fill = self.colors.get(led, QColor(0, 0, 0))
                qp.setPen(QPen(QColor(128, 128, 128, 140), 1))
                qp.setBrush(QBrush(fill))
            else:
                fill = None
                qp.setPen(Qt.NoPen)
                qp.setBrush(idle_brush)
            qp.drawPath(key.foreground_draw_path)

            label = key.text if not key.masked else "{}\n{}".format(key.text, key.mask_text)
            qp.setFont(label_font)
            qp.setPen(QPen(text_color_for(fill)) if fill is not None else text_pen_default)
            qp.drawText(key.text_rect, Qt.AlignCenter | Qt.TextWordWrap, label)

            # small badges: N/C/S = only lit while Num/Caps/Scroll Lock is on, * = blinks
            flags = self.flags.get(led, 0) if has_led else 0
            if flags:
                badge = "".join(c for bit, c in ((LOCK_FLAG_NUM, "N"), (LOCK_FLAG_CAPS, "C"),
                                                 (LOCK_FLAG_SCRL, "S"), (LOCK_FLAG_BLINK, "*")) if flags & bit)
                qp.setFont(badge_font)
                r = key.text_rect.adjusted(3, 1, -3, 0)
                qp.drawText(r, Qt.AlignTop | Qt.AlignRight, badge)

            qp.setPen(text_pen_default)
            qp.setBrush(QBrush(pal.color(QPalette.ButtonText)))
            qp.drawPath(key.extra_draw_path)
            qp.restore()

        qp.end()


class BoardArea(QWidget):
    """ Holds the keyboard drawing and zooms it to fit the space it has (never larger than normal) """

    def __init__(self, board):
        super().__init__()
        self.board = board
        board.setParent(self)
        self.setMinimumSize(120, 120)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def sizeHint(self):
        return QSize(420, 360)

    def fit(self):
        b = self.board
        if not b.widgets:
            return
        pad = b.padding
        b.update_layout()
        scale = b.get_scale()
        nat_w = max(1.0, (b.width - 2 * pad) / scale)
        nat_h = max(1.0, (b.height - 2 * pad) / scale)
        new = min(1.0, (self.width() - 2 * pad) / nat_w, (self.height() - 2 * pad) / nat_h)
        b.set_scale(max(0.35, new))
        b.update_layout()
        b.resize(b.width, b.height)
        b.move(max(0, (self.width() - b.width) // 2), max(0, (self.height() - b.height) // 2))
        b.update()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.fit()


class KeyColorsPanel(QWidget):
    """ The whole per-key colour editor shown inside the Lighting tab """

    dirty_changed = pyqtSignal(bool)

    def __init__(self, layout_editor=None):
        super().__init__()
        self.settings = QSettings("Vial", "Vial")
        self.layout_editor = layout_editor
        self.device = self.keyboard = None
        self.led_count = 0
        self.layer_count = 0
        self.current_layer = 0
        self.colors = []        # [layer][led] -> QColor
        self.blink = []         # [layer][led] -> QColor
        self.flags = []         # [layer][led] -> int
        self.loaded = False
        self.dirty = False
        self.layer_buttons = []
        self.current = QColor("#ff0000")
        self._updating_ui = False

        # ---- left: layers + rotate + keyboard ----
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("KeyColors", "Layer")))
        self.layout_layers = QHBoxLayout()
        top.addLayout(self.layout_layers)
        top.addStretch()

        from editor.keymap_editor import create_rotate_icon
        self.btn_rotate_ccw = self._rotate_button(create_rotate_icon(clockwise=False),
                                                  tr("KeyColors", "Rotate layout counter-clockwise 90°"), -90)
        self.btn_rotate_cw = self._rotate_button(create_rotate_icon(clockwise=True),
                                                 tr("KeyColors", "Rotate layout clockwise 90°"), 90)
        top.addWidget(self.btn_rotate_ccw)
        top.addWidget(self.btn_rotate_cw)

        self.board = KeyColorsKeyboard(layout_editor)
        self.board.selection_changed.connect(self.on_selection_changed)
        self.board.setMinimumSize(1, 1)

        self.lbl_hint = QLabel()
        self.lbl_hint.setAlignment(Qt.AlignCenter)
        self.lbl_hint.setWordWrap(True)
        self.lbl_status = QLabel()
        self.lbl_status.setAlignment(Qt.AlignCenter)

        self.board_area = BoardArea(self.board)

        left = QVBoxLayout()
        left.addLayout(top)
        left.addWidget(self.board_area, 1)
        left.addWidget(self.lbl_hint)
        left.addWidget(self.lbl_status)

        # ---- right: colour tools ----
        right = QVBoxLayout()
        right.setSpacing(6)

        row = QHBoxLayout()
        self.preview = Swatch("#ff0000", size=28, tooltip=tr("KeyColors", "Current colour"))
        self.preview.clicked.connect(self.on_more_colors)
        self.hex_edit = QLineEdit("#ff0000")
        self.hex_edit.setMaxLength(7)
        self.hex_edit.setFixedWidth(80)
        self.hex_edit.editingFinished.connect(self.on_hex_edited)
        btn_more = QPushButton(tr("KeyColors", "More…"))
        btn_more.clicked.connect(self.on_more_colors)
        row.addWidget(self.preview)
        row.addWidget(self.hex_edit)
        row.addWidget(btn_more)
        row.addStretch()
        right.addLayout(row)

        self.wheel = ColorWheel(150)
        self.wheel.changed.connect(self.on_wheel_changed)
        self.wheel.released.connect(self.send_selected)
        right.addWidget(self.wheel, 0, Qt.AlignHCenter)

        row = QHBoxLayout()
        row.addWidget(QLabel(tr("KeyColors", "Brightness")))
        self.value = QSlider(Qt.Horizontal)
        self.value.setRange(0, 100)
        self.value.setValue(100)
        self.value.valueChanged.connect(self.on_value_changed)
        self.value.sliderReleased.connect(self.send_selected)
        self.lbl_value = QLabel("100%")
        self.lbl_value.setMinimumWidth(self.lbl_value.fontMetrics().width("100%") + 4)
        row.addWidget(self.value)
        row.addWidget(self.lbl_value)
        right.addLayout(row)

        grid = QGridLayout()
        grid.setSpacing(3)
        for r, amount in enumerate([0.6, 0.3, 0.0, -0.3, -0.6]):
            for c, base in enumerate(PALETTE_BASE):
                col = QColor(base)
                if amount > 0:
                    col = mix(col, QColor(255, 255, 255), amount)
                elif amount < 0:
                    col = mix(col, QColor(0, 0, 0), -amount)
                sw = Swatch(col, size=16)
                sw.clicked.connect(lambda _=False, cc=QColor(col): self.apply_color(cc))
                grid.addWidget(sw, r, c)
        right.addLayout(grid)

        lbl = QLabel(tr("KeyColors", "Favourites (right-click one to remove it)"))
        lbl.setWordWrap(True)
        right.addWidget(lbl)
        fav_box = QWidget()
        self.fav_layout = FlowLayout(fav_box, 0, 3)
        right.addWidget(fav_box)
        btn_fav = QPushButton(tr("KeyColors", "+ Add current colour"))
        btn_fav.clicked.connect(self.on_add_favorite)
        right.addWidget(btn_fav)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        right.addWidget(line)

        lbl = QLabel(tr("KeyColors", "Selected keys light up only while:"))
        lbl.setWordWrap(True)
        right.addWidget(lbl)
        self.chk_num = QCheckBox(tr("KeyColors", "Num Lock is on"))
        self.chk_caps = QCheckBox(tr("KeyColors", "Caps Lock is on"))
        self.chk_scrl = QCheckBox(tr("KeyColors", "Scroll Lock is on"))
        for chk, bit in ((self.chk_num, LOCK_FLAG_NUM), (self.chk_caps, LOCK_FLAG_CAPS),
                         (self.chk_scrl, LOCK_FLAG_SCRL)):
            chk.toggled.connect(lambda on, b=bit: self.on_flag_toggled(b, on))
            right.addWidget(chk)
        row = QHBoxLayout()
        self.chk_blink = QCheckBox(tr("KeyColors", "Blink with"))
        self.chk_blink.toggled.connect(lambda on: self.on_flag_toggled(LOCK_FLAG_BLINK, on))
        self.blink_swatch = Swatch("#000000", size=22, tooltip=tr("KeyColors", "Second blink colour"))
        self.blink_swatch.clicked.connect(self.on_blink_color)
        row.addWidget(self.chk_blink)
        row.addWidget(self.blink_swatch)
        row.addStretch()
        right.addLayout(row)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        right.addWidget(line)

        row = QHBoxLayout()
        btn_all = QPushButton(tr("KeyColors", "Select all"))
        btn_all.clicked.connect(self.on_select_all)
        btn_off = QPushButton(tr("KeyColors", "Turn off"))
        btn_off.setToolTip(tr("KeyColors", "Set the selected keys to black (LED off)"))
        btn_off.clicked.connect(lambda: self.apply_color(QColor(0, 0, 0)))
        row.addWidget(btn_all)
        row.addWidget(btn_off)
        right.addLayout(row)
        row = QHBoxLayout()
        btn_export = QPushButton(tr("KeyColors", "Export…"))
        btn_export.clicked.connect(self.on_export)
        btn_import = QPushButton(tr("KeyColors", "Import…"))
        btn_import.clicked.connect(self.on_import)
        row.addWidget(btn_export)
        row.addWidget(btn_import)
        right.addLayout(row)
        right.addStretch()

        self.tools = QWidget()
        self.tools.setLayout(right)
        self.tools.setFixedWidth(max(260, self.fontMetrics().width("M") * 18))

        main = QHBoxLayout()
        main.addLayout(left, 1)
        main.addWidget(self.tools, 0, Qt.AlignTop)
        self.setLayout(main)

        self.favorites = self._load_favorites()
        self.render_favorites()
        self.sync_picker(self.current)
        self.on_selection_changed()

    # ---- setup -----------------------------------------------------------------

    def _rotate_button(self, icon, tooltip, delta):
        btn = SquareButton()
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setCheckable(False)
        btn.setRelSize(1.667)
        btn.setIcon(icon)
        btn.setToolTip(tooltip)
        btn.clicked.connect(lambda: self.rotate(delta))
        px = int(round(btn.sizeHint().height() * 0.75))
        btn.setIconSize(QSize(px, px))
        return btn

    def set_device(self, device):
        """ Called when Vial (re)connects; data is read when the page is first shown """
        self.device = device
        self.keyboard = getattr(device, "keyboard", None)
        self.loaded = False
        self.set_dirty(False)
        self.board.selected = set()
        if self.keyboard is None:
            return

        layout = (self.keyboard.definition or {}).get("rgb_matrix", {}).get("layout", [])
        matrix_to_led = {}
        for led, entry in enumerate(layout):
            if isinstance(entry, dict) and entry.get("matrix") is not None:
                matrix_to_led[tuple(entry["matrix"])] = led
        self.led_count = getattr(self.keyboard, "key_colors_led_count", 0) or len(layout)
        self.layer_count = getattr(self.keyboard, "key_colors_layer_count", 0) or self.keyboard.layers
        self.current_layer = 0

        self.board.set_keys(self.keyboard.keys, self.keyboard.encoders)
        self.board.set_led_map(matrix_to_led)
        self.reload_rotation()
        self.rebuild_layer_buttons()
        if not matrix_to_led:
            self.lbl_hint.setText(tr("KeyColors", "This firmware's Vial definition has no rgb_matrix layout, "
                                                  "so keys can't be matched to LEDs."))

    def rebuild_layer_buttons(self):
        for b in self.layer_buttons:
            b.hide()
            b.deleteLater()
        self.layer_buttons = []
        for x in range(self.layer_count):
            btn = SquareButton(str(x))
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setRelSize(1.667)
            btn.setCheckable(True)
            btn.clicked.connect(lambda state, idx=x: self.switch_layer(idx))
            self.layout_layers.addWidget(btn)
            self.layer_buttons.append(btn)

    def ensure_loaded(self):
        if self.keyboard is None or self.loaded:
            return True
        try:
            self.colors, self.blink, self.flags = [], [], []
            for layer in range(self.layer_count):
                self.colors.append([QColor(*c) for c in self.keyboard.get_key_colors(layer, self.led_count)])
                self.blink.append([QColor(*c) for c in self.keyboard.get_key_blink_colors(layer, self.led_count)])
                self.flags.append(list(self.keyboard.get_key_lock_flags(layer, self.led_count)))
        except RuntimeError as e:
            self.lbl_status.setText(tr("KeyColors", "Couldn't read the key colours: ") + str(e))
            return False
        self.loaded = True
        self.set_dirty(False)
        self.refresh()
        self.on_selection_changed()
        return True

    # ---- rotation ---------------------------------------------------------------

    def reload_rotation(self):
        key = rotation_settings_key(self.device)
        rotation = self.settings.value(key, 0, int) if key else 0
        if rotation not in (0, 90, 180, 270):
            rotation = 0
        if rotation != self.board.get_rotation():
            self.board.set_rotation(rotation)
            self.board_area.fit()

    def rotate(self, delta):
        if self.keyboard is None:
            return
        rotation = (self.board.get_rotation() + delta) % 360
        self.board.set_rotation(rotation)
        key = rotation_settings_key(self.device)
        if key:
            self.settings.setValue(key, rotation)
            self.settings.sync()
        self.refresh()

    # ---- display ------------------------------------------------------------------

    def switch_layer(self, idx):
        self.current_layer = idx
        self.refresh()
        self.on_selection_changed()

    def refresh(self):
        self.board.update_layout()
        for idx, btn in enumerate(self.layer_buttons):
            btn.setEnabled(idx != self.current_layer)
            btn.setChecked(idx == self.current_layer)
        if self.keyboard is not None:
            for w in self.board.widgets:
                try:
                    if isinstance(w, EncoderWidget) or w.desc.row is None:
                        code = self.keyboard.encoder_layout[(self.current_layer, w.desc.encoder_idx,
                                                              w.desc.encoder_dir)]
                    else:
                        code = self.keyboard.layout[(self.current_layer, w.desc.row, w.desc.col)]
                    KeycodeDisplay.display_keycode(w, code)
                except (KeyError, AttributeError):
                    pass
        if self.loaded and self.current_layer < len(self.colors):
            self.board.colors = dict(enumerate(self.colors[self.current_layer]))
            self.board.flags = dict(enumerate(self.flags[self.current_layer]))
        self.board_area.fit()

    def on_selection_changed(self):
        n = len(self.board.selected)
        if n == 0:
            self.lbl_hint.setText(tr("KeyColors", "Click a key to select it. Ctrl+click or drag across "
                                                  "empty space to select several."))
        elif n == 1:
            self.lbl_hint.setText(tr("KeyColors", "1 key selected"))
        else:
            self.lbl_hint.setText(tr("KeyColors", "{} keys selected").format(n))
        self.tools.setEnabled(self.loaded)
        if n and self.loaded:
            first = min(self.board.selected)
            col = self.colors[self.current_layer][first]
            if n == 1 and col != QColor(0, 0, 0):
                self.current = QColor(col)
                self.sync_picker(self.current)
            self.sync_flags(first)

    def sync_flags(self, led):
        self._updating_ui = True
        flags = self.flags[self.current_layer][led]
        self.chk_num.setChecked(bool(flags & LOCK_FLAG_NUM))
        self.chk_caps.setChecked(bool(flags & LOCK_FLAG_CAPS))
        self.chk_scrl.setChecked(bool(flags & LOCK_FLAG_SCRL))
        self.chk_blink.setChecked(bool(flags & LOCK_FLAG_BLINK))
        self.blink_swatch.set_color(self.blink[self.current_layer][led])
        self._updating_ui = False

    def sync_picker(self, color):
        self._updating_ui = True
        h, s, v, _ = color.getHsvF()
        if h < 0:
            h = 0
        self.wheel.set_hue_sat(h * 360.0, s)
        self.value.setValue(int(round((v if v > 0 else 1.0) * 100)))
        self.lbl_value.setText("{}%".format(self.value.value()))
        self.hex_edit.setText(color.name())
        self.preview.set_color(color)
        self._updating_ui = False

    def set_dirty(self, dirty):
        self.dirty = dirty
        if dirty:
            self.lbl_status.setText(tr("KeyColors", "Unsaved changes: click Save to keep them after unplugging."))
        else:
            self.lbl_status.setText("")
        self.dirty_changed.emit(dirty)

    # ---- painting colours ---------------------------------------------------------

    def picker_color(self):
        return QColor.fromHsvF(self.wheel.hue / 360.0, self.wheel.sat, self.value.value() / 100.0)

    def paint_local(self, color):
        """ Show a colour on the selected keys without sending it yet (while dragging) """
        self.current = QColor(color)
        self.hex_edit.setText(self.current.name())
        self.preview.set_color(self.current)
        if not self.loaded:
            return
        for led in self.board.selected:
            self.colors[self.current_layer][led] = QColor(self.current)
        self.refresh_colors_only()

    def refresh_colors_only(self):
        self.board.colors = dict(enumerate(self.colors[self.current_layer]))
        self.board.flags = dict(enumerate(self.flags[self.current_layer]))
        self.board.update()

    def send_selected(self):
        """ Send the selected keys' colours to the keyboard (shows live; Save makes it stick) """
        if not self.loaded or not self.board.selected:
            return
        layer = self.current_layer
        payload = {}
        for led in self.board.selected:
            c = self.colors[layer][led]
            payload[led] = (c.red(), c.green(), c.blue())
        try:
            self.keyboard.set_key_colors(layer, payload)
        except RuntimeError as e:
            self.lbl_status.setText(tr("KeyColors", "Sending failed: ") + str(e))
            return
        self.set_dirty(True)

    def apply_color(self, color):
        self.sync_picker(QColor(color))
        self.paint_local(color)
        self.send_selected()

    def on_wheel_changed(self):
        if not self._updating_ui:
            self.paint_local(self.picker_color())

    def on_value_changed(self, value):
        self.lbl_value.setText("{}%".format(value))
        if self._updating_ui:
            return
        self.paint_local(self.picker_color())
        if not self.value.isSliderDown():
            self.send_selected()   # keyboard arrows / page keys on the slider

    def on_hex_edited(self):
        hx = valid_hex(self.hex_edit.text())
        if hx is None:
            self.hex_edit.setText(self.current.name())
        elif hx != self.current.name() or self.board.selected:
            self.apply_color(QColor(hx))

    def on_more_colors(self):
        color = QColorDialog.getColor(self.current, self, tr("KeyColors", "Key colour"))
        if color.isValid():
            self.apply_color(color)

    def on_select_all(self):
        self.board.selected = self.board.all_leds()
        self.board.update()
        self.on_selection_changed()

    # ---- lock / blink flags ---------------------------------------------------------

    def on_flag_toggled(self, bit, on):
        if self._updating_ui or not self.loaded:
            return
        layer = self.current_layer
        try:
            for led in sorted(self.board.selected):
                flags = self.flags[layer][led]
                flags = (flags | bit) if on else (flags & ~bit)
                self.flags[layer][led] = flags
                self.keyboard.set_key_lock_flags(layer, led, flags)
        except RuntimeError as e:
            self.lbl_status.setText(tr("KeyColors", "Sending failed: ") + str(e))
            return
        if self.board.selected:
            self.set_dirty(True)
        self.refresh_colors_only()

    def on_blink_color(self):
        if not self.loaded or not self.board.selected:
            return
        start = self.blink[self.current_layer][min(self.board.selected)]
        color = QColorDialog.getColor(start, self, tr("KeyColors", "Second blink colour"))
        if not color.isValid():
            return
        layer = self.current_layer
        for led in self.board.selected:
            self.blink[layer][led] = QColor(color)
        try:
            self.keyboard.set_key_blink_colors(layer, {led: (color.red(), color.green(), color.blue())
                                                       for led in self.board.selected})
        except RuntimeError as e:
            self.lbl_status.setText(tr("KeyColors", "Sending failed: ") + str(e))
            return
        self.blink_swatch.set_color(color)
        self.set_dirty(True)

    # ---- favourites -------------------------------------------------------------

    def _load_favorites(self):
        try:
            favs = json.loads(self.settings.value("key_colors/favorites", "null", str))
        except (ValueError, TypeError):
            favs = None
        if not isinstance(favs, list):
            favs = list(DEFAULT_FAVORITES)
        return [f for f in (valid_hex(x) if isinstance(x, str) else None for x in favs) if f]

    def _save_favorites(self):
        self.settings.setValue("key_colors/favorites", json.dumps(self.favorites))
        self.settings.sync()

    def render_favorites(self):
        while self.fav_layout.count():
            item = self.fav_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for hx in self.favorites:
            sw = Swatch(hx, size=20)
            sw.setContextMenuPolicy(Qt.CustomContextMenu)
            sw.clicked.connect(lambda _=False, c=hx: self.apply_color(QColor(c)))
            sw.customContextMenuRequested.connect(lambda _pos, c=hx: self.remove_favorite(c))
            self.fav_layout.addWidget(sw)

    def on_add_favorite(self):
        hx = self.current.name()
        if hx not in self.favorites:
            self.favorites.append(hx)
            self._save_favorites()
            self.render_favorites()

    def remove_favorite(self, hx):
        if hx in self.favorites:
            self.favorites.remove(hx)
            self._save_favorites()
            self.render_favorites()

    # ---- save / export / import ----------------------------------------------------

    def commit(self):
        """ Save colours to the keyboard's EEPROM (called by the Lighting tab's Save button) """
        if not self.loaded or not self.dirty:
            return True
        try:
            self.keyboard.commit_key_colors()
        except RuntimeError as e:
            QMessageBox.warning(self, "", tr("KeyColors", "Saving the key colours failed: ") + str(e))
            return False
        self.set_dirty(False)
        self.lbl_status.setText(tr("KeyColors", "Saved to the keyboard."))
        return True

    def export_data(self):
        name = (self.keyboard.definition or {}).get("name", "Keyboard") if self.keyboard else "Keyboard"
        return {
            "format": EXPORT_FORMAT,
            "keyboardName": name,
            "ledCount": self.led_count,
            "layerCount": self.layer_count,
            "colors": [[c.name() for c in layer] for layer in self.colors],
            "lockFlags": [list(layer) for layer in self.flags],
            "blinkColors": [[c.name() for c in layer] for layer in self.blink],
        }

    def on_export(self):
        if not self.ensure_loaded():
            return
        fname, _ = QFileDialog.getSaveFileName(self, tr("KeyColors", "Export key colours"), "key-colors.json",
                                               "JSON (*.json)")
        if not fname:
            return
        with open(fname, "w") as f:
            json.dump(self.export_data(), f, indent=2)

    def import_data(self, payload):
        """ Apply an exported file (WebGUI format). Returns False if the file isn't usable. """
        if not isinstance(payload, dict) or not isinstance(payload.get("colors"), list):
            return False
        def row_of(key, layer):
            rows = payload.get(key)
            if isinstance(rows, list) and layer < len(rows) and isinstance(rows[layer], list):
                return rows[layer]
            return []

        layers = min(self.layer_count, len(payload["colors"]))
        for layer in range(layers):
            row = row_of("colors", layer)
            brow = row_of("blinkColors", layer)
            frow = row_of("lockFlags", layer)
            colors, blinks = {}, {}
            for led in range(min(self.led_count, len(row))):
                c = QColor((valid_hex(row[led]) if isinstance(row[led], str) else None) or "#000000")
                b = QColor((valid_hex(brow[led]) if led < len(brow) and isinstance(brow[led], str) else None)
                           or "#000000")
                fl = int(frow[led]) & 0x0F if led < len(frow) and isinstance(frow[led], int) else 0
                self.colors[layer][led], self.blink[layer][led], self.flags[layer][led] = c, b, fl
                colors[led] = (c.red(), c.green(), c.blue())
                blinks[led] = (b.red(), b.green(), b.blue())
                self.keyboard.set_key_lock_flags(layer, led, fl)
            self.keyboard.set_key_colors(layer, colors)
            self.keyboard.set_key_blink_colors(layer, blinks)
        return True

    def on_import(self):
        if not self.ensure_loaded():
            return
        fname, _ = QFileDialog.getOpenFileName(self, tr("KeyColors", "Import key colours"), "", "JSON (*.json)")
        if not fname:
            return
        try:
            with open(fname, "r") as f:
                payload = json.load(f)
        except (OSError, ValueError):
            QMessageBox.warning(self, "", tr("KeyColors", "That file isn't a key colours export."))
            return
        if (payload.get("ledCount") not in (None, self.led_count)
                or payload.get("layerCount") not in (None, self.layer_count)):
            ret = QMessageBox.question(self, "", tr("KeyColors", "This file was exported from a keyboard with a "
                                                               "different number of keys or layers. Import the "
                                                               "parts that fit?"),
                                       QMessageBox.Yes | QMessageBox.No)
            if ret != QMessageBox.Yes:
                return
        try:
            ok = self.import_data(payload)
        except RuntimeError as e:
            QMessageBox.warning(self, "", tr("KeyColors", "Sending failed: ") + str(e))
            return
        if not ok:
            QMessageBox.warning(self, "", tr("KeyColors", "That file isn't a key colours export."))
            return
        self.set_dirty(True)
        self.refresh()
        self.on_selection_changed()

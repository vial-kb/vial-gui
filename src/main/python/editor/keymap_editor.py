# SPDX-License-Identifier: GPL-2.0-or-later
import json

from PyQt5.QtGui import QBrush, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QLabel, QVBoxLayout, QMessageBox, QWidget
from PyQt5.QtCore import QPointF, QRectF, QSettings, QSize, Qt, pyqtSignal

from any_keycode_dialog import AnyKeycodeDialog
from editor.basic_editor import BasicEditor
from widgets.keyboard_widget import KeyboardWidget, EncoderWidget
from keycodes.keycodes import Keycode
from protocol.keyboard_comm import KeycodeNotSupported
from widgets.square_button import SquareButton
from tabbed_keycodes import TabbedKeycodes, keycode_filter_masked
from util import tr, KeycodeDisplay
from vial_device import VialKeyboard


def create_rotate_icon(clockwise):
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)

    color = QApplication.palette().color(QPalette.ButtonText)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)

    pen = QPen(color, 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(pen)

    rect = QRectF(14, 16, 36, 36)
    if clockwise:
        painter.drawArc(rect, 0, -270 * 16)
        arrow = QPolygonF([QPointF(40, 16), QPointF(30, 8), QPointF(30, 24)])
    else:
        painter.drawArc(rect, 180 * 16, 270 * 16)
        arrow = QPolygonF([QPointF(24, 16), QPointF(34, 8), QPointF(34, 24)])

    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(color))
    painter.drawPolygon(arrow)
    painter.end()

    return QIcon(pixmap)

class ClickableWidget(QWidget):

    clicked = pyqtSignal()

    def mousePressEvent(self, evt):
        super().mousePressEvent(evt)
        self.clicked.emit()


class KeymapEditor(BasicEditor):

    def __init__(self, layout_editor):
        super().__init__()

        self.layout_editor = layout_editor
        self.settings = QSettings("Vial", "Vial")

        self.layout_layers = QHBoxLayout()
        self.layout_rotate = QHBoxLayout()
        self.layout_size = QVBoxLayout()
        layer_label = QLabel(tr("KeymapEditor", "Layer"))

        self.btn_rotate_ccw = SquareButton()
        self.btn_rotate_ccw.setFocusPolicy(Qt.NoFocus)
        self.btn_rotate_ccw.setCheckable(False)
        self.btn_rotate_ccw.setRelSize(1.667)
        self.btn_rotate_ccw.setIcon(create_rotate_icon(clockwise=False))
        self.btn_rotate_ccw.setToolTip(tr("KeymapEditor", "Rotate layout counter-clockwise 90°"))
        self.btn_rotate_ccw.clicked.connect(lambda: self.rotate_layout(-90))

        self.btn_rotate_cw = SquareButton()
        self.btn_rotate_cw.setFocusPolicy(Qt.NoFocus)
        self.btn_rotate_cw.setCheckable(False)
        self.btn_rotate_cw.setRelSize(1.667)
        self.btn_rotate_cw.setIcon(create_rotate_icon(clockwise=True))
        self.btn_rotate_cw.setToolTip(tr("KeymapEditor", "Rotate layout clockwise 90°"))
        self.btn_rotate_cw.clicked.connect(lambda: self.rotate_layout(90))

        icon_px = int(round(self.btn_rotate_ccw.sizeHint().height() * 0.75))
        self.btn_rotate_ccw.setIconSize(QSize(icon_px, icon_px))
        self.btn_rotate_cw.setIconSize(QSize(icon_px, icon_px))

        self.layout_rotate.addWidget(self.btn_rotate_ccw)
        self.layout_rotate.addWidget(self.btn_rotate_cw)

        layout_labels_container = QHBoxLayout()
        layout_labels_container.addWidget(layer_label)
        layout_labels_container.addLayout(self.layout_layers)
        layout_labels_container.addStretch()
        layout_labels_container.addLayout(self.layout_rotate)
        layout_labels_container.addLayout(self.layout_size)

        # contains the actual keyboard
        self.container = KeyboardWidget(layout_editor)
        self.container.clicked.connect(self.on_key_clicked)
        self.container.deselected.connect(self.on_key_deselected)

        layout = QVBoxLayout()
        layout.addLayout(layout_labels_container)
        layout.addWidget(self.container)
        layout.setAlignment(self.container, Qt.AlignHCenter)
        w = ClickableWidget()
        w.setLayout(layout)
        w.clicked.connect(self.on_empty_space_clicked)

        self.layer_buttons = []
        self.keyboard = None
        self.current_layer = 0

        layout_editor.changed.connect(self.on_layout_changed)

        self.container.anykey.connect(self.on_any_keycode)

        self.tabbed_keycodes = TabbedKeycodes()
        self.tabbed_keycodes.keycode_changed.connect(self.on_keycode_changed)
        self.tabbed_keycodes.anykey.connect(self.on_any_keycode)

        self.addWidget(w)
        self.addWidget(self.tabbed_keycodes)

        self.device = None
        KeycodeDisplay.notify_keymap_override(self)

    def rotation_settings_key(self, device):
        if device is None or device.keyboard is None:
            return None
        if device.keyboard.keyboard_id not in (-1, None):
            return "rotation/{:016x}".format(device.keyboard.keyboard_id)
        if "vendor_id" in device.desc and "product_id" in device.desc:
            return "rotation/vid_{:04x}_pid_{:04x}".format(
                device.desc["vendor_id"], device.desc["product_id"])
        return "rotation/default"

    def load_rotation(self, device):
        key = self.rotation_settings_key(device)
        if key is None:
            return 0
        rotation = self.settings.value(key, 0, int)
        return rotation if rotation in (0, 90, 180, 270) else 0

    def save_rotation(self, device, rotation):
        key = self.rotation_settings_key(device)
        if key is not None:
            self.settings.setValue(key, rotation)
            self.settings.sync()

    def activate(self):
        # the Lighting tab's per-key page may have rotated the layout meanwhile
        if self.valid() and self.keyboard is not None:
            rotation = self.load_rotation(self.device)
            if rotation != self.container.get_rotation():
                self.container.set_rotation(rotation)
                self.refresh_layer_display()

    def rotate_layout(self, delta):
        if self.keyboard is None:
            return
        rotation = (self.container.get_rotation() + delta) % 360
        self.container.set_rotation(rotation)
        self.save_rotation(self.device, rotation)
        self.refresh_layer_display()

    def on_empty_space_clicked(self):
        self.container.deselect()
        self.container.update()

    def on_keycode_changed(self, code):
        self.set_key(code)

    def rebuild_layers(self):
        # delete old layer labels
        for label in self.layer_buttons:
            label.hide()
            label.deleteLater()
        self.layer_buttons = []

        # create new layer labels
        for x in range(self.keyboard.layers):
            btn = SquareButton(str(x))
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setRelSize(1.667)
            btn.setCheckable(True)
            btn.clicked.connect(lambda state, idx=x: self.switch_layer(idx))
            self.layout_layers.addWidget(btn)
            self.layer_buttons.append(btn)
        for x in range(0,2):
            btn = SquareButton("-") if x else SquareButton("+")
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setCheckable(False)
            btn.clicked.connect(lambda state, idx=x: self.adjust_size(idx))
            self.layout_size.addWidget(btn)
            self.layer_buttons.append(btn)

    def adjust_size(self, minus):
        if minus:
            self.container.set_scale(self.container.get_scale() - 0.1)
        else:
            self.container.set_scale(self.container.get_scale() + 0.1)
        self.refresh_layer_display()

    def rebuild(self, device):
        super().rebuild(device)
        if self.valid():
            self.keyboard = device.keyboard

            # get number of layers
            self.rebuild_layers()

            self.container.set_keys(self.keyboard.keys, self.keyboard.encoders)
            self.container.set_rotation(self.load_rotation(device))

            self.current_layer = 0
            self.on_layout_changed()

            self.tabbed_keycodes.recreate_keycode_buttons()
            TabbedKeycodes.tray.recreate_keycode_buttons()
            self.refresh_layer_display()
        self.container.setEnabled(self.valid())

    def valid(self):
        return isinstance(self.device, VialKeyboard)

    def save_layout(self):
        return self.keyboard.save_layout()

    def restore_layout(self, data):
        if json.loads(data.decode("utf-8")).get("uid") != self.keyboard.keyboard_id:
            ret = QMessageBox.question(self.widget(), "",
                                       tr("KeymapEditor", "Saved keymap belongs to a different keyboard,"
                                                          " are you sure you want to continue?"),
                                       QMessageBox.Yes | QMessageBox.No)
            if ret != QMessageBox.Yes:
                return
        warnings = self.keyboard.restore_layout(data)
        self.refresh_layer_display()
        if warnings:
            QMessageBox.warning(self.widget(), "",
                                tr("KeymapEditor", "Some of the saved layout could not be stored on this "
                                                   "keyboard and was skipped:") + "\n\n" +
                                "\n".join(warnings[:20]) + ("\n..." if len(warnings) > 20 else ""))

    def on_any_keycode(self):
        if self.container.active_key is None:
            return
        current_code = self.code_for_widget(self.container.active_key)
        if self.container.active_mask:
            kc = Keycode.find_inner_keycode(current_code)
            current_code = kc.qmk_id

        self.dlg = AnyKeycodeDialog(current_code)
        self.dlg.finished.connect(self.on_dlg_finished)
        self.dlg.setModal(True)
        self.dlg.show()

    def on_dlg_finished(self, res):
        if res > 0:
            self.on_keycode_changed(self.dlg.value)

    def code_for_widget(self, widget):
        if widget.desc.row is not None:
            return self.keyboard.layout[(self.current_layer, widget.desc.row, widget.desc.col)]
        else:
            return self.keyboard.encoder_layout[(self.current_layer, widget.desc.encoder_idx,
                                                 widget.desc.encoder_dir)]

    def refresh_layer_display(self):
        """ Refresh text on key widgets to display data corresponding to current layer """

        self.container.update_layout()

        for idx, btn in enumerate(self.layer_buttons):
            btn.setEnabled(idx != self.current_layer)
            btn.setChecked(idx == self.current_layer)

        for widget in self.container.widgets:
            code = self.code_for_widget(widget)
            KeycodeDisplay.display_keycode(widget, code)
        self.container.update()
        self.container.updateGeometry()

    def switch_layer(self, idx):
        self.container.deselect()
        self.current_layer = idx
        self.refresh_layer_display()

    def set_key(self, keycode):
        """ Change currently selected key to provided keycode """

        if self.container.active_key is None:
            return

        try:
            if isinstance(self.container.active_key, EncoderWidget):
                self.set_key_encoder(keycode)
            else:
                self.set_key_matrix(keycode)
        except KeycodeNotSupported as e:
            QMessageBox.warning(self.widget(), "", str(e))
            self.refresh_layer_display()
            return

        self.container.select_next()

    def set_key_encoder(self, keycode):
        l, i, d = self.current_layer, self.container.active_key.desc.encoder_idx,\
                            self.container.active_key.desc.encoder_dir

        # if masked, ensure that this is a byte-sized keycode
        if self.container.active_mask:
            if not Keycode.is_basic(keycode):
                return
            kc = Keycode.find_outer_keycode(self.keyboard.encoder_layout[(l, i, d)])
            if kc is None:
                return
            keycode = kc.qmk_id.replace("(kc)", "({})".format(keycode))

        self.keyboard.set_encoder(l, i, d, keycode)
        self.refresh_layer_display()

    def set_key_matrix(self, keycode):
        l, r, c = self.current_layer, self.container.active_key.desc.row, self.container.active_key.desc.col

        if r >= 0 and c >= 0:
            # if masked, ensure that this is a byte-sized keycode
            if self.container.active_mask:
                if not Keycode.is_basic(keycode):
                    return
                kc = Keycode.find_outer_keycode(self.keyboard.layout[(l, r, c)])
                if kc is None:
                    return
                keycode = kc.qmk_id.replace("(kc)", "({})".format(keycode))

            self.keyboard.set_key(l, r, c, keycode)
            self.refresh_layer_display()

    def on_key_clicked(self):
        """ Called when a key on the keyboard widget is clicked """
        self.refresh_layer_display()
        if self.container.active_mask:
            self.tabbed_keycodes.set_keycode_filter(keycode_filter_masked)
        else:
            self.tabbed_keycodes.set_keycode_filter(None)

    def on_key_deselected(self):
        self.tabbed_keycodes.set_keycode_filter(None)

    def on_layout_changed(self):
        if self.keyboard is None:
            return

        self.refresh_layer_display()
        self.keyboard.set_layout_options(self.layout_editor.pack())

    def on_keymap_override(self):
        self.refresh_layer_display()

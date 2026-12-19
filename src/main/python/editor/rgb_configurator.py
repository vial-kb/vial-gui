# SPDX-License-Identifier: GPL-2.0-or-later
from PyQt5 import QtCore
from PyQt5.QtCore import pyqtSignal, QObject
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QWidget, QPushButton, QHBoxLayout, QSizePolicy, QGridLayout, QLabel, QSlider, \
    QComboBox, QColorDialog, QCheckBox, QDialog, QVBoxLayout, QDialogButtonBox, QMessageBox

from editor.basic_editor import BasicEditor
from editor.key_colors_editor import KeyColorsPanel
from protocol.key_colors import KEY_COLORS_EFFECT_ID
from widgets.clickable_label import ClickableLabel
from util import tr
from vial_device import VialKeyboard


class QmkRgblightEffect:

    def __init__(self, idx, name, color_picker):
        self.idx = idx
        self.name = name
        self.color_picker = color_picker


QMK_RGBLIGHT_EFFECTS = [
    QmkRgblightEffect(0, "All Off", False),
    QmkRgblightEffect(1, "Solid Color", True),
    QmkRgblightEffect(2, "Breathing 1", True),
    QmkRgblightEffect(3, "Breathing 2", True),
    QmkRgblightEffect(4, "Breathing 3", True),
    QmkRgblightEffect(5, "Breathing 4", True),
    QmkRgblightEffect(6, "Rainbow Mood 1", False),
    QmkRgblightEffect(7, "Rainbow Mood 2", False),
    QmkRgblightEffect(8, "Rainbow Mood 3", False),
    QmkRgblightEffect(9, "Rainbow Swirl 1", False),
    QmkRgblightEffect(10, "Rainbow Swirl 2", False),
    QmkRgblightEffect(11, "Rainbow Swirl 3", False),
    QmkRgblightEffect(12, "Rainbow Swirl 4", False),
    QmkRgblightEffect(13, "Rainbow Swirl 5", False),
    QmkRgblightEffect(14, "Rainbow Swirl 6", False),
    QmkRgblightEffect(15, "Snake 1", True),
    QmkRgblightEffect(16, "Snake 2", True),
    QmkRgblightEffect(17, "Snake 3", True),
    QmkRgblightEffect(18, "Snake 4", True),
    QmkRgblightEffect(19, "Snake 5", True),
    QmkRgblightEffect(20, "Snake 6", True),
    QmkRgblightEffect(21, "Knight 1", True),
    QmkRgblightEffect(22, "Knight 2", True),
    QmkRgblightEffect(23, "Knight 3", True),
    QmkRgblightEffect(24, "Christmas", True),
    QmkRgblightEffect(25, "Gradient 1", True),
    QmkRgblightEffect(26, "Gradient 2", True),
    QmkRgblightEffect(27, "Gradient 3", True),
    QmkRgblightEffect(28, "Gradient 4", True),
    QmkRgblightEffect(29, "Gradient 5", True),
    QmkRgblightEffect(30, "Gradient 6", True),
    QmkRgblightEffect(31, "Gradient 7", True),
    QmkRgblightEffect(32, "Gradient 8", True),
    QmkRgblightEffect(33, "Gradient 9", True),
    QmkRgblightEffect(34, "Gradient 10", True),
    QmkRgblightEffect(35, "RGB Test", True),
    QmkRgblightEffect(36, "Alternating", True),
]


class VialRGBEffect:

    def __init__(self, idx, name):
        self.idx = idx
        self.name = name


VIALRGB_EFFECTS = [
    VialRGBEffect(0, "Disable"),
    VialRGBEffect(1, "Direct Control (host software)"),
    VialRGBEffect(2, "Solid Color"),
    VialRGBEffect(3, "Alphas Mods"),
    VialRGBEffect(4, "Gradient Up Down"),
    VialRGBEffect(5, "Gradient Left Right"),
    VialRGBEffect(6, "Breathing"),
    VialRGBEffect(7, "Band Sat"),
    VialRGBEffect(8, "Band Val"),
    VialRGBEffect(9, "Band Pinwheel Sat"),
    VialRGBEffect(10, "Band Pinwheel Val"),
    VialRGBEffect(11, "Band Spiral Sat"),
    VialRGBEffect(12, "Band Spiral Val"),
    VialRGBEffect(13, "Cycle All"),
    VialRGBEffect(14, "Cycle Left Right"),
    VialRGBEffect(15, "Cycle Up Down"),
    VialRGBEffect(16, "Rainbow Moving Chevron"),
    VialRGBEffect(17, "Cycle Out In"),
    VialRGBEffect(18, "Cycle Out In Dual"),
    VialRGBEffect(19, "Cycle Pinwheel"),
    VialRGBEffect(20, "Cycle Spiral"),
    VialRGBEffect(21, "Dual Beacon"),
    VialRGBEffect(22, "Rainbow Beacon"),
    VialRGBEffect(23, "Rainbow Pinwheels"),
    VialRGBEffect(24, "Raindrops"),
    VialRGBEffect(25, "Jellybean Raindrops"),
    VialRGBEffect(26, "Hue Breathing"),
    VialRGBEffect(27, "Hue Pendulum"),
    VialRGBEffect(28, "Hue Wave"),
    VialRGBEffect(29, "Typing Heatmap"),
    VialRGBEffect(30, "Digital Rain"),
    VialRGBEffect(31, "Solid Reactive Simple"),
    VialRGBEffect(32, "Solid Reactive"),
    VialRGBEffect(33, "Solid Reactive Wide"),
    VialRGBEffect(34, "Solid Reactive Multiwide"),
    VialRGBEffect(35, "Solid Reactive Cross"),
    VialRGBEffect(36, "Solid Reactive Multicross"),
    VialRGBEffect(37, "Solid Reactive Nexus"),
    VialRGBEffect(38, "Solid Reactive Multinexus"),
    VialRGBEffect(39, "Splash"),
    VialRGBEffect(40, "Multisplash"),
    VialRGBEffect(41, "Solid Splash"),
    VialRGBEffect(42, "Solid Multisplash"),
    VialRGBEffect(43, "Pixel Rain"),
    VialRGBEffect(44, "Pixel Fractal"),
]


class BasicHandler(QObject):

    update = pyqtSignal()

    def __init__(self, container):
        super().__init__()
        self.device = self.keyboard = None
        self.widgets = []

    def set_device(self, device):
        self.device = device
        if self.valid():
            self.keyboard = self.device.keyboard
            self.show()
        else:
            self.hide()

    def show(self):
        for w in self.widgets:
            w.show()

    def hide(self):
        for w in self.widgets:
            w.hide()

    def block_signals(self):
        for w in self.widgets:
            w.blockSignals(True)

    def unblock_signals(self):
        for w in self.widgets:
            w.blockSignals(False)

    def update_from_keyboard(self):
        raise NotImplementedError

    def valid(self):
        raise NotImplementedError


class QmkRgblightHandler(BasicHandler):

    def __init__(self, container):
        super().__init__(container)

        row = container.rowCount()

        self.lbl_underglow_effect = QLabel(tr("RGBConfigurator", "Underglow Effect"))
        container.addWidget(self.lbl_underglow_effect, row, 0)
        self.underglow_effect = QComboBox()
        for ef in QMK_RGBLIGHT_EFFECTS:
            self.underglow_effect.addItem(ef.name)
        container.addWidget(self.underglow_effect, row, 1)

        self.lbl_underglow_brightness = QLabel(tr("RGBConfigurator", "Underglow Brightness"))
        container.addWidget(self.lbl_underglow_brightness, row + 1, 0)
        self.underglow_brightness = QSlider(QtCore.Qt.Horizontal)
        self.underglow_brightness.setMinimum(0)
        self.underglow_brightness.setMaximum(255)
        self.underglow_brightness.valueChanged.connect(self.on_underglow_brightness_changed)
        container.addWidget(self.underglow_brightness, row + 1, 1)

        self.lbl_underglow_color = QLabel(tr("RGBConfigurator", "Underglow Color"))
        container.addWidget(self.lbl_underglow_color, row + 2, 0)
        self.underglow_color = ClickableLabel(" ")
        self.underglow_color.clicked.connect(self.on_underglow_color)
        container.addWidget(self.underglow_color, row + 2, 1)

        self.underglow_effect.currentIndexChanged.connect(self.on_underglow_effect_changed)

        self.widgets = [self.lbl_underglow_effect, self.underglow_effect, self.lbl_underglow_brightness,
                        self.underglow_brightness, self.lbl_underglow_color, self.underglow_color]

    def update_from_keyboard(self):
        if not self.valid():
            return

        self.underglow_brightness.setValue(self.device.keyboard.underglow_brightness)
        self.underglow_effect.setCurrentIndex(self.device.keyboard.underglow_effect)
        self.underglow_color.setStyleSheet("QWidget { background-color: %s}" % self.current_color().name())

    def valid(self):
        return isinstance(self.device, VialKeyboard) and self.device.keyboard.lighting_qmk_rgblight

    def on_underglow_brightness_changed(self, value):
        self.device.keyboard.set_qmk_rgblight_brightness(value)
        self.update.emit()

    def on_underglow_effect_changed(self, index):
        self.lbl_underglow_color.setVisible(QMK_RGBLIGHT_EFFECTS[index].color_picker)
        self.underglow_color.setVisible(QMK_RGBLIGHT_EFFECTS[index].color_picker)

        self.device.keyboard.set_qmk_rgblight_effect(index)

    def on_underglow_color(self):
        self.dlg_color = QColorDialog()
        self.dlg_color.setModal(True)
        self.dlg_color.finished.connect(self.on_underglow_color_finished)
        self.dlg_color.setCurrentColor(self.current_color())
        self.dlg_color.show()

    def on_underglow_color_finished(self):
        color = self.dlg_color.selectedColor()
        if not color.isValid():
            return
        self.underglow_color.setStyleSheet("QWidget { background-color: %s}" % color.name())
        h, s, v, a = color.getHsvF()
        if h < 0:
            h = 0
        self.device.keyboard.set_qmk_rgblight_color(int(255 * h), int(255 * s), int(255 * v))
        self.update.emit()

    def current_color(self):
        return QColor.fromHsvF(self.device.keyboard.underglow_color[0] / 255.0,
                               self.device.keyboard.underglow_color[1] / 255.0,
                               self.device.keyboard.underglow_brightness / 255.0)


class QmkBacklightHandler(BasicHandler):

    def __init__(self, container):
        super().__init__(container)

        row = container.rowCount()

        self.lbl_backlight_brightness = QLabel(tr("RGBConfigurator", "Backlight Brightness"))
        container.addWidget(self.lbl_backlight_brightness, row, 0)
        self.backlight_brightness = QSlider(QtCore.Qt.Horizontal)
        self.backlight_brightness.setMinimum(0)
        self.backlight_brightness.setMaximum(255)
        self.backlight_brightness.valueChanged.connect(self.on_backlight_brightness_changed)
        container.addWidget(self.backlight_brightness, row, 1)

        self.lbl_backlight_breathing = QLabel(tr("RGBConfigurator", "Backlight Breathing"))
        container.addWidget(self.lbl_backlight_breathing, row + 1, 0)
        self.backlight_breathing = QCheckBox()
        self.backlight_breathing.stateChanged.connect(self.on_backlight_breathing_changed)
        container.addWidget(self.backlight_breathing, row + 1, 1)

        self.widgets = [self.lbl_backlight_brightness, self.backlight_brightness, self.lbl_backlight_breathing,
                        self.backlight_breathing]

    def update_from_keyboard(self):
        if not self.valid():
            return

        self.backlight_brightness.setValue(self.device.keyboard.backlight_brightness)
        self.backlight_breathing.setChecked(self.device.keyboard.backlight_effect == 1)

    def valid(self):
        return isinstance(self.device, VialKeyboard) and self.device.keyboard.lighting_qmk_backlight

    def on_backlight_brightness_changed(self, value):
        self.device.keyboard.set_qmk_backlight_brightness(value)

    def on_backlight_breathing_changed(self, checked):
        self.device.keyboard.set_qmk_backlight_effect(int(checked))


class VialRGBHandler(BasicHandler):

    def __init__(self, container):
        super().__init__(container)

        row = container.rowCount()

        self.lbl_rgb_effect = QLabel(tr("RGBConfigurator", "RGB Effect"))
        container.addWidget(self.lbl_rgb_effect, row, 0)
        self.rgb_effect = QComboBox()
        self.rgb_effect.addItem("0")
        self.rgb_effect.addItem("1")
        self.rgb_effect.addItem("2")
        self.rgb_effect.addItem("3")
        self.rgb_effect.currentIndexChanged.connect(self.on_rgb_effect_changed)
        container.addWidget(self.rgb_effect, row, 1)

        self.lbl_rgb_color = QLabel(tr("RGBConfigurator", "RGB Color"))
        container.addWidget(self.lbl_rgb_color, row + 1, 0)
        self.rgb_color = ClickableLabel(" ")
        self.rgb_color.clicked.connect(self.on_rgb_color)
        container.addWidget(self.rgb_color, row + 1, 1)

        self.lbl_rgb_brightness = QLabel(tr("RGBConfigurator", "RGB Brightness"))
        container.addWidget(self.lbl_rgb_brightness, row + 2, 0)
        self.rgb_brightness = QSlider(QtCore.Qt.Horizontal)
        self.rgb_brightness.setMinimum(0)
        self.rgb_brightness.setMaximum(255)
        self.rgb_brightness.valueChanged.connect(self.on_rgb_brightness_changed)
        container.addWidget(self.rgb_brightness, row + 2, 1)

        self.lbl_rgb_speed = QLabel(tr("RGBConfigurator", "RGB Speed"))
        container.addWidget(self.lbl_rgb_speed, row + 3, 0)
        self.rgb_speed = QSlider(QtCore.Qt.Horizontal)
        self.rgb_speed.setMinimum(0)
        self.rgb_speed.setMaximum(255)
        self.rgb_speed.valueChanged.connect(self.on_rgb_speed_changed)
        container.addWidget(self.rgb_speed, row + 3, 1)

        self.widgets = [self.lbl_rgb_effect, self.rgb_effect, self.lbl_rgb_brightness, self.rgb_brightness,
                        self.lbl_rgb_color, self.rgb_color, self.lbl_rgb_speed, self.rgb_speed]

        self.effects = []

    def on_rgb_brightness_changed(self, value):
        self.keyboard.set_vialrgb_brightness(value)

    def on_rgb_speed_changed(self, value):
        self.keyboard.set_vialrgb_speed(value)

    def on_rgb_effect_changed(self, index):
        if index < 0 or index >= len(self.effects):
            return
        idx = self.effects[index].idx
        try:
            if idx == KEY_COLORS_EFFECT_ID:
                # per-key colours are their own effect in the key_colors module, not a VialRGB mode
                self.keyboard.key_colors_activate(full_brightness=True)
            else:
                self.keyboard.key_colors_active = False
                self.keyboard.set_vialrgb_mode(idx)
        except RuntimeError as e:
            QMessageBox.warning(None, "", str(e))
        # refresh the tab: shows/hides the per-key page and the colour/brightness/speed controls
        self.update.emit()

    def direct_per_key(self):
        return self.valid() and getattr(self.keyboard, "key_colors_active", False)

    def show(self):
        super().show()
        self.update_visibility()

    def update_visibility(self):
        # the per-key page sets colour and brightness itself, so these would only conflict
        direct = self.direct_per_key()
        for w in (self.lbl_rgb_color, self.rgb_color, self.lbl_rgb_brightness, self.rgb_brightness,
                  self.lbl_rgb_speed, self.rgb_speed):
            w.setVisible(not direct)

    def on_rgb_color(self):
        self.dlg_color = QColorDialog()
        self.dlg_color.setModal(True)
        self.dlg_color.finished.connect(self.on_rgb_color_finished)
        self.dlg_color.setCurrentColor(self.current_color())
        self.dlg_color.show()

    def on_rgb_color_finished(self):
        color = self.dlg_color.selectedColor()
        if not color.isValid():
            return
        self.rgb_color.setStyleSheet("QWidget { background-color: %s}" % color.name())
        h, s, v, a = color.getHsvF()
        if h < 0:
            h = 0
        self.keyboard.set_vialrgb_color(int(255 * h), int(255 * s), self.keyboard.rgb_hsv[2])
        self.update.emit()

    def current_color(self):
        return QColor.fromHsvF(self.keyboard.rgb_hsv[0] / 255.0,
                               self.keyboard.rgb_hsv[1] / 255.0,
                               1.0)

    def rebuild_effects(self):
        self.effects = []
        for effect in VIALRGB_EFFECTS:
            if effect.idx in self.keyboard.rgb_supported_effects:
                self.effects.append(effect)
        if getattr(self.keyboard, "key_colors_supported", False):
            # right after "Disable", so it's easy to find
            pos = 1 if self.effects and self.effects[0].idx == 0 else 0
            self.effects.insert(pos, VialRGBEffect(KEY_COLORS_EFFECT_ID, "Direct Per-Key Control"))

        self.rgb_effect.clear()
        for effect in self.effects:
            self.rgb_effect.addItem(effect.name)

    def update_from_keyboard(self):
        if not self.valid():
            return

        self.rebuild_effects()
        current = KEY_COLORS_EFFECT_ID if self.direct_per_key() else self.keyboard.rgb_mode
        for x, effect in enumerate(self.effects):
            if effect.idx == current:
                self.rgb_effect.setCurrentIndex(x)
                break
        self.update_visibility()
        self.rgb_brightness.setMaximum(self.keyboard.rgb_maximum_brightness)
        self.rgb_brightness.setValue(self.keyboard.rgb_hsv[2])
        self.rgb_speed.setValue(self.keyboard.rgb_speed)
        self.rgb_color.setStyleSheet("QWidget { background-color: %s}" % self.current_color().name())

    def valid(self):
        return isinstance(self.device, VialKeyboard) and self.device.keyboard.lighting_vialrgb


class SdcxKeyColorDialog(QDialog):
    """ Per-key colours of an SDCX keypad, one swatch per pad key """

    def __init__(self, keyboard):
        super().__init__()
        self.keyboard = keyboard
        self.setWindowTitle(tr("RGBConfigurator", "Key colours"))

        layout = QVBoxLayout()
        layout.addWidget(QLabel(tr("RGBConfigurator", "Click a key to choose its colour. Colours show in the "
                                                      "per-key colour effect.")))
        grid = QGridLayout()
        model = keyboard.model
        self.swatches = []
        for idx, slot in enumerate(model.pad_slots(keyboard.slot_map_name)):
            row, col = divmod(idx, model.pad_cols)
            sw = ClickableLabel()
            sw.setMinimumSize(48, 48)
            sw.setAlignment(QtCore.Qt.AlignCenter)
            sw.setText(str(idx + 1))
            sw.clicked.connect(lambda s=slot, w=sw: self.on_swatch(s, w))
            grid.addWidget(sw, row, col)
            self.swatches.append((slot, sw))
            self.paint(slot, sw)
        layout.addLayout(grid)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setLayout(layout)

    def color_of(self, slot):
        colors = self.keyboard.colors
        r, g, b = colors[slot] if slot < len(colors) else (0, 0, 0)
        return QColor(r, g, b)

    def paint(self, slot, sw):
        c = self.color_of(slot)
        text = "#000000" if c.lightness() > 128 else "#ffffff"
        sw.setStyleSheet("QLabel {{ background-color: {}; color: {}; border: 1px solid #888; }}"
                         .format(c.name(), text))

    def on_swatch(self, slot, sw):
        color = QColorDialog.getColor(self.color_of(slot), self)
        if not color.isValid():
            return
        self.keyboard.set_sdcx_key_color(slot, (color.red(), color.green(), color.blue()))
        self.paint(slot, sw)


class SdcxLightingHandler(BasicHandler):
    """ Lighting of an SDCX keypad: effect, brightness, speed, direction, colour, per-key colours """

    def __init__(self, container):
        super().__init__(container)

        row = container.rowCount()

        self.lbl_effect = QLabel(tr("RGBConfigurator", "Effect"))
        container.addWidget(self.lbl_effect, row, 0)
        self.effect = QComboBox()
        self.effect.currentIndexChanged.connect(self.on_effect_changed)
        container.addWidget(self.effect, row, 1)

        self.lbl_brightness = QLabel(tr("RGBConfigurator", "Brightness"))
        container.addWidget(self.lbl_brightness, row + 1, 0)
        self.brightness = QSlider(QtCore.Qt.Horizontal)
        self.brightness.setPageStep(1)
        self.brightness.valueChanged.connect(lambda v: self.push(brightness=v))
        container.addWidget(self.brightness, row + 1, 1)

        self.lbl_speed = QLabel(tr("RGBConfigurator", "Speed"))
        container.addWidget(self.lbl_speed, row + 2, 0)
        self.speed = QSlider(QtCore.Qt.Horizontal)
        self.speed.setPageStep(1)
        self.speed.valueChanged.connect(lambda v: self.push(speed=v))
        container.addWidget(self.speed, row + 2, 1)

        self.lbl_direction = QLabel(tr("RGBConfigurator", "Reverse direction"))
        container.addWidget(self.lbl_direction, row + 3, 0)
        self.direction = QCheckBox()
        self.direction.stateChanged.connect(lambda st: self.push(direction=1 if st else 0))
        container.addWidget(self.direction, row + 3, 1)

        self.lbl_fixed = QLabel(tr("RGBConfigurator", "Fixed colour"))
        container.addWidget(self.lbl_fixed, row + 4, 0)
        self.fixed = QCheckBox()
        self.fixed.stateChanged.connect(self.on_fixed_changed)
        container.addWidget(self.fixed, row + 4, 1)

        self.lbl_color = QLabel(tr("RGBConfigurator", "Colour"))
        container.addWidget(self.lbl_color, row + 5, 0)
        self.color = ClickableLabel(" ")
        self.color.clicked.connect(self.on_color)
        container.addWidget(self.color, row + 5, 1)

        self.lbl_keys = QLabel(tr("RGBConfigurator", "Key colours"))
        container.addWidget(self.lbl_keys, row + 6, 0)
        self.btn_keys = QPushButton(tr("RGBConfigurator", "Edit key colours..."))
        self.btn_keys.clicked.connect(self.on_key_colors)
        container.addWidget(self.btn_keys, row + 6, 1)

        self.widgets = [self.lbl_effect, self.effect, self.lbl_brightness, self.brightness,
                        self.lbl_speed, self.speed, self.lbl_direction, self.direction,
                        self.lbl_fixed, self.fixed, self.lbl_color, self.color,
                        self.lbl_keys, self.btn_keys]

    def valid(self):
        return isinstance(self.device, VialKeyboard) and getattr(self.device.keyboard, "lighting_sdcx", False)

    def show(self):
        super().show()
        self.update_visibility()

    def current_effect(self):
        return self.keyboard.model.effect(self.keyboard.light.mode)

    def update_visibility(self):
        if not self.valid():
            return
        e = self.current_effect()
        fixed = bool(self.keyboard.light.fixed_color)
        for widgets, visible in [
            ((self.lbl_brightness, self.brightness), e is None or e.brightness),
            ((self.lbl_speed, self.speed), e is None or e.speed),
            ((self.lbl_direction, self.direction), e is None or e.direction),
            ((self.lbl_fixed, self.fixed), e is None or e.color),
            ((self.lbl_color, self.color), (e is None or e.color) and fixed),
        ]:
            for w in widgets:
                w.setVisible(bool(visible))

    def update_from_keyboard(self):
        if not self.valid():
            return
        kb = self.keyboard
        light = kb.light

        self.effect.clear()
        for e in kb.model.effects:
            self.effect.addItem(tr("RGBConfigurator", e.name), e.value)
        idx = self.effect.findData(light.mode)
        if idx < 0:
            self.effect.addItem("Effect {}".format(light.mode), light.mode)
            idx = self.effect.count() - 1
        self.effect.setCurrentIndex(idx)

        self.brightness.setMaximum(kb.model.brightness_levels - 1)
        self.brightness.setValue(light.brightness)
        self.speed.setMaximum(kb.model.speed_levels - 1)
        self.speed.setValue(light.speed)
        self.direction.setChecked(bool(light.direction))
        self.fixed.setChecked(bool(light.fixed_color))
        self.color.setStyleSheet("QWidget { background-color: %s}" % self.current_color().name())
        self.update_visibility()

    def current_color(self):
        light = self.keyboard.light
        return QColor.fromHsvF(light.h / 255.0, light.s / 255.0, max(light.v, 40) / 255.0)

    def push(self, **fields):
        self.keyboard.set_sdcx_light(**fields)

    def on_effect_changed(self, index):
        mode = self.effect.itemData(index)
        if mode is None or mode == self.keyboard.light.mode:
            return
        self.keyboard.set_sdcx_effect(mode)
        self.update.emit()

    def on_fixed_changed(self, state):
        self.push(fixed_color=1 if state else 0)
        self.update_visibility()

    def on_color(self):
        self.dlg_color = QColorDialog()
        self.dlg_color.setModal(True)
        self.dlg_color.finished.connect(self.on_color_finished)
        self.dlg_color.setCurrentColor(self.current_color())
        self.dlg_color.show()

    def on_color_finished(self):
        color = self.dlg_color.selectedColor()
        if not color.isValid():
            return
        h, s, v, a = color.getHsvF()
        if h < 0:
            h = 0
        self.push(h=int(255 * h), s=int(255 * s), v=int(255 * v))
        self.color.setStyleSheet("QWidget { background-color: %s}" % self.current_color().name())

    def on_key_colors(self):
        self.dlg_keys = SdcxKeyColorDialog(self.keyboard)
        self.dlg_keys.setModal(True)
        self.dlg_keys.show()


class RGBConfigurator(BasicEditor):

    def __init__(self, layout_editor=None):
        super().__init__()

        self.addStretch()

        w = QWidget()
        w.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)
        self.container = QGridLayout()
        w.setLayout(self.container)
        self.addWidget(w)
        self.setAlignment(w, QtCore.Qt.AlignHCenter)

        self.handler_backlight = QmkBacklightHandler(self.container)
        self.handler_backlight.update.connect(self.update_from_keyboard)
        self.handler_rgblight = QmkRgblightHandler(self.container)
        self.handler_rgblight.update.connect(self.update_from_keyboard)
        self.handler_vialrgb = VialRGBHandler(self.container)
        self.handler_vialrgb.update.connect(self.update_from_keyboard)
        self.handler_sdcx = SdcxLightingHandler(self.container)
        self.handler_sdcx.update.connect(self.update_from_keyboard)
        self.handlers = [self.handler_backlight, self.handler_rgblight, self.handler_vialrgb, self.handler_sdcx]

        # "Direct Per-Key Control": per-key colour editor, shown in place of the colour/brightness/speed controls
        self.key_colors_panel = KeyColorsPanel(layout_editor)
        self.key_colors_panel.hide()
        self.addWidget(self.key_colors_panel, 1)

        self.addStretch()
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.save_btn = QPushButton(tr("RGBConfigurator", "Save"))
        buttons.addWidget(self.save_btn)
        self.save_btn.clicked.connect(self.on_save)
        self.addLayout(buttons)

    def on_save(self):
        # per-key colours are saved separately from the effect / brightness settings
        if self.key_colors_panel.isVisible() or self.key_colors_panel.dirty:
            if not self.key_colors_panel.commit():
                return
        self.device.keyboard.save_rgb()

    def key_colors_available(self):
        return isinstance(self.device, VialKeyboard) and self.device.keyboard.lighting_vialrgb \
               and getattr(self.device.keyboard, "key_colors_supported", False)

    def update_key_colors_panel(self):
        show = self.key_colors_available() and self.device.keyboard.key_colors_active \
               and self.key_colors_panel.device is self.device
        self.key_colors_panel.setVisible(bool(show))
        if show:
            self.key_colors_panel.reload_rotation()
            self.key_colors_panel.ensure_loaded()
            self.key_colors_panel.refresh()

    def activate(self):
        # the Keymap tab may have rotated the layout meanwhile
        if self.key_colors_panel.isVisible():
            self.key_colors_panel.reload_rotation()
            self.key_colors_panel.refresh()

    def valid(self):
        return isinstance(self.device, VialKeyboard) and \
               (self.device.keyboard.lighting_qmk_rgblight or self.device.keyboard.lighting_qmk_backlight
                or self.device.keyboard.lighting_vialrgb or getattr(self.device.keyboard, "lighting_sdcx", False))

    def block_signals(self):
        for h in self.handlers:
            h.block_signals()

    def unblock_signals(self):
        for h in self.handlers:
            h.unblock_signals()

    def update_from_keyboard(self):
        self.device.keyboard.reload_rgb()

        self.block_signals()

        for h in self.handlers:
            h.update_from_keyboard()

        self.unblock_signals()
        self.update_key_colors_panel()

    def rebuild(self, device):
        super().rebuild(device)

        for h in self.handlers:
            h.set_device(device)

        if not self.valid():
            return

        # SDCX keypads store lighting changes immediately; there is nothing to save
        self.save_btn.setVisible(not getattr(self.device.keyboard, "lighting_sdcx", False))

        self.update_from_keyboard()

        # per-key colour page: needs the key_colors status read by update_from_keyboard above
        self.key_colors_panel.set_device(self.device if self.key_colors_available() else None)
        self.update_key_colors_panel()

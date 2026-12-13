# SPDX-License-Identifier: GPL-2.0-or-later
"""
Settings of an SDCX keypad that have no place elsewhere in Vial: profile,
slot numbering, auto sleep, and the two resets.
"""
from PyQt5 import QtCore
from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QWidget, QGridLayout, QLabel, QComboBox, QPushButton, QSpinBox, QHBoxLayout, \
    QMessageBox, QSizePolicy

from editor.basic_editor import BasicEditor
from util import tr
from vial_device import VialKeyboard


class SdcxDeviceEditor(BasicEditor):

    # the keymap or macros changed underneath the other editors
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.keyboard = None

        self.addStretch()
        w = QWidget()
        # Minimum vertically, so multi-line labels are never squeezed
        w.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Minimum)
        grid = QGridLayout()
        w.setLayout(grid)
        self.addWidget(w)
        self.setAlignment(w, QtCore.Qt.AlignHCenter)

        row = 0
        self.lbl_info = QLabel()
        self.lbl_info.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        grid.addWidget(self.lbl_info, row, 0, 1, 3)

        row += 1
        grid.addWidget(QLabel(tr("SdcxDevice", "Profile")), row, 0)
        self.profile = QComboBox()
        self.profile.currentIndexChanged.connect(self.on_profile)
        grid.addWidget(self.profile, row, 1)

        row += 1
        grid.addWidget(QLabel(tr("SdcxDevice", "Slot numbering")), row, 0)
        self.slot_map = QComboBox()
        self.slot_map.currentIndexChanged.connect(self.on_slot_map)
        grid.addWidget(self.slot_map, row, 1)
        self.btn_detect = QPushButton(tr("SdcxDevice", "Check..."))
        self.btn_detect.clicked.connect(self.on_detect)
        grid.addWidget(self.btn_detect, row, 2)

        row += 1
        self.lbl_slot_map = QLabel()
        self.lbl_slot_map.setWordWrap(True)
        self.lbl_slot_map.setMaximumWidth(520)
        grid.addWidget(self.lbl_slot_map, row, 0, 1, 3)

        row += 1
        grid.addWidget(QLabel(tr("SdcxDevice", "Auto sleep")), row, 0)
        self.sleep = QSpinBox()
        self.sleep.setRange(0, 60)
        self.sleep.setSuffix(tr("SdcxDevice", " min"))
        self.sleep.setSpecialValueText(tr("SdcxDevice", "never"))
        grid.addWidget(self.sleep, row, 1)
        btn_sleep = QPushButton(tr("SdcxDevice", "Apply"))
        btn_sleep.clicked.connect(self.on_sleep)
        grid.addWidget(btn_sleep, row, 2)

        row += 1
        resets = QHBoxLayout()
        btn_macros = QPushButton(tr("SdcxDevice", "Erase all macros..."))
        btn_macros.clicked.connect(self.on_reset_macros)
        resets.addWidget(btn_macros)
        btn_factory = QPushButton(tr("SdcxDevice", "Factory reset..."))
        btn_factory.clicked.connect(self.on_factory_reset)
        resets.addWidget(btn_factory)
        grid.addLayout(resets, row, 0, 1, 3)

        row += 1
        note = QLabel(tr("SdcxDevice",
                         "This keypad runs its vendor firmware; Vial talks to it through a translation layer.\n"
                         "Layer keys, tap dance, combos, key overrides, QMK settings and the matrix tester\n"
                         "have no equivalent on it and are not shown."))
        note.setStyleSheet("QLabel { color: gray; }")
        note.setMinimumHeight(note.sizeHint().height())
        grid.addWidget(note, row, 0, 1, 3)
        self.addStretch()

    def valid(self):
        return isinstance(self.device, VialKeyboard) and getattr(self.device.keyboard, "is_sdcx", False)

    def rebuild(self, device):
        super().rebuild(device)
        if not self.valid():
            return
        self.keyboard = device.keyboard
        self.refresh()

    def refresh(self):
        kb = self.keyboard
        cfg = kb.config
        self.lbl_info.setText(
            "{}  ({:04X}:{:04X})\nFirmware {:04X}, protocol {}, serial {}\n{} profile{}, {} layer{}".format(
                kb.model.name, kb.vid, kb.pid, cfg.firmware, cfg.protocol_version, cfg.serial or "-",
                cfg.profile_count, "" if cfg.profile_count == 1 else "s",
                cfg.layer_count, "" if cfg.layer_count == 1 else "s"))
        self.lbl_info.setMinimumHeight(self.lbl_info.sizeHint().height())

        for combo in (self.profile, self.slot_map):
            combo.blockSignals(True)
            combo.clear()
        for p in range(cfg.profile_count):
            self.profile.addItem(tr("SdcxDevice", "Profile {}").format(p + 1), p)
        self.profile.setCurrentIndex(min(cfg.profile, cfg.profile_count - 1))
        self.profile.setEnabled(cfg.profile_count > 1)

        for name in kb.model.slot_maps:
            label = name + (tr("SdcxDevice", " (default)") if name == kb.model.default_slot_map else "")
            self.slot_map.addItem(label, name)
        self.slot_map.setCurrentIndex(self.slot_map.findData(kb.slot_map_name))
        self.slot_map.setEnabled(len(kb.model.slot_maps) > 1)
        self.btn_detect.setEnabled(len(kb.model.slot_maps) > 1)
        self.lbl_slot_map.setText(kb.slot_map.description)
        for combo in (self.profile, self.slot_map):
            combo.blockSignals(False)

        self.sleep.setValue(min(60, cfg.auto_sleep // 60))

    # --------------------------------------------------------------- actions

    def on_profile(self, index):
        p = self.profile.itemData(index)
        if p is None or p == self.keyboard.config.profile:
            return
        self.keyboard.set_profile(p)
        self.changed.emit()

    def apply_slot_map(self, name):
        self.keyboard.set_slot_map(name)
        if hasattr(self.device, "save_slot_map"):
            self.device.save_slot_map(name)
        self.refresh()
        self.changed.emit()

    def on_slot_map(self, index):
        name = self.slot_map.itemData(index)
        if name is None or name == self.keyboard.slot_map_name:
            return
        self.apply_slot_map(name)

    def on_detect(self):
        scores, best = self.keyboard.score_slot_maps()
        lines = ["{}: {}/{} dial slots hold a media key, {}/{} keys hold something else".format(
            s["name"], s["dial_hit"], s["dial_slots"], s["pad_hit"], s["pad_slots"]) for s in scores]
        if best:
            text = "\n".join(lines) + "\n\n" + tr("SdcxDevice", "This points at \"{}\". Use it?").format(best)
            ret = QMessageBox.question(self.parentWidget(), "", text, QMessageBox.Yes | QMessageBox.No)
            if ret == QMessageBox.Yes and best != self.keyboard.slot_map_name:
                self.apply_slot_map(best)
        else:
            text = "\n".join(lines) + "\n\n" + tr(
                "SdcxDevice", "Neither numbering stands out. That usually means the dials were already rebound "
                              "away from volume. Pick one, bind a key, press it: if the wrong thing happens, "
                              "switch.")
            QMessageBox.information(self.parentWidget(), "", text)

    def on_sleep(self):
        self.keyboard.set_auto_sleep(self.sleep.value() * 60)

    def on_reset_macros(self):
        ret = QMessageBox.question(self.parentWidget(), "", tr("SdcxDevice", "Erase every macro on the keypad?"),
                                   QMessageBox.Yes | QMessageBox.No)
        if ret == QMessageBox.Yes:
            self.keyboard.reset_macros()
            self.changed.emit()

    def on_factory_reset(self):
        ret = QMessageBox.question(self.parentWidget(), "",
                                   tr("SdcxDevice", "Restore the keypad's factory defaults? Every binding, macro "
                                                    "and lighting setting in every profile is lost.\n\n"
                                                    "Use File > Save current layout first if you may want them "
                                                    "back."),
                                   QMessageBox.Yes | QMessageBox.No)
        if ret == QMessageBox.Yes:
            self.keyboard.factory_reset()
            self.refresh()
            self.changed.emit()

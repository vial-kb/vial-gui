# SPDX-License-Identifier: GPL-2.0-or-later
from PyQt5.QtCore import QPoint
from PyQt5.QtWidgets import QMessageBox
from pytestqt.qt_compat import qt_api

from main_window import MainWindow
from widgets.square_button import SquareButton

from test.sdcx_fake import FakeSdcxFirmware, FakeHidDevice
from test.test_gui import FakeAppctx, all_mw

VENDOR_PATH = b"/dev/hidraw-sdcx-vendor"


def sdcx_enumerate():
    base = {"vendor_id": 0x36AE, "product_id": 0x2475, "serial_number": "",
            "manufacturer_string": "SDCX", "product_string": "k16_n3"}
    return [
        # the ordinary keyboard interface: must not be picked
        dict(base, usage_page=0x01, usage=0x06, path=b"/dev/hidraw-sdcx-kbd"),
        # the vendor interface, listed twice as hidapi does for multi-usage interfaces
        dict(base, usage_page=0xFF00, usage=0x02, path=VENDOR_PATH),
        dict(base, usage_page=0xFF00, usage=0x02, path=VENDOR_PATH),
    ]


class SdcxMockDevice(FakeHidDevice):

    fw = None

    def __init__(self):
        super().__init__(SdcxMockDevice.fw)

    def open_path(self, path):
        assert path == VENDOR_PATH


def prepare(qtbot, fw=None):
    import hidraw as hid

    fw = fw or FakeSdcxFirmware()
    SdcxMockDevice.fw = fw
    hid.enumerate = sdcx_enumerate
    hid.device = SdcxMockDevice

    mw = MainWindow(FakeAppctx())
    qtbot.addWidget(mw)
    mw.show()
    all_mw.append(mw)
    return mw, fw


def tab_names(tabs):
    return [tabs.tabText(i) for i in range(tabs.count())]


def find_key_btn(start, text):
    for w in start.findChildren(SquareButton):
        if w.isVisible() and w.text == text:
            return w
    raise RuntimeError("cannot find a visible key button with text='{}'".format(text))


def click_key(qtbot, mw, idx):
    point = mw.keymap_editor.container.widgets[idx].bbox[0]
    qtbot.mouseClick(mw.keymap_editor.container, qt_api.QtCore.Qt.MouseButton.LeftButton,
                     pos=QPoint(int(point.x()), int(point.y())))


def test_sdcx_detected(qtbot):
    mw, fw = prepare(qtbot)
    assert mw.combobox_devices.count() == 1
    assert mw.combobox_devices.currentText() == "SDCX k16_n3 [SDCX]"

    names = tab_names(mw.tabs)
    for name in ["Keymap", "Macros", "Lighting", "Device"]:
        assert name in names
    for name in ["Layout", "Tap Dance", "Combos", "Key Overrides", "QMK Settings", "Matrix tester",
                 "Firmware updater"]:
        assert name not in names
    assert not mw.security_menu.menuAction().isVisible()

    kb = mw.autorefresh.current_device.keyboard
    assert len(mw.keymap_editor.container.widgets) == 16 + 3 + 6
    assert kb.layout[(0, 0, 0)] == "KC_A"


def test_sdcx_keycode_tabs(qtbot):
    mw, fw = prepare(qtbot)
    names = tab_names(mw.keymap_editor.tabbed_keycodes.all_keycodes)
    assert "Basic" in names
    assert "App, Media and Mouse" in names
    assert "Macro" in names
    assert "User" in names
    assert "Layers" not in names
    assert "Tap Dance" not in names
    assert "MIDI" not in names


def test_sdcx_key_change(qtbot):
    mw, fw = prepare(qtbot)
    click_key(qtbot, mw, 0)
    ak = mw.keymap_editor.tabbed_keycodes.all_keycodes
    ak.setCurrentIndex(0)
    qtbot.mouseClick(find_key_btn(ak, "B"), qt_api.QtCore.Qt.MouseButton.LeftButton)
    assert fw.slots[(0, 0)][0] == (32, 0, 0x05, 0)


def test_sdcx_unsupported_keycode_warns(qtbot, monkeypatch):
    mw, fw = prepare(qtbot)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    click_key(qtbot, mw, 0)
    before = list(fw.slots[(0, 0)])
    mw.keymap_editor.on_keycode_changed("KC_TRNS")
    assert len(warnings) == 1
    assert fw.slots[(0, 0)] == before


def test_sdcx_lighting(qtbot):
    mw, fw = prepare(qtbot)
    h = mw.rgb_configurator.handler_sdcx
    assert h.effect.count() == 6
    assert not mw.rgb_configurator.save_btn.isVisible()
    h.effect.setCurrentIndex(h.effect.findData(2))
    assert fw.light[2] == 2
    h.brightness.setValue(1)
    assert fw.light[3] == 1


def test_sdcx_slot_map_switch(qtbot):
    from test.sdcx_fake import compact_factory
    mw, fw = prepare(qtbot, FakeSdcxFirmware(factory=compact_factory))
    kb = mw.autorefresh.current_device.keyboard
    if kb.slot_map_name != "stride7":
        kb.set_slot_map("stride7")
    editor = mw.sdcx_device
    editor.rebuild(mw.autorefresh.current_device)
    editor.slot_map.setCurrentIndex(editor.slot_map.findData("compact"))
    assert kb.slot_map_name == "compact"
    assert kb.layout[(0, 1, 0)] == "KC_E"
    # leave the saved preference as the default for other tests
    mw.autorefresh.current_device.save_slot_map("stride7")


def test_sdcx_profile_switch(qtbot):
    fw = FakeSdcxFirmware()
    fw.slots[(2, 0)][0] = (48, 0xCD, 0, 0)
    mw, fw = prepare(qtbot, fw)
    editor = mw.sdcx_device
    assert editor.profile.count() == 3
    editor.profile.setCurrentIndex(2)
    assert fw.profile == 2
    assert mw.autorefresh.current_device.keyboard.layout[(0, 0, 0)] == "KC_MPLY"


def test_sdcx_about(qtbot):
    mw, fw = prepare(qtbot)
    mw.about_menu.actions()[0].trigger()
    text = mw.about_dialog.textarea.toPlainText()
    assert "SDCX keypad" in text
    assert "Serial: K16N3TEST0001" in text
    mw.about_dialog.accept()

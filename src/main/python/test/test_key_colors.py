"""
Tests for "Direct Per-Key Control" (key_colors) in the Lighting tab.

A virtual DOIO KB16 / NLOFIN NLKB16-02 answers like the tenzin firmware: VialRGB plus the
key_colors packets (one reply per request).
"""
import json
import os.path
import struct

from PyQt5.QtCore import QPoint, QSettings, Qt
from PyQt5.QtGui import QColor

from protocol.constants import CMD_VIA_KEYMAP_GET_BUFFER, CMD_VIA_LIGHTING_GET_VALUE, CMD_VIA_LIGHTING_SET_VALUE, CMD_VIA_LIGHTING_SAVE, \
    CMD_VIAL_GET_ENCODER, VIALRGB_GET_INFO, VIALRGB_GET_MODE, VIALRGB_GET_SUPPORTED, VIALRGB_SET_MODE
from protocol.key_colors import KEY_COLORS_EFFECT_ID, LOCK_FLAG_CAPS
from test.test_gui import VirtualKeyboard, MockDevice, mock_enumerate, FakeAppctx, all_mw

HERE = os.path.dirname(os.path.realpath(__file__))
VIAL_JSON = os.path.join(HERE, "nlkb16_02_vial.json")

KEY_COLORS_QMK_MODE = 99     # stand-in for RGB_MATRIX_COMMUNITY_MODULE_key_colors
SUPPORTED = [0, 1, 2, 6, 13, 15, 26]
MAX_BRIGHTNESS = 200


class VirtualNLKB16(VirtualKeyboard):

    def __init__(self, kbjson, key_colors=True):
        super().__init__(kbjson)
        self.rows, self.cols, self.layers = 4, 5, 4
        self.keymap = [[[0] * self.cols for _ in range(self.rows)] for _ in range(self.layers)]
        base = [[0x1E, 0x1F, 0x20, 0x21, 0xAE], [0x22, 0x23, 0x24, 0x25, 0x5211],
                [0x26, 0x27, 0x52, 0x28, 0xA8], [0x5223, 0x50, 0x51, 0x4F, 0]]
        self.keymap[0] = [list(r) for r in base]
        self.key_colors = key_colors
        self.leds = 16
        self.colors = [[(0, 0, 0)] * self.leds for _ in range(self.layers)]
        self.colors[0][5] = getattr(self, "preset_color", (0, 0, 0))
        self.blink = [[(0, 0, 0)] * self.leds for _ in range(self.layers)]
        self.flags = [[0] * self.leds for _ in range(self.layers)]
        self.saved = None
        self.rgb_saved = 0
        self.qmk_mode = 15            # some preset ("Cycle Up Down")
        self.enabled = True
        self.speed, self.hsv = 128, (10, 255, 60)

    def vial_cmd(self, msg):
        if msg[1] == CMD_VIAL_GET_ENCODER:
            return struct.pack(">HH", 0x00A9, 0x00AA)
        return super().vial_cmd(msg)

    def vialrgb_mode(self):
        if not self.enabled:
            return 0
        return self.qmk_mode if self.qmk_mode in SUPPORTED else 0   # firmware maps unknown modes to 0

    def process(self, msg):
        msg = bytes(msg)
        if msg[0] == CMD_VIA_LIGHTING_GET_VALUE:
            if msg[1] == VIALRGB_GET_INFO:
                return msg[:2] + struct.pack("<HB", 1, MAX_BRIGHTNESS)
            if msg[1] == VIALRGB_GET_MODE:
                return msg[:2] + struct.pack("<HBBBB", self.vialrgb_mode(), self.speed, *self.hsv)
            if msg[1] == VIALRGB_GET_SUPPORTED:
                gt = struct.unpack_from("<H", msg, 2)[0]
                ids = [x for x in SUPPORTED if x > gt][:15]
                return msg[:2] + b"".join(struct.pack("<H", x) for x in ids) + b"\xFF" * (30 - 2 * len(ids))
        if msg[0] == CMD_VIA_LIGHTING_SET_VALUE and msg[1] == VIALRGB_SET_MODE:
            mode, speed, h, s, v = struct.unpack_from("<HBBBB", msg, 2)
            if mode == 0:
                self.enabled = False
            else:
                self.enabled, self.qmk_mode = True, mode
            self.speed, self.hsv = speed, (h, s, v)
            return msg
        if msg[0] == CMD_VIA_LIGHTING_SAVE:
            self.rgb_saved += 1
            return msg
        if msg[0] == CMD_VIA_KEYMAP_GET_BUFFER:
            offset, size = struct.unpack_from(">HB", msg[1:])
            return msg[0:4] + self.get_keymap_buffer()[offset:offset + size]
        if msg[0] == 0x02 and msg[1] >= 0xA4:
            if not self.key_colors:
                return b"\xFF" + msg[1:]          # id_unhandled
            return self.key_colors_cmd(bytearray(msg))
        return super().process(msg)

    def key_colors_cmd(self, d):
        sub, layer, off, n = d[1], d[2], d[3], d[4]
        if sub == 0xA4:
            self.enabled = True
            if d[2] & 1:
                self.hsv = (self.hsv[0], self.hsv[1], MAX_BRIGHTNESS)
            self.qmk_mode = KEY_COLORS_QMK_MODE
        elif sub in (0xA5, 0xAA):
            table = self.colors if sub == 0xA5 else self.blink
            for i in range(min(n, 9)):
                if off + i < self.leds:
                    table[layer][off + i] = tuple(d[5 + 3 * i:8 + 3 * i])
        elif sub == 0xA6:
            self.saved = ([list(x) for x in self.colors], [list(x) for x in self.blink],
                          [list(x) for x in self.flags])
        elif sub in (0xA7, 0xAB):
            table = self.colors if sub == 0xA7 else self.blink
            n = min(n, 9)
            d[5:] = bytes(27)
            for i in range(n):
                if off + i < self.leds:
                    d[5 + 3 * i:8 + 3 * i] = bytes(table[layer][off + i])
        elif sub == 0xA8:
            self.flags[layer][off] = n
        elif sub == 0xA9:
            d[5:] = bytes(27)
            for i in range(min(n, 27)):
                if off + i < self.leds:
                    d[5 + i] = self.flags[layer][off + i]
        elif sub == 0xAC:
            d[2:] = bytes(30)
            d[2] = 1 if (self.enabled and self.qmk_mode == KEY_COLORS_QMK_MODE) else 0
            d[3], d[4], d[5], d[6] = 0x4B, 1, self.leds, self.layers
        return bytes(d)


def prepare(qtbot, key_colors=True, per_key_active=False):
    import hidraw as hid
    from main_window import MainWindow

    vk = VirtualNLKB16(open(VIAL_JSON).read(), key_colors=key_colors)
    if per_key_active:
        vk.qmk_mode = KEY_COLORS_QMK_MODE
    MockDevice.vk = vk
    hid.enumerate = mock_enumerate
    hid.device = MockDevice

    mw = MainWindow(FakeAppctx())
    qtbot.addWidget(mw)
    mw.show()
    all_mw.append(mw)
    return mw, vk


def open_lighting(mw):
    for i in range(mw.tabs.count()):
        if mw.tabs.tabText(i) == "Lighting":
            mw.tabs.setCurrentIndex(i)
            return mw.rgb_configurator
    raise AssertionError("no Lighting tab")


def select_effect(rgb, name):
    combo = rgb.handler_vialrgb.rgb_effect
    idx = combo.findText(name)
    assert idx >= 0, [combo.itemText(i) for i in range(combo.count())]
    combo.setCurrentIndex(idx)


def key_point(board, led):
    for w in board.widgets:
        if board.led_of.get(w) == led:
            c = w.polygon.boundingRect().center()
            return QPoint(int(c.x() * board.scale), int(c.y() * board.scale))
    raise AssertionError("no key for LED {}".format(led))


def clear_rotation():
    s = QSettings("Vial", "Vial")
    s.remove("rotation/f00dfacedeadbeef")
    s.sync()


def test_effect_list_and_switching(qtbot):
    clear_rotation()
    mw, vk = prepare(qtbot)
    rgb = open_lighting(mw)
    h = rgb.handler_vialrgb
    names = [h.rgb_effect.itemText(i) for i in range(h.rgb_effect.count())]
    assert names[:2] == ["Disable", "Direct Per-Key Control"]
    assert not rgb.key_colors_panel.isVisible()
    assert h.rgb_brightness.isVisible() and h.rgb_speed.isVisible() and h.rgb_color.isVisible()

    select_effect(rgb, "Direct Per-Key Control")
    assert vk.qmk_mode == KEY_COLORS_QMK_MODE and vk.enabled
    assert vk.hsv[2] == MAX_BRIGHTNESS
    assert rgb.key_colors_panel.isVisible()
    assert h.rgb_effect.isVisible()
    assert not h.rgb_brightness.isVisible() and not h.rgb_speed.isVisible() and not h.rgb_color.isVisible()
    assert h.rgb_effect.currentText() == "Direct Per-Key Control"

    select_effect(rgb, "Cycle Up Down")
    assert vk.qmk_mode == 15
    assert not rgb.key_colors_panel.isVisible()
    assert h.rgb_brightness.isVisible()
    mw.close()


def test_no_key_colors_firmware(qtbot):
    mw, vk = prepare(qtbot, key_colors=False)
    rgb = open_lighting(mw)
    h = rgb.handler_vialrgb
    names = [h.rgb_effect.itemText(i) for i in range(h.rgb_effect.count())]
    assert "Direct Per-Key Control" not in names
    assert not rgb.key_colors_panel.isVisible()
    mw.close()


def test_paint_flags_save(qtbot):
    clear_rotation()
    VirtualNLKB16.preset_color = (1, 2, 3)
    mw, vk = prepare(qtbot, per_key_active=True)     # already in per-key mode when Vial starts
    rgb = open_lighting(mw)
    panel = rgb.key_colors_panel
    assert panel.isVisible() and panel.loaded
    assert rgb.handler_vialrgb.rgb_effect.currentText() == "Direct Per-Key Control"
    assert panel.colors[0][5] == QColor(1, 2, 3)
    board = panel.board
    assert len(board.led_of) == 16

    # click one key, pick a palette colour
    qtbot.mouseClick(board, Qt.LeftButton, pos=key_point(board, 0))
    assert board.selected == {0}
    panel.apply_color(QColor("#00ff00"))
    assert vk.colors[0][0] == (0, 255, 0)
    assert panel.dirty

    # ctrl+click adds keys; the colour goes to all of them in one go
    qtbot.mouseClick(board, Qt.LeftButton, Qt.ControlModifier, key_point(board, 1))
    qtbot.mouseClick(board, Qt.LeftButton, Qt.ControlModifier, key_point(board, 2))
    assert board.selected == {0, 1, 2}
    panel.apply_color(QColor("#123456"))
    assert vk.colors[0][0:3] == [(0x12, 0x34, 0x56)] * 3

    # select all + caps-lock flag
    panel.on_select_all()
    assert board.selected == set(range(16))
    panel.chk_caps.setChecked(True)
    assert all(f & LOCK_FLAG_CAPS for f in vk.flags[0])

    # another layer is independent
    panel.switch_layer(2)
    board.selected = {7}
    panel.apply_color(QColor("#ff8800"))
    assert vk.colors[2][7] == (0xff, 0x88, 0x00)
    assert vk.colors[0][7] == (0, 0, 0)          # layer 0 untouched

    # Save writes colours and the effect
    qtbot.mouseClick(rgb.save_btn, Qt.LeftButton)
    assert vk.saved is not None and vk.saved[0][2][7] == (0xff, 0x88, 0x00)
    assert vk.rgb_saved == 1
    assert not panel.dirty

    # export / import round trip
    data = panel.export_data()
    assert data["format"] == "webgui-key-colors-v1" and data["ledCount"] == 16 and data["layerCount"] == 4
    data["colors"][1][3] = "#abcdef"
    assert panel.import_data(json.loads(json.dumps(data)))
    assert vk.colors[1][3] == (0xab, 0xcd, 0xef)
    mw.close()


def test_rubber_band_and_rotation(qtbot):
    clear_rotation()
    mw, vk = prepare(qtbot, per_key_active=True)
    rgb = open_lighting(mw)
    panel = rgb.key_colors_panel
    board = panel.board
    assert panel.isVisible()

    # drag from empty space (top-left padding) across the first two keys
    p0, p1 = key_point(board, 0), key_point(board, 1)
    qtbot.mousePress(board, Qt.LeftButton, pos=QPoint(1, 1))
    qtbot.mouseMove(board, QPoint(p1.x(), p1.y()))
    qtbot.mouseRelease(board, Qt.LeftButton, pos=QPoint(p1.x(), p1.y()))
    assert {0, 1} <= board.selected
    assert 15 not in board.selected

    w0, h0 = board.width, board.height
    qtbot.mouseClick(panel.btn_rotate_cw, Qt.LeftButton)
    assert board.get_rotation() == 90
    assert board.height > board.width and (w0 > h0)
    assert QSettings("Vial", "Vial").value("rotation/f00dfacedeadbeef", 0, int) == 90

    # the Keymap tab picks the new orientation up when shown
    mw.tabs.setCurrentIndex(0)
    assert mw.keymap_editor.container.get_rotation() == 90
    qtbot.mouseClick(mw.keymap_editor.btn_rotate_ccw, Qt.LeftButton)
    open_lighting(mw)
    assert board.get_rotation() == 0
    mw.close()
    clear_rotation()

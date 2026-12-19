# SPDX-License-Identifier: GPL-2.0-or-later
import json
import struct
import unittest

from keycodes.keycodes import Keycode, KEYCODES
from macro.macro_action import ActionText, ActionTap, ActionDown, ActionUp, ActionDelay
from protocol.keyboard_comm import KeycodeNotSupported
from sdcx import keycodes as skc
from sdcx import macros as smacro
from sdcx.keyboard import SdcxKeyboard
from sdcx.models import find_model
from sdcx.transport import frame, sdcx_send, SdcxTransportError

from test.sdcx_fake import FakeSdcxFirmware, FakeHidDevice, compact_factory, empty_macros


def make_keyboard(fw=None, slot_map=None, noise=False, vid=0x36AE, pid=0x2475):
    fw = fw or FakeSdcxFirmware()
    dev = FakeHidDevice(fw, light_noise=noise)
    kb = SdcxKeyboard(dev, find_model(vid, pid), vid, pid, slot_map=slot_map)
    kb.reload()
    return kb, fw


class TestTransport(unittest.TestCase):

    def test_frame(self):
        f = frame([8, 58, 0, 0, 0, 1, 0])
        self.assertEqual(len(f), 64)
        self.assertEqual(f[:8], bytes([6, 8, 58, 0, 0, 0, 1, 0]))

    def test_skips_light_notifications(self):
        fw = FakeSdcxFirmware()
        reply = sdcx_send(FakeHidDevice(fw, light_noise=True), [5])
        self.assertEqual(reply[1], 5)

    def test_no_answer(self):
        class Silent:
            def write(self, data):
                return len(data)

            def read(self, size, timeout_ms=0):
                return []

        with self.assertRaises(SdcxTransportError):
            sdcx_send(Silent(), [5], retries=1, timeout_ms=20)


class TestKeycodes(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        make_keyboard()  # selects v6 keycodes and creates the custom keycodes

    def roundtrip(self, qmk_id, raw):
        self.assertEqual(skc.encode(qmk_id), raw)
        self.assertEqual(Keycode.deserialize(skc.decode(raw)), Keycode.deserialize(qmk_id))

    def test_keys(self):
        self.roundtrip("KC_A", (32, 0, 0x04, 0))
        self.roundtrip("KC_LSHIFT", (32, 0, 0xE1, 0))
        self.roundtrip("LCTL(KC_C)", (32, 0x01, 0x06, 0))
        self.roundtrip("C_S(KC_T)", (32, 0x03, 0x17, 0))
        self.roundtrip("RALT(KC_E)", (32, 0x40, 0x08, 0))
        self.roundtrip("RCTL(KC_V)", (32, 0x10, 0x19, 0))

    def test_media_and_mouse(self):
        self.roundtrip("KC_VOLU", (48, 0xE9, 0, 0))
        self.roundtrip("KC_VOLD", (48, 0xEA, 0, 0))
        self.roundtrip("KC_CALC", (48, 0x92, 0x01, 0))
        self.roundtrip("KC_WBAK", (48, 0x24, 0x02, 0))
        self.roundtrip("KC_PWR", (64, 1, 0, 0))
        self.roundtrip("KC_BTN2", (16, 2, 0, 0))
        self.roundtrip("KC_WH_D", (16, 0, 0, 255))
        self.roundtrip("KC_MS_L", (17, 0x80, skc.POINTER_STEP, 0))
        self.roundtrip("M3", (96, 3, 1, 0))
        self.roundtrip("RGB_TOG", (31, 0, 0, 0))
        self.roundtrip("RGB_MOD", (31, 3, 0, 0))

    def test_disabled(self):
        self.assertEqual(skc.encode("KC_NO"), (19, 0, 0, 0))
        self.assertEqual(skc.decode((19, 0, 0, 0)), "KC_NO")
        self.assertEqual(skc.decode((0, 0, 0, 0)), "KC_NO")

    def test_modifier_only(self):
        self.assertEqual(Keycode.deserialize(skc.decode((32, 0x01, 0, 0))), Keycode.deserialize("KC_LCTRL"))
        self.assertEqual(Keycode.deserialize(skc.decode((32, 0x03, 0, 0))), Keycode.deserialize("LSFT(KC_LCTRL)"))

    def test_unrepresentable(self):
        # left and right modifiers together
        self.assertIsNone(skc.decode((32, 0x11, 0x04, 0)))
        # diagonal pointer move, website
        self.assertIsNone(skc.decode((17, 0x88, 5, 5)))
        self.assertIsNone(skc.decode((128, 0, 0, 0)))
        self.assertEqual(skc.decode_display((128, 0, 0, 0)), skc.VENDOR_KEYCODE)

    def test_custom(self):
        self.roundtrip("USER01", (31, 19, 0, 0))
        self.roundtrip("USER05", (31, 25, 0, 0))
        with self.assertRaises(skc.SdcxUnsupported):
            skc.encode(skc.VENDOR_KEYCODE)

    def test_unsupported(self):
        for kc in ["KC_TRNS", "MO(1)", "LT1(KC_A)", "TD(0)", "QK_BOOT", "LSFT_T(KC_A)", "BL_TOGG"]:
            self.assertFalse(skc.is_supported(kc), kc)
        for kc in ["KC_A", "LCTL(kc)", "RGB_TOG", "KC_MUTE", "M0", "USER01", "KC_BTN1"]:
            self.assertTrue(skc.is_supported(kc), kc)


class TestMacros(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        make_keyboard()

    def test_buffer_roundtrip(self):
        macros = [[] for _ in range(16)]
        macros[0] = [smacro.MacroEvent(smacro.EV_KEY, 0x04, True, 10), smacro.MacroEvent(smacro.EV_KEY, 0x04, False)]
        macros[5] = [smacro.MacroEvent(smacro.EV_MOUSE, 1, True), smacro.MacroEvent(smacro.EV_MOUSE, 1, False)]
        buf = smacro.encode_buffer(macros)
        self.assertEqual(len(buf), 4096)
        self.assertEqual(buf[2:4], b"\xFF\xFF")  # macro 1 empty
        self.assertEqual(smacro.decode_buffer(buf), macros)

    def test_never_starts_at_low_byte_zero(self):
        # 48 events fill 64..255 exactly, so the next macro would start at 256
        macros = [[] for _ in range(16)]
        macros[0] = [smacro.MacroEvent(smacro.EV_KEY, 0x04, i % 2 == 0) for i in range(48)]
        macros[1] = [smacro.MacroEvent(smacro.EV_KEY, 0x05, True), smacro.MacroEvent(smacro.EV_KEY, 0x05, False)]
        buf = smacro.encode_buffer(macros)
        ptr = struct.unpack_from("<H", buf, 2)[0]
        self.assertNotEqual(ptr & 0xFF, 0)
        self.assertEqual(smacro.decode_buffer(buf)[1], macros[1])

    def test_capacity(self):
        macros = [[smacro.MacroEvent(smacro.EV_KEY, 4, True)] * 1100] + [[]] * 15
        with self.assertRaises(skc.SdcxUnsupported):
            smacro.encode_buffer(macros)

    def test_text(self):
        events = smacro.actions_to_events([ActionText("aB")])
        self.assertEqual([(e.code, e.press) for e in events],
                         [(0x04, True), (0x04, False), (0xE1, True), (0x05, True), (0x05, False), (0xE1, False)])

    def test_tap_with_mods_and_delay(self):
        events = smacro.actions_to_events([ActionTap(["LCTL(KC_C)"]), ActionDelay(250), ActionTap(["KC_BTN1"])])
        self.assertEqual([(e.kind, e.code, e.press, e.delay) for e in events], [
            (smacro.EV_KEY, 0xE0, True, 0), (smacro.EV_KEY, 0x06, True, 0),
            (smacro.EV_KEY, 0x06, False, 0), (smacro.EV_KEY, 0xE0, False, 250),
            (smacro.EV_MOUSE, 1, True, 0), (smacro.EV_MOUSE, 1, False, 0)])

    def test_events_to_actions(self):
        events = [smacro.MacroEvent(smacro.EV_KEY, 0xE1, True), smacro.MacroEvent(smacro.EV_KEY, 0x05, True),
                  smacro.MacroEvent(smacro.EV_KEY, 0x05, False), smacro.MacroEvent(smacro.EV_KEY, 0xE1, False, 100),
                  smacro.MacroEvent(smacro.EV_KEY, 0x04, True), smacro.MacroEvent(smacro.EV_KEY, 0x04, False),
                  smacro.MacroEvent(smacro.EV_WHEEL_V, 255, True)]
        actions = smacro.events_to_actions(events)
        self.assertEqual(actions, [ActionDown(["KC_LSHIFT"]), ActionTap(["KC_B"]), ActionUp(["KC_LSHIFT"]),
                                   ActionDelay(100), ActionTap(["KC_A", "KC_WH_D"])])
        # and back again
        self.assertEqual(smacro.actions_to_events(actions), events)

    def test_media_rejected(self):
        with self.assertRaises(skc.SdcxUnsupported):
            smacro.actions_to_events([ActionTap(["KC_VOLU"])])


class TestSdcxKeyboard(unittest.TestCase):

    def test_reload(self):
        kb, fw = make_keyboard(noise=True)
        self.assertEqual((kb.rows, kb.cols, kb.layers), (4, 5, 1))
        self.assertEqual(len(kb.keys), 19)
        self.assertEqual(kb.encoder_count, 3)
        self.assertEqual(kb.layout[(0, 3, 3)], "KC_P")
        self.assertEqual(kb.layout[(0, 1, 4)], "KC_MUTE")
        self.assertEqual(kb.encoder_layout[(0, 1, 0)], "KC_VOLD")
        self.assertEqual(kb.encoder_layout[(0, 1, 1)], "KC_VOLU")
        self.assertEqual(kb.macro_count, 16)
        self.assertEqual(kb.vial_protocol, 6)
        self.assertEqual(kb.get_unlock_status(), 1)

    def test_only_configuration_commands(self):
        kb, fw = make_keyboard()
        kb.set_key(0, 0, 0, "KC_Z")
        for req in fw.log:
            self.assertEqual(req[0], 6)  # never 85 / 90 (firmware update)
        with self.assertRaises(RuntimeError):
            kb.reset()

    def test_set_key_and_encoder(self):
        kb, fw = make_keyboard()
        kb.set_key(0, 2, 1, "LCTL(KC_V)")
        self.assertEqual(fw.slots[(0, 0)][15], (32, 1, 0x19, 0))
        self.assertEqual(kb.layout[(0, 2, 1)], "LCTL(KC_V)")
        kb.set_encoder(0, 0, 1, "KC_MNXT")
        self.assertEqual(fw.slots[(0, 0)][6], (48, 0xB5, 0, 0))
        kb.set_key(0, 0, 4, "KC_MPLY")
        self.assertEqual(fw.slots[(0, 0)][4], (48, 0xCD, 0, 0))

    def test_unsupported_key_not_written(self):
        kb, fw = make_keyboard()
        before = list(fw.slots[(0, 0)])
        writes = len(fw.log)
        with self.assertRaises(KeycodeNotSupported):
            kb.set_key(0, 0, 0, "MO(1)")
        self.assertEqual(fw.slots[(0, 0)], before)
        self.assertEqual(len(fw.log), writes)
        self.assertEqual(kb.layout[(0, 0, 0)], "KC_A")

    def test_vendor_binding_kept(self):
        fw = FakeSdcxFirmware()
        fw.slots[(0, 0)][1] = (128, 0, 0, 0)        # open a website
        fw.slots[(0, 0)][2] = (96, 4, 3, 0)         # macro 4, repeated 3 times
        kb, fw = make_keyboard(fw)
        self.assertEqual(kb.layout[(0, 0, 1)], skc.VENDOR_KEYCODE)
        self.assertEqual(kb.layout[(0, 0, 2)], "M4")
        # reassigning the same macro keeps the repeat count
        kb.set_key(0, 0, 2, "M4")
        self.assertEqual(fw.slots[(0, 0)][2], (96, 4, 3, 0))
        kb.set_key(0, 0, 1, "KC_X")
        self.assertEqual(fw.slots[(0, 0)][1], (32, 0, 0x1B, 0))

    def test_slot_maps(self):
        fw = FakeSdcxFirmware(factory=compact_factory)
        kb, fw = make_keyboard(fw)
        # wrong default: stride7 reads a compact keypad
        scores, best = kb.score_slot_maps()
        self.assertEqual(best, "compact")
        kb.set_slot_map("compact")
        self.assertEqual(kb.layout[(0, 1, 0)], "KC_E")
        self.assertEqual(kb.encoder_layout[(0, 2, 1)], "KC_VOLU")
        self.assertEqual(kb.layout[(0, 2, 4)], "KC_MUTE")
        kb.set_encoder(0, 2, 0, "KC_MPRV")
        self.assertEqual(fw.slots[(0, 0)][24], (48, 0xB6, 0, 0))

    def test_0816_defaults_to_compact(self):
        fw = FakeSdcxFirmware(factory=compact_factory)
        kb, fw = make_keyboard(fw, vid=0x0816, pid=0x2475)
        self.assertEqual(kb.slot_map_name, "compact")
        self.assertEqual(kb.encoder_layout[(0, 0, 1)], "KC_VOLU")

    def test_macros(self):
        kb, fw = make_keyboard()
        macros = kb.macros_deserialize(kb.macro)
        self.assertEqual(macros, [[]] * 16)
        macros[2] = [ActionText("Hi"), ActionDelay(50), ActionTap(["LGUI(KC_R)"])]
        data = kb.macros_serialize(macros)
        self.assertEqual(kb.macro_memory_usage(data), 10 * 4)
        kb.set_macro(data)
        decoded = smacro.decode_buffer(bytes(fw.macros))
        self.assertEqual(len(decoded[2]), 10)
        # reading it back gives the equivalent taps
        kb.reload_macros()
        self.assertEqual(kb.macros_deserialize(kb.macro)[2],
                         [ActionDown(["KC_LSHIFT"]), ActionTap(["KC_H"]), ActionUp(["KC_LSHIFT"]),
                          ActionTap(["KC_I"]), ActionDelay(50), ActionDown(["KC_LGUI"]), ActionTap(["KC_R"]),
                          ActionUp(["KC_LGUI"])])

    def test_macro_unsupported(self):
        kb, fw = make_keyboard()
        macros = [[] for _ in range(16)]
        macros[0] = [ActionTap(["KC_MUTE"])]
        with self.assertRaises(KeycodeNotSupported):
            kb.set_macro(kb.macros_serialize(macros))
        self.assertEqual(bytes(fw.macros), empty_macros())

    def test_profiles(self):
        fw = FakeSdcxFirmware()
        fw.slots[(1, 0)][0] = (32, 0, 0x1D, 0)
        kb, fw = make_keyboard(fw)
        self.assertEqual(kb.config.profile_count, 3)
        kb.set_profile(1)
        self.assertEqual(fw.profile, 1)
        self.assertEqual(kb.layout[(0, 0, 0)], "KC_Z")

    def test_lighting(self):
        kb, fw = make_keyboard()
        self.assertEqual(kb.light.mode, 1)
        kb.set_sdcx_effect(2)
        self.assertEqual(fw.light[2], 2)
        kb.set_sdcx_light(brightness=1, h=85)
        self.assertEqual((fw.light[3], fw.light[8]), (1, 85))
        kb.set_sdcx_key_color(7, (255, 0, 0))
        self.assertEqual(fw.colors[0][7], (255, 0, 0))
        kb.set_sdcx_effect(0)
        self.assertEqual(fw.light[2], 0)
        kb.set_sdcx_light(brightness=2)
        self.assertEqual(fw.light[6], 0)  # in mode 0 "fixed colour" is written as off

    def test_auto_sleep(self):
        kb, fw = make_keyboard()
        kb.set_auto_sleep(300)
        self.assertEqual(fw.auto_sleep, 300)

    def test_save_restore_exact(self):
        fw = FakeSdcxFirmware()
        fw.slots[(0, 0)][1] = (128, 0, 0, 0)
        kb, fw = make_keyboard(fw)
        saved = kb.save_layout()
        self.assertIn("sdcx", json.loads(saved.decode()))

        fw.factory_reset()
        kb.reload()
        self.assertEqual(kb.layout[(0, 0, 1)], "KC_B")
        self.assertEqual(kb.restore_layout(saved), [])
        self.assertEqual(fw.slots[(0, 0)][1], (128, 0, 0, 0))

    def test_restore_foreign_vil(self):
        kb, fw = make_keyboard()
        vil = {"version": 1, "uid": 1, "layout": [[["KC_Q", "MO(1)", -1, -1, -1]] + [[-1] * 5] * 3],
               "encoder_layout": [[["KC_MPRV", "KC_MNXT"]]], "layout_options": -1,
               "macro": [[["tap", "KC_A"]]], "vial_protocol": 6, "via_protocol": 9, "settings": {}}
        warnings = kb.restore_layout(json.dumps(vil).encode())
        self.assertEqual(len(warnings), 1)  # MO(1)
        self.assertEqual(fw.slots[(0, 0)][0], (32, 0, 0x14, 0))
        self.assertEqual(fw.slots[(0, 0)][5], (48, 0xB6, 0, 0))
        self.assertEqual(fw.slots[(0, 0)][6], (48, 0xB5, 0, 0))
        self.assertEqual(len(smacro.decode_buffer(bytes(fw.macros))[0]), 2)

    def test_picker_hides_unsupported(self):
        make_keyboard()
        visible = {kc.qmk_id for kc in KEYCODES if not kc.hidden}
        self.assertIn("KC_A", visible)
        self.assertIn("RGB_TOG", visible)
        self.assertNotIn("MO(0)", visible)
        self.assertNotIn("KC_TRNS", visible)
        self.assertNotIn(skc.VENDOR_KEYCODE, visible)


if __name__ == "__main__":
    unittest.main()

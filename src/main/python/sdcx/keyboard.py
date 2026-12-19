# SPDX-License-Identifier: GPL-2.0-or-later
"""
SdcxKeyboard: an SDCX keypad presented to Vial's editors as a Vial keyboard.

The editors only ever talk to a Keyboard object: they read .layout,
.encoder_layout, .macro and the lighting fields, and call set_key(),
set_encoder(), set_macro() and friends. This class fills those in from the
keypad's own protocol and translates every change back into vendor commands,
so none of the editors needs to know which protocol is underneath.

What maps where:

    Vial                         SDCX
    layer n                      layer n of the active profile
    matrix key (row, col)        a slot, via the model's slot map
    encoder (idx, ccw / cw)      a slot, via the model's slot map
    keycode                      4-byte slot binding (sdcx/keycodes.py)
    macro M0..M15                macro buffer (sdcx/macros.py)
    Lighting tab                 lighting block + per-key colours

Tap dance, combos, key overrides, QMK settings, the matrix tester and the
security menu have no equivalent on this firmware and stay hidden.
"""
import hashlib
import json
import logging
from collections import OrderedDict

from keycodes.keycodes import Keycode, KEYCODES, recreate_keyboard_keycodes
from protocol.keyboard_comm import Keyboard, KeycodeNotSupported
from sdcx import keycodes as skc
from sdcx import macros as smacro
from sdcx.protocol import SdcxProtocol, SdcxLight, MACRO_SLOTS
from sdcx.transport import sdcx_send

# Vial protocol level the editors see: 6 selects QMK's current keycode numbering
# and enables macro delays; everything gated on dynamic entries stays off
# because their counts are 0.
SDCX_VIAL_PROTOCOL = 6


class SdcxKeyboard(Keyboard):

    is_sdcx = True
    supports_matrix_tester = False

    def __init__(self, dev, model, vid, pid, slot_map=None, usb_send=sdcx_send):
        super().__init__(dev, usb_send=self._no_vial_commands)
        self.proto = SdcxProtocol(dev, send=usb_send)
        self.model = model
        self.vid = vid
        self.pid = pid
        self.slot_map_name = slot_map if slot_map in model.slot_maps else model.default_slot_map

        self.config = None
        # raw slot bindings: layer -> list of (type, c1, c2, c3), slot-indexed
        self.raw = {}
        self.colors = []
        self.light = SdcxLight()
        self.macro_buffer = b""
        self.lighting_sdcx = True
        # while restoring a saved layout, unsupported keycodes are skipped
        # and collected here instead of raising
        self.restore_warnings = None

    @staticmethod
    def _no_vial_commands(*args, **kwargs):
        raise RuntimeError("SDCX keypads do not speak the Vial protocol")

    # ------------------------------------------------------------ loading

    def reload(self, sideload_json=None):
        self.rowcol = OrderedDict()
        self.encoderpos = OrderedDict()
        self.layout = dict()
        self.encoder_layout = dict()
        self.encoder_count = 0

        self.config = self.proto.get_config()
        logging.info("SDCX: %04X:%04X %s", self.vid, self.pid, self.config)

        self.reload_layout()
        self.reload_layers()

        self.reload_macros_early()
        self.reload_persistent_rgb()
        self.reload_rgb()
        self.reload_settings()
        self.reload_dynamic()

        recreate_keyboard_keycodes(self)
        self.hide_unsupported_keycodes()

        self.reload_keymap()
        self.reload_macros_late()
        self.reload_tap_dance()
        self.reload_combo()
        self.reload_key_override()
        self.reload_alt_repeat_key()

    def reload_via_protocol(self):
        self.via_protocol = -1

    def reload_layout(self, sideload_json=None):
        self.vial_protocol = SDCX_VIAL_PROTOCOL
        identity = "sdcx:{:04x}:{:04x}:{}".format(self.vid, self.pid, self.config.serial if self.config else "")
        self.keyboard_id = int.from_bytes(hashlib.sha256(identity.encode()).digest()[:8], "little")

        definition = self.model.definition(self.vid, self.pid, skc.custom_keycodes_definition())
        # the base class parses a definition passed in directly, without asking the device
        super().reload_layout(definition)
        self.sideload = False

    def reload_layers(self):
        self.layers = max(1, self.config.layer_count if self.config else 1)

    def reload_settings(self):
        self.settings = dict()
        self.supported_settings = set()

    def reload_dynamic(self):
        self.supported_features = set()
        self.tap_dance_count = 0
        self.tap_dance_entries = []
        self.combo_count = 0
        self.combo_entries = []
        self.key_override_count = 0
        self.key_override_entries = []
        self.alt_repeat_key_count = 0
        self.alt_repeat_key_entries = []

    def hide_unsupported_keycodes(self):
        """ Only offer keycodes the keypad can actually store """
        for kc in KEYCODES:
            if not kc.hidden and not skc.is_supported(kc.qmk_id):
                kc.hidden = True

    # ------------------------------------------------------------- keymap

    @property
    def slot_map(self):
        return self.model.slot_map(self.slot_map_name)

    def reload_keymap(self):
        count = self.model.max_slot_count
        self.raw = {}
        for layer in range(self.layers):
            self.raw[layer] = list(self.proto.read_slots(count, layer))
        self.rebuild_layout()

    def rebuild_layout(self):
        """ Recomputes Vial's keymap from the raw slots under the current slot map """
        self.layout = dict()
        self.encoder_layout = dict()
        for layer in range(self.layers):
            for row, col in self.rowcol.keys():
                slot = self.model.slot_for_matrix(self.slot_map_name, row, col)
                self.layout[(layer, row, col)] = skc.decode_display(self.raw[layer][slot])
            for idx in self.encoderpos:
                for direction in (0, 1):
                    slot = self.model.slot_for_encoder(self.slot_map_name, idx, direction)
                    self.encoder_layout[(layer, idx, direction)] = skc.decode_display(self.raw[layer][slot])

    def _write_binding(self, layer, slot, code):
        """ Writes code into a slot; returns False if nothing had to be written """
        if Keycode.deserialize(code) < 0:
            # -1 in a saved layout means "no key at this position"
            return False
        current = self.raw[layer][slot]
        if skc.decode(current) == code:
            # unchanged in meaning: keep the stored binding (repeat counts,
            # pointer speed...) rather than overwriting it with a default
            return False
        try:
            raw = skc.encode(code)
        except skc.SdcxUnsupported as e:
            if self.restore_warnings is not None:
                self.restore_warnings.append("layer {} slot {}: {}".format(layer, slot, e))
                return False
            raise KeycodeNotSupported(str(e))
        if raw != current:
            self.proto.write_slot(slot, layer, raw)
            self.raw[layer][slot] = raw
        return True

    def set_key(self, layer, row, col, code):
        key = (layer, row, col)
        if self.layout.get(key) == code:
            return
        slot = self.model.slot_for_matrix(self.slot_map_name, row, col)
        self._write_binding(layer, slot, code)
        self.layout[key] = skc.decode_display(self.raw[layer][slot])

    def set_encoder(self, layer, index, direction, code):
        key = (layer, index, direction)
        if key not in self.encoder_layout:
            if self.restore_warnings is not None:
                self.restore_warnings.append("encoder {} does not exist on this keypad".format(index))
                return
            raise KeycodeNotSupported("encoder {} does not exist on this keypad".format(index))
        if self.encoder_layout[key] == code:
            return
        slot = self.model.slot_for_encoder(self.slot_map_name, index, direction)
        self._write_binding(layer, slot, code)
        self.encoder_layout[key] = skc.decode_display(self.raw[layer][slot])

    def set_layout_options(self, options):
        pass

    # ------------------------------------------------------------- slot map

    def set_slot_map(self, name):
        if name not in self.model.slot_maps:
            raise ValueError("unknown slot map {}".format(name))
        self.slot_map_name = name
        self.rebuild_layout()

    def score_slot_maps(self, layer=0):
        """
        Which slot numbering fits what the keypad holds. Dials leave the factory
        bound to volume and mute, so the map whose dial slots hold consumer keys
        is the one the firmware uses. Reads nothing new; uses the loaded slots.
        """
        raws = self.raw.get(layer, [])

        def at(slot):
            return raws[slot] if slot < len(raws) else (0, 0, 0, 0)

        scores = []
        for name, m in self.model.slot_maps.items():
            dial = m.all_encoder_slots()
            pads = m.pads
            dial_hit = sum(1 for s in dial if at(s)[0] == skc.T_CONSUMER)
            pad_hit = sum(1 for s in pads if at(s)[0] not in (skc.T_NONE, skc.T_DISABLED, skc.T_CONSUMER))
            score = (dial_hit / len(dial) if dial else 0) * 0.6 + (pad_hit / len(pads) if pads else 0) * 0.4
            scores.append({"name": name, "score": score, "dial_hit": dial_hit, "dial_slots": len(dial),
                           "pad_hit": pad_hit, "pad_slots": len(pads)})
        scores.sort(key=lambda s: -s["score"])
        clear = len(scores) > 1 and scores[0]["score"] - scores[1]["score"] > 0.15 and scores[0]["dial_hit"] > 0
        return scores, (scores[0]["name"] if clear else None)

    # ------------------------------------------------------------- profiles

    def set_profile(self, index):
        self.proto.set_profile(index)
        self.config.profile = index
        self.reload_keymap()
        self.reload_rgb()

    def set_auto_sleep(self, seconds):
        self.proto.set_auto_sleep(seconds)
        self.config.auto_sleep = seconds

    def factory_reset(self):
        self.proto.factory_reset()
        self.reload()

    # --------------------------------------------------------------- macros

    def reload_macros_early(self):
        self.macro_count = MACRO_SLOTS
        self.macro_memory = smacro.CAPACITY

    def reload_macros_late(self):
        self.macro_buffer = self.proto.read_macro_buffer()
        decoded = smacro.decode_buffer(self.macro_buffer)
        self.macro = self.macros_serialize([smacro.events_to_actions(ev) for ev in decoded])

    def reload_macros(self):
        self.reload_macros_late()

    def _macros_to_events(self, data):
        return [smacro.actions_to_events(actions) for actions in self.macros_deserialize(data)]

    def macro_memory_usage(self, data):
        """ Bytes the keypad needs for these macros (not the Vial encoding's size) """
        total = []
        for actions in self.macros_deserialize(data):
            try:
                total.append(smacro.actions_to_events(actions))
            except skc.SdcxUnsupported:
                total.append([])
        return smacro.encoded_size(total)

    def set_macro(self, data):
        try:
            buffer = smacro.encode_buffer(self._macros_to_events(data))
        except skc.SdcxUnsupported as e:
            if self.restore_warnings is not None:
                self.restore_warnings.append("macros: {}".format(e))
                return
            raise KeycodeNotSupported(str(e))
        self.proto.write_macro_buffer(buffer)
        self.macro_buffer = buffer
        self.macro = data

    def reset_macros(self):
        self.proto.reset_macros()
        self.reload_macros_late()

    # ------------------------------------------------------------- lighting

    def reload_persistent_rgb(self):
        self.lighting_qmk_rgblight = self.lighting_qmk_backlight = self.lighting_vialrgb = False

    def reload_rgb(self):
        self.light = self.proto.get_light()
        self.colors = list(self.proto.read_colors(self.model.max_slot_count))

    def set_sdcx_effect(self, mode):
        self.light = self.proto.apply_effect(mode)

    def set_sdcx_light(self, **fields):
        for k, v in fields.items():
            setattr(self.light, k, int(v) & 0xFF)
        self.proto.set_light(self.light)

    def set_sdcx_key_color(self, slot, rgb):
        rgb = tuple(int(x) & 0xFF for x in rgb)
        self.proto.write_color(slot, rgb)
        while len(self.colors) <= slot:
            self.colors.append((0, 0, 0))
        self.colors[slot] = rgb

    def save_rgb(self):
        # the keypad stores every lighting change as it is made
        pass

    # ------------------------------------------------------ save / restore

    def save_layout(self):
        data = json.loads(super().save_layout().decode("utf-8"))
        data["sdcx"] = {
            "model": self.model.key,
            "vid": self.vid,
            "pid": self.pid,
            "slot_map": self.slot_map_name,
            "profile": self.config.profile if self.config else 0,
            "slots": {str(l): [list(r) for r in raws] for l, raws in self.raw.items()},
            "macro_buffer": self.macro_buffer.hex(),
            "light": self.light.to_dict(),
            "colors": [list(c) for c in self.colors],
        }
        return json.dumps(data).encode("utf-8")

    def restore_layout(self, data):
        """
        Restores a .vil. One saved from an SDCX keypad carries the exact vendor
        bindings and is restored byte for byte; any other .vil is translated
        keycode by keycode, skipping what the keypad cannot store.
        Returns a list of warnings (empty when everything was restored).
        """
        parsed = json.loads(data.decode("utf-8"))
        saved = parsed.get("sdcx")
        self.restore_warnings = []
        try:
            if saved and saved.get("model") == self.model.key:
                self._restore_exact(saved)
            else:
                super().restore_layout(data)
        finally:
            warnings, self.restore_warnings = self.restore_warnings, None
        for w in warnings:
            logging.warning("SDCX restore: %s", w)
        return warnings

    def _restore_exact(self, saved):
        if saved.get("slot_map") in self.model.slot_maps:
            self.slot_map_name = saved["slot_map"]
        for layer_str, raws in saved.get("slots", {}).items():
            layer = int(layer_str)
            if layer not in self.raw:
                self.restore_warnings.append("layer {} does not exist on this keypad".format(layer))
                continue
            for slot, raw in enumerate(raws):
                raw = tuple(int(x) & 0xFF for x in raw)
                if slot < len(self.raw[layer]) and self.raw[layer][slot] != raw:
                    self.proto.write_slot(slot, layer, raw)
                    self.raw[layer][slot] = raw
        self.rebuild_layout()

        if saved.get("macro_buffer"):
            buffer = bytes.fromhex(saved["macro_buffer"])
            if buffer != self.macro_buffer:
                self.proto.write_macro_buffer(buffer)
            self.reload_macros_late()

        if saved.get("light"):
            light = SdcxLight.from_dict(saved["light"])
            if light != self.light:
                self.proto.set_light(light)
                self.light = light
        for slot, rgb in enumerate(saved.get("colors", [])):
            rgb = tuple(int(x) & 0xFF for x in rgb)
            if slot < len(self.colors) and tuple(self.colors[slot]) != rgb:
                self.set_sdcx_key_color(slot, rgb)

    # ------------------------------------- Vial security and test features

    def reset(self):
        # "Reboot to bootloader" would mean a vendor firmware-update command;
        # never sent from here
        raise RuntimeError("SDCX keypads cannot be rebooted into a bootloader from Vial")

    def get_uid(self):
        return self.keyboard_id.to_bytes(8, "little")

    def get_unlock_status(self, retries=20):
        return 1

    def get_unlock_in_progress(self):
        return 0

    def get_unlock_keys(self):
        return []

    def unlock_start(self):
        pass

    def unlock_poll(self):
        return b"\x01\x00\x00"

    def lock(self):
        pass

    def matrix_poll(self):
        return None

    def qmk_settings_set(self, qsid, value):
        if self.restore_warnings is not None:
            self.restore_warnings.append("QMK setting {} has no equivalent on this keypad".format(qsid))
        return 1

    def qmk_settings_reset(self):
        pass

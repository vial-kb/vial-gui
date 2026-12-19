# SPDX-License-Identifier: GPL-2.0-or-later
"""
Per-key RGB colours stored on the keyboard by the kolbenhans/key_colors QMK module
("Direct Per-Key Control" in the Lighting tab).

Packets are VIA "get keyboard value" (0x02) reports with a key_colors sub-command.
The firmware must answer every request with exactly one report (see the matching
key_colors_hid.c), so they can share Vial's normal request/reply channel.
"""
import struct
import time

from util import MSG_LEN, hid_send

KC_FAMILY = 0x02

KC_ACTIVATE = 0xA4
KC_SET_COLORS = 0xA5
KC_COMMIT = 0xA6
KC_GET_COLORS = 0xA7
KC_SET_LOCK_FLAGS = 0xA8
KC_GET_LOCK_FLAGS = 0xA9
KC_SET_BLINK_COLORS = 0xAA
KC_GET_BLINK_COLORS = 0xAB
KC_STATUS = 0xAC

KC_STATUS_MAGIC = 0x4B

KC_COLOR_CHUNK = 9
KC_FLAGS_CHUNK = 27

LOCK_FLAG_NUM = 1 << 0
LOCK_FLAG_CAPS = 1 << 1
LOCK_FLAG_SCRL = 1 << 2
LOCK_FLAG_BLINK = 1 << 3

# VialRGB id used by the GUI for the "Direct Per-Key Control" entry. It is never sent
# to the keyboard as a VialRGB mode: selecting it sends KC_ACTIVATE instead.
KEY_COLORS_EFFECT_ID = 0xFF00


class ProtocolKeyColors:

    def _init_key_colors(self):
        self.key_colors_supported = False
        self.key_colors_active = False
        self.key_colors_led_count = 0
        self.key_colors_layer_count = 0

    def _kc_send(self, payload, timeout_ms=1000):
        """ One request, one reply. On a real device, replies that don't match the request are skipped. """
        msg = bytes(payload) + b"\x00" * (MSG_LEN - len(payload))
        if self.usb_send is hid_send and hasattr(self.dev, "read"):
            if self.dev.write(b"\x00" + msg) != MSG_LEN + 1:
                raise RuntimeError("failed to write to the device")
            deadline = time.monotonic() + timeout_ms / 1000.0
            while True:
                remaining = int((deadline - time.monotonic()) * 1000)
                if remaining <= 0:
                    raise RuntimeError("no reply from the device")
                data = bytes(self.dev.read(MSG_LEN, timeout_ms=remaining))
                # 0xFF = VIA "unhandled": firmware without key_colors answers this way, straight away
                if data and data[0] in (msg[0], 0xFF) and data[1] == msg[1]:
                    return data
        return self.usb_send(self.dev, msg, retries=1)

    def reload_key_colors_status(self):
        """ Probe for key_colors support and whether it is the active effect """
        self.key_colors_supported = self.key_colors_active = False
        if not getattr(self, "lighting_vialrgb", False):
            return
        try:
            data = self._kc_send(struct.pack("BB", KC_FAMILY, KC_STATUS), timeout_ms=500)
        except RuntimeError:
            return
        if len(data) >= 7 and data[0] == KC_FAMILY and data[1] == KC_STATUS and data[3] == KC_STATUS_MAGIC:
            self.key_colors_supported = True
            self.key_colors_active = bool(data[2])
            self.key_colors_led_count = data[5]
            self.key_colors_layer_count = data[6]

    def key_colors_activate(self, full_brightness=True):
        self._kc_send(struct.pack("BBB", KC_FAMILY, KC_ACTIVATE, 1 if full_brightness else 0))
        self.key_colors_active = True

    def _kc_get_chunks(self, sub, layer, count, chunk, size):
        out = []
        for offset in range(0, count, chunk):
            n = min(chunk, count - offset)
            data = self._kc_send(struct.pack("BBBBB", KC_FAMILY, sub, layer, offset, n))
            if data[2] != layer or data[3] != offset:
                raise RuntimeError("unexpected per-key colour reply")
            body = data[5:5 + n * size]
            for i in range(n):
                out.append(tuple(body[i * size:(i + 1) * size]) if size > 1 else body[i])
        return out

    def get_key_colors(self, layer, count):
        """ [(r, g, b), ...] for every LED of a layer """
        return self._kc_get_chunks(KC_GET_COLORS, layer, count, KC_COLOR_CHUNK, 3)

    def get_key_blink_colors(self, layer, count):
        return self._kc_get_chunks(KC_GET_BLINK_COLORS, layer, count, KC_COLOR_CHUNK, 3)

    def get_key_lock_flags(self, layer, count):
        return self._kc_get_chunks(KC_GET_LOCK_FLAGS, layer, count, KC_FLAGS_CHUNK, 1)

    def _kc_set_colors(self, sub, layer, colors_by_led):
        """ colors_by_led: {led: (r, g, b)} - consecutive LEDs are sent together """
        leds = sorted(colors_by_led)
        i = 0
        while i < len(leds):
            start = leds[i]
            run = [colors_by_led[start]]
            while (i + len(run) < len(leds) and leds[i + len(run)] == start + len(run)
                   and len(run) < KC_COLOR_CHUNK):
                run.append(colors_by_led[leds[i + len(run)]])
            payload = struct.pack("BBBBB", KC_FAMILY, sub, layer, start, len(run))
            for r, g, b in run:
                payload += struct.pack("BBB", r, g, b)
            self._kc_send(payload)
            i += len(run)

    def set_key_colors(self, layer, colors_by_led):
        self._kc_set_colors(KC_SET_COLORS, layer, colors_by_led)

    def set_key_blink_colors(self, layer, colors_by_led):
        self._kc_set_colors(KC_SET_BLINK_COLORS, layer, colors_by_led)

    def set_key_lock_flags(self, layer, led, flags):
        self._kc_send(struct.pack("BBBBB", KC_FAMILY, KC_SET_LOCK_FLAGS, layer, led, flags))

    def commit_key_colors(self):
        """ Save colours to the keyboard's EEPROM; the reply arrives once the write is done """
        self._kc_send(struct.pack("BB", KC_FAMILY, KC_COMMIT), timeout_ms=5000)

# SPDX-License-Identifier: GPL-2.0-or-later
"""
A simulated SDCX keypad firmware, for tests. It answers the configuration
commands the way the protocol notes describe, and keeps its state in memory.
"""
import struct

CONSUMER = 48
KEY = 32

SLOTS = 32
MACRO_BUFFER = 4096


def stride7_factory():
    """ Factory bindings as a stride7 keypad would have them """
    slots = [(19, 0, 0, 0)] * SLOTS
    pad_keys = list(range(0x04, 0x04 + 16))  # A..P
    for i in range(16):
        r, c = divmod(i, 4)
        slots[r * 7 + c] = (KEY, 0, pad_keys[i], 0)
    for d in range(3):
        slots[7 * d + 4] = (CONSUMER, 0xE2, 0, 0)  # press: mute
        slots[7 * d + 5] = (CONSUMER, 0xEA, 0, 0)  # ccw: volume down
        slots[7 * d + 6] = (CONSUMER, 0xE9, 0, 0)  # cw: volume up
    return slots


def compact_factory():
    slots = [(19, 0, 0, 0)] * SLOTS
    for i in range(16):
        slots[i] = (KEY, 0, 0x04 + i, 0)
    for d in range(3):
        slots[16 + 3 * d] = (CONSUMER, 0xE2, 0, 0)
        slots[17 + 3 * d] = (CONSUMER, 0xE9, 0, 0)  # cw
        slots[18 + 3 * d] = (CONSUMER, 0xEA, 0, 0)  # ccw
    return slots


def empty_macros():
    return b"\xFF" * 64 + b"\x00" * (MACRO_BUFFER - 64)


class FakeSdcxFirmware:

    def __init__(self, pid=0x2475, profiles=3, layers=1, factory=stride7_factory, serial="K16N3TEST0001"):
        self.pid = pid
        self.profile_count = profiles
        self.layer_count = layers
        self.factory = factory
        self.serial = serial
        self.auto_sleep = 600
        self.profile = 0
        self.log = []
        self.factory_reset()

    def factory_reset(self):
        self.slots = {(p, l): list(self.factory()) for p in range(self.profile_count)
                      for l in range(self.layer_count)}
        self.colors = {p: [(255, 255, 255)] * SLOTS for p in range(self.profile_count)}
        self.light = [1, 0, 1, 4, 2, 0, 1, 0, 0, 255, 255]
        self.macros = bytearray(empty_macros())

    # ---------------------------------------------------------- helpers

    def _slot_bytes(self, layer):
        out = b""
        for s in self.slots[(self.profile, layer)]:
            out += bytes(s)
        return out

    def _set_slot_bytes(self, layer, off, data):
        flat = bytearray(self._slot_bytes(layer))
        flat[off:off + len(data)] = data
        self.slots[(self.profile, layer)] = [tuple(flat[i:i + 4]) for i in range(0, SLOTS * 4, 4)]

    def _color_bytes(self):
        out = b""
        for c in self.colors[self.profile]:
            out += bytes(c)
        return out

    def _set_color_bytes(self, off, data):
        flat = bytearray(self._color_bytes())
        flat[off:off + len(data)] = data
        self.colors[self.profile] = [tuple(flat[i:i + 3]) for i in range(0, SLOTS * 3, 3)]

    # ------------------------------------------------------- the protocol

    def process(self, req):
        """ req is the 64-byte report (no report id); returns the 64-byte reply """
        assert len(req) == 64, len(req)
        assert req[0] == 6, "only configuration commands are expected, got {}".format(req[0])
        sub = req[1]
        self.log.append(bytes(req[:12]))
        reply = bytearray(64)
        reply[0:5] = req[0:5]
        off = req[3] | (req[4] << 8)

        if sub == 5:
            reply[2] = 40
            d = struct.pack("<HHHBBBBBBBBH", 3, self.pid, 0x0105, 0, 1, 100, 0,
                            self.profile_count, self.profile, self.layer_count, 0, self.auto_sleep)
            reply[5:5 + len(d)] = d
            ser = self.serial.encode()[:22]
            reply[21:21 + len(ser)] = ser
        elif sub == 8:
            layer = req[6]
            data = self._slot_bytes(layer)[off:off + 56]
            reply[8:8 + len(data)] = data
        elif sub == 9:
            layer = req[6]
            n = req[2] - 3
            self._set_slot_bytes(layer, off, req[8:8 + n])
        elif sub == 16:
            layer = req[6]
            self._set_slot_bytes(layer, off, req[8:12])
        elif sub == 19:
            data = self._color_bytes()[off:off + 56]
            reply[8:8 + len(data)] = data
        elif sub == 18:
            self._set_color_bytes(off, req[8:8 + req[2] - 3])
        elif sub == 20:
            self._set_color_bytes(off, req[8:11])
        elif sub == 10:
            reply[5:16] = bytes(self.light)
        elif sub == 11:
            self.light = list(req[5:16])
        elif sub == 22:
            mode = req[7]
            reply[5:16] = bytes([1, 0, mode, 3, 2, 0, 1, 0, 170, 255, 255])
        elif sub == 12:
            n = req[2]
            reply[8:8 + n] = self.macros[off:off + n]
        elif sub == 13:
            n = req[2]
            self.macros[off:off + n] = req[5:5 + n]
        elif sub == 15:
            if req[2] == 4:
                self.macros = bytearray(empty_macros())
            elif req[2] == 255:
                self.factory_reset()
        elif sub == 251:
            self.profile = req[2]
        elif sub == 252:
            self.auto_sleep = req[5] | (req[6] << 8)
        else:
            raise RuntimeError("unexpected SDCX subcommand {}".format(sub))
        return bytes(reply)


class FakeHidDevice:
    """ hidapi-like device backed by FakeSdcxFirmware """

    def __init__(self, fw, light_noise=False):
        self.fw = fw
        self.pending = []
        self.light_noise = light_noise
        self.closed = False

    def open_path(self, path):
        pass

    def close(self):
        self.closed = True

    def write(self, data):
        data = bytes(data)
        assert data[0] == 0, "report id must be 0"
        assert len(data) == 65
        if self.light_noise:
            # an unsolicited lighting notification arrives before the reply
            self.pending.append(b"\xAA\xFA" + b"\x00" * 62)
        self.pending.append(self.fw.process(data[1:]))
        return len(data)

    def read(self, size, timeout_ms=0):
        if self.pending:
            return list(self.pending.pop(0))
        return []

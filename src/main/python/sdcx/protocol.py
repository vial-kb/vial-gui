# SPDX-License-Identifier: GPL-2.0-or-later
"""
Every SDCX configuration command, byte for byte as the vendor configurator
sends it. Payloads below exclude the leading command byte (6); reply indices
include it, so "data from byte 8" means reply[8:].

    sub  operation                request                                   reply
    5    read configuration       [5]                                       from byte 5
    8    read a layer's slots     [8, 58, offLo, offHi, 0, layer, 0]        from byte 8
    9    write slots in bulk      [9, n+3, offLo, offHi, 0, layer, 0, ...]  -
    16   write one slot           [16, 7, offLo, offHi, 0, layer, 0, t,a,b,c]
    19   read colours             [19, 58, offLo, offHi]                    from byte 8
    18   write colours in bulk    [18, n+3, offLo, offHi, 0, 0, 0, ...]
    20   write one colour         [20, 3, offLo, offHi, 0, 0, 0, r, g, b]
    10   read lighting            [10]                                      11 bytes from byte 5
    11   write lighting           [11, 11, 0, 0, ...11 bytes]
    22   an effect's defaults     [22, 0, 0, 0, 1, 0, mode]                 11 bytes from byte 5
    12   read macros              [12, n, offLo, offHi]                     from byte 8
    13   write macros             [13, n, offLo, offHi, ...<=59 bytes]
    15   reset                    [15, 4] macros, [15, 255] factory defaults
    251  switch profile           [251, profile]
    252  auto sleep               [252, 2, 0, 0, secLo, secHi]

A slot is 4 bytes (type, code1, code2, code3) at offset index*4; a colour is
3 bytes at offset index*3.
"""
import struct

from sdcx.transport import sdcx_send

READ_CHUNK = 56
MACRO_WRITE_CHUNK = 59

MACRO_SLOTS = 16
MACRO_BUFFER = 4096

LIGHT_LEN = 11


def _lo(n):
    return n & 0xFF


def _hi(n):
    return (n >> 8) & 0xFF


class SdcxConfig:

    def __init__(self, reply):
        length = reply[2]
        d = reply[5:43]
        self.raw_length = length
        self.protocol_version = d[0] | (d[1] << 8)
        self.pid = d[2] | (d[3] << 8)
        self.firmware = d[4] | (d[5] << 8)
        self.work_mode = d[6]
        self.link_status = d[7]
        self.battery = d[8]
        self.charge = d[9]
        self.profile_count = d[10] or 1
        self.profile = d[11]
        self.layer_count = d[12] or 1
        self.layer = d[13]
        self.auto_sleep = (d[14] | (d[15] << 8)) if length >= 16 else 0
        self.serial = ""
        if length >= 40:
            self.serial = "".join(chr(c) for c in reply[21:43] if 0x20 <= c < 0x7F)

    def __repr__(self):
        return ("SdcxConfig(proto={}, pid={:04X}, fw={:04X}, profiles={}/{}, layers={}/{}, serial={!r})"
                .format(self.protocol_version, self.pid, self.firmware, self.profile, self.profile_count,
                        self.layer, self.layer_count, self.serial))


class SdcxLight:
    """ The 11-byte lighting block """

    def __init__(self, data=None):
        d = list(data or [1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        d += [0] * (LIGHT_LEN - len(d))
        self.type = d[0] or 1
        self.mode = d[2]
        self.brightness = d[3]
        self.speed = d[4]
        self.direction = d[5]
        self.fixed_color = d[6]
        self.single_color_index = d[7]
        self.h, self.s, self.v = d[8], d[9], d[10]

    def to_bytes(self):
        # as the vendor configurator writes it: mode 0 forces "fixed colour" off,
        # and the single-colour index is always written as 0
        return bytes([self.type, 0, self.mode, self.brightness, self.speed, self.direction,
                      0 if self.mode == 0 else self.fixed_color, 0, self.h, self.s, self.v])

    def to_dict(self):
        return {"mode": self.mode, "brightness": self.brightness, "speed": self.speed,
                "direction": self.direction, "fixed_color": self.fixed_color,
                "h": self.h, "s": self.s, "v": self.v}

    @classmethod
    def from_dict(cls, d):
        light = cls()
        for k in ["mode", "brightness", "speed", "direction", "fixed_color", "h", "s", "v"]:
            if k in d:
                setattr(light, k, int(d[k]) & 0xFF)
        return light

    def __eq__(self, other):
        return isinstance(other, SdcxLight) and self.to_bytes() == other.to_bytes()


class SdcxProtocol:

    def __init__(self, dev, send=sdcx_send):
        self.dev = dev
        self._send = send

    def send(self, payload):
        return self._send(self.dev, payload)

    # ------------------------------------------------------------- state

    def get_config(self):
        return SdcxConfig(self.send([5]))

    def set_profile(self, index):
        self.send([251, index])

    def set_auto_sleep(self, seconds):
        seconds = max(0, min(0xFFFF, int(seconds)))
        self.send([252, 2, 0, 0, _lo(seconds), _hi(seconds)])

    def factory_reset(self):
        self.send([15, 255])

    # ---------------------------------------------------------- bindings

    def read_slots(self, count, layer):
        """ Returns a list of (type, code1, code2, code3), one per slot """
        total = count * 4
        buf = bytearray(total)
        for off in range(0, total, READ_CHUNK):
            r = self.send([8, 58, _lo(off), _hi(off), 0, layer, 0])
            n = min(READ_CHUNK, total - off)
            buf[off:off + n] = r[8:8 + n]
        return [tuple(buf[i * 4:i * 4 + 4]) for i in range(count)]

    def write_slot(self, index, layer, raw):
        off = index * 4
        t, c1, c2, c3 = raw
        self.send([16, 7, _lo(off), _hi(off), 0, layer, 0, t, c1, c2, c3])

    def write_slots(self, raws, layer):
        flat = bytearray()
        for raw in raws:
            flat += bytes(raw)
        for off in range(0, len(flat), READ_CHUNK):
            chunk = flat[off:off + READ_CHUNK]
            self.send(bytes([9, len(chunk) + 3, _lo(off), _hi(off), 0, layer, 0]) + bytes(chunk))

    # ----------------------------------------------------- per-key colour

    def read_colors(self, count):
        total = count * 3
        buf = bytearray(total)
        for off in range(0, total, READ_CHUNK):
            r = self.send([19, 58, _lo(off), _hi(off)])
            n = min(READ_CHUNK, total - off)
            buf[off:off + n] = r[8:8 + n]
        return [tuple(buf[i * 3:i * 3 + 3]) for i in range(count)]

    def write_color(self, index, rgb):
        off = index * 3
        r, g, b = rgb
        self.send([20, 3, _lo(off), _hi(off), 0, 0, 0, r, g, b])

    # ----------------------------------------------------------- lighting

    def get_light(self):
        r = self.send([10])
        return SdcxLight(r[5:5 + LIGHT_LEN])

    def set_light(self, light):
        d = light.to_bytes()
        self.send(bytes([11, len(d), 0, 0]) + d)

    def apply_effect(self, mode):
        """ Asks the firmware for an effect's defaults, then applies them """
        r = self.send([22, 0, 0, 0, 1, 0, mode])
        d = bytearray(r[5:5 + LIGHT_LEN])
        d[2] = mode
        self.send(bytes([11, len(d), 0, 0]) + bytes(d))
        light = SdcxLight(d)
        light.mode = mode
        return light

    # ------------------------------------------------------------- macros

    def read_macro_buffer(self):
        buf = bytearray(MACRO_BUFFER)
        for off in range(0, MACRO_BUFFER, READ_CHUNK):
            n = min(READ_CHUNK, MACRO_BUFFER - off)
            r = self.send([12, n, _lo(off), _hi(off)])
            buf[off:off + n] = r[8:8 + n]
        return bytes(buf)

    def write_macro_buffer(self, data):
        for off in range(0, len(data), MACRO_WRITE_CHUNK):
            chunk = data[off:off + MACRO_WRITE_CHUNK]
            self.send(bytes([13, len(chunk), _lo(off), _hi(off)]) + bytes(chunk))

    def reset_macros(self):
        self.send([15, 4])


def le16(data, offset):
    return struct.unpack_from("<H", bytes(data), offset)[0]

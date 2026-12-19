# SPDX-License-Identifier: GPL-2.0-or-later
"""
The SDCX macro buffer, and its translation to and from Vial macro actions.

Buffer (4096 bytes):

    0..31     an LE16 pointer per macro, 16 of them
    32..63    0xFF padding
    64..4095  events, 4 bytes each: delayLo, delayHi, flags, code

    flags bit 7   last event of the macro
    flags bit 6   1 press, 0 release
    flags 0-5     2 key, 3 mouse button, 4 vertical wheel, 5 horizontal wheel

A pointer of 0xFFFF, or one whose low byte is 0, means the macro is empty. The
delay is the time in milliseconds after this event, before the next one.

Vial's actions map onto events like this:

    Text "ab"     press a, release a, press b, release b (US layout, as QMK's send_string)
    Tap X         press X, release X (with its modifiers around it, if any)
    Down / Up X   press X / release X
    Delay n       added to the delay of the event before it
"""
import struct

from keycodes.keycodes import Keycode
from macro.macro_action import ActionText, ActionTap, ActionDown, ActionUp, ActionDelay
from sdcx.keycodes import SdcxUnsupported, is_basic_hid, MOUSE_BUTTONS
from sdcx.protocol import MACRO_BUFFER, MACRO_SLOTS

HEADER = 64
CAPACITY = MACRO_BUFFER - HEADER
EVENT_SIZE = 4
MAX_DELAY = 0xFFFF

EV_KEY = 2
EV_MOUSE = 3
EV_WHEEL_V = 4
EV_WHEEL_H = 5

FLAG_LAST = 0x80
FLAG_PRESS = 0x40


class MacroEvent:

    def __init__(self, kind, code, press, delay=0):
        self.kind = kind
        self.code = code
        self.press = press
        self.delay = delay

    def __eq__(self, other):
        return (self.kind, self.code, self.press, self.delay) == \
               (other.kind, other.code, other.press, other.delay)

    def __repr__(self):
        return "MacroEvent({}, 0x{:02X}, {}, {})".format(self.kind, self.code,
                                                         "down" if self.press else "up", self.delay)


# ------------------------------------------------------------------ buffer codec

def decode_buffer(data):
    """ 4096-byte buffer -> list of MACRO_SLOTS lists of MacroEvent """
    data = bytes(data) + b"\x00" * max(0, MACRO_BUFFER - len(data))
    macros = []
    for i in range(MACRO_SLOTS):
        lo, hi = data[2 * i], data[2 * i + 1]
        ptr = lo | (hi << 8)
        events = []
        if not ((lo == 0xFF and hi == 0xFF) or lo == 0 or ptr >= MACRO_BUFFER):
            guard = 0
            while guard < 1024 and ptr + EVENT_SIZE <= MACRO_BUFFER:
                guard += 1
                delay, flags, code = struct.unpack_from("<HBB", data, ptr)
                if flags == 0:
                    break
                kind = flags & 0x3F
                if kind not in (EV_KEY, EV_WHEEL_V, EV_WHEEL_H):
                    kind = EV_MOUSE
                events.append(MacroEvent(kind, code, bool(flags & FLAG_PRESS), delay))
                ptr += EVENT_SIZE
                if flags & FLAG_LAST:
                    break
        macros.append(events)
    return macros


def encoded_size(macros):
    """ Bytes of event area the macros need, including alignment padding """
    ptr = HEADER
    for events in macros[:MACRO_SLOTS]:
        if not events:
            continue
        if ptr & 0xFF == 0:
            ptr += EVENT_SIZE
        ptr += EVENT_SIZE * len(events)
    return ptr - HEADER


def encode_buffer(macros):
    """ list of lists of MacroEvent -> 4096-byte buffer """
    if len(macros) > MACRO_SLOTS:
        raise ValueError("the keypad holds {} macros".format(MACRO_SLOTS))
    if encoded_size(macros) > CAPACITY:
        raise SdcxUnsupported("the macros need {} bytes but the keypad holds {}"
                              .format(encoded_size(macros), CAPACITY))

    out = bytearray(MACRO_BUFFER)
    out[0:HEADER] = b"\xFF" * HEADER
    ptr = HEADER
    for i, events in enumerate(macros):
        if not events:
            continue
        # a pointer whose low byte is 0 reads as "empty"; never start a macro there
        if ptr & 0xFF == 0:
            ptr += EVENT_SIZE
        struct.pack_into("<H", out, 2 * i, ptr)
        for j, ev in enumerate(events):
            flags = ev.kind & 0x3F
            if ev.press:
                flags |= FLAG_PRESS
            if j == len(events) - 1:
                flags |= FLAG_LAST
            delay = max(0, min(MAX_DELAY, int(ev.delay)))
            struct.pack_into("<HBB", out, ptr, delay, flags, ev.code & 0xFF)
            ptr += EVENT_SIZE
    return bytes(out)


# ------------------------------------------------------- Vial actions -> events

# US layout, matching QMK's send_string
_CHARS = {}
for _i, _c in enumerate("abcdefghijklmnopqrstuvwxyz"):
    _CHARS[_c] = (0x04 + _i, False)
    _CHARS[_c.upper()] = (0x04 + _i, True)
for _i, (_c, _s) in enumerate(zip("1234567890", "!@#$%^&*()")):
    _CHARS[_c] = (0x1E + _i, False)
    _CHARS[_s] = (0x1E + _i, True)
for _c, _s, _code in [("-", "_", 0x2D), ("=", "+", 0x2E), ("[", "{", 0x2F), ("]", "}", 0x30),
                      ("\\", "|", 0x31), (";", ":", 0x33), ("'", "\"", 0x34), ("`", "~", 0x35),
                      (",", "<", 0x36), (".", ">", 0x37), ("/", "?", 0x38)]:
    _CHARS[_c] = (_code, False)
    _CHARS[_s] = (_code, True)
_CHARS["\n"] = (0x28, False)
_CHARS["\t"] = (0x2B, False)
_CHARS[" "] = (0x2C, False)

LSHIFT = 0xE1


def _keycode_events(kc, press):
    """ Events for pressing (or releasing) one Vial keycode """
    code = Keycode.deserialize(kc)

    for name, mask in MOUSE_BUTTONS:
        if code == Keycode.deserialize(name):
            return [MacroEvent(EV_MOUSE, mask, press)]

    wheels = {"KC_WH_U": (EV_WHEEL_V, 1), "KC_WH_D": (EV_WHEEL_V, 255),
              "KC_WH_R": (EV_WHEEL_H, 1), "KC_WH_L": (EV_WHEEL_H, 255)}
    for name, (kind, value) in wheels.items():
        if code == Keycode.deserialize(name):
            # a wheel step is a single event; it happens on "press"
            return [MacroEvent(kind, value, True)] if press else []

    if code < 0x2000:
        mods, base = (code >> 8) & 0x1F, code & 0xFF
        if base and is_basic_hid(base):
            mod_keys = []
            for bit in range(4):
                if mods & (1 << bit):
                    mod_keys.append(0xE0 + bit + (4 if mods & 0x10 else 0))
            if press:
                keys = mod_keys + [base]
            else:
                keys = [base] + list(reversed(mod_keys))
            return [MacroEvent(EV_KEY, k, press) for k in keys]

    raise SdcxUnsupported("{} cannot be used in a macro on this keypad: macros hold keyboard keys, "
                          "mouse buttons and the wheel".format(Keycode.serialize(code)))


def actions_to_events(actions):
    """ One Vial macro (list of actions) -> list of MacroEvent """
    events = []

    def add_delay(ms):
        if events:
            events[-1].delay = min(MAX_DELAY, events[-1].delay + ms)
        # a delay before the first event cannot be stored: the keypad's delays
        # follow an event. It is dropped.

    for act in actions:
        if isinstance(act, ActionText):
            for ch in act.text:
                if ch not in _CHARS:
                    raise SdcxUnsupported("the character {!r} cannot be typed by the keypad".format(ch))
                code, shift = _CHARS[ch]
                if shift:
                    events.append(MacroEvent(EV_KEY, LSHIFT, True))
                events.append(MacroEvent(EV_KEY, code, True))
                events.append(MacroEvent(EV_KEY, code, False))
                if shift:
                    events.append(MacroEvent(EV_KEY, LSHIFT, False))
        elif isinstance(act, ActionTap):
            for kc in act.sequence:
                events += _keycode_events(kc, True)
                events += _keycode_events(kc, False)
        elif isinstance(act, ActionDown):
            for kc in act.sequence:
                events += _keycode_events(kc, True)
        elif isinstance(act, ActionUp):
            for kc in act.sequence:
                events += _keycode_events(kc, False)
        elif isinstance(act, ActionDelay):
            add_delay(int(act.delay))
        else:
            raise SdcxUnsupported("unsupported macro action {}".format(act))
    return events


# ------------------------------------------------------- events -> Vial actions

def _event_keycode(ev):
    if ev.kind == EV_KEY:
        return Keycode.serialize(ev.code)
    if ev.kind == EV_MOUSE:
        for name, mask in MOUSE_BUTTONS:
            if mask == ev.code:
                return name
        return None
    if ev.kind == EV_WHEEL_V:
        return "KC_WH_U" if ev.code == 1 else "KC_WH_D"
    if ev.kind == EV_WHEEL_H:
        return "KC_WH_R" if ev.code == 1 else "KC_WH_L"
    return None


def events_to_actions(events):
    """ list of MacroEvent -> one Vial macro (list of actions) """
    steps = []
    for ev in events:
        kc = _event_keycode(ev)
        if kc is not None:
            if ev.kind in (EV_WHEEL_V, EV_WHEEL_H):
                steps.append(("tap", kc))
            else:
                steps.append(("down" if ev.press else "up", kc))
        if ev.delay:
            steps.append(("delay", ev.delay))

    # press X immediately followed by release X is a tap
    merged = []
    for step in steps:
        if step[0] == "up" and merged and merged[-1] == ("down", step[1]):
            merged[-1] = ("tap", step[1])
        else:
            merged.append(step)

    # consecutive steps of the same kind become one multi-key action
    actions = []
    for kind, arg in merged:
        if kind == "delay":
            actions.append(ActionDelay(arg))
            continue
        cls = {"tap": ActionTap, "down": ActionDown, "up": ActionUp}[kind]
        if actions and type(actions[-1]) is cls:
            actions[-1].sequence.append(arg)
        else:
            actions.append(cls([arg]))
    return actions

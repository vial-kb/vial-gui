# SPDX-License-Identifier: GPL-2.0-or-later
"""
Translation between an SDCX slot binding and a QMK keycode.

A slot binding is 4 bytes: type, code1, code2, code3.

    type 16  mouse button   c1 mask (1 L, 2 R, 4 M, 8 back, 16 fwd); c3 wheel (1 up, 255 down)
    type 17  pointer move   c1 bit3 = up, bit7 = left; c2 px horizontal; c3 px vertical
    type 19  disabled
    type 31  lighting / keypad action, c1 = action
    type 32  keyboard key   c1 modifier mask, c2 HID usage
    type 48  consumer key   c1 | c2 << 8 = HID consumer usage
    type 64  system         c1: 1 power, 2 sleep, 4 wake
    type 96  macro          c1 macro index, c2 repeat count
    type 112 profile wheel  c1: 1 up, 255 down
    type 128 open a website (uses a separate URL buffer)

Type 32's modifier mask is bit 0 LCtrl, 1 LShift, 2 LAlt, 3 LWin, 4 RCtrl,
5 RShift, 6 RAlt, 7 RWin. The low nibble is exactly QMK's left-hand mod bits
and the high nibble QMK's right-hand bits, so LCTL(KC_C) is (32, 0x01, 0x06).
QMK cannot mix left and right modifiers in one keycode; such bindings are kept
as-is and shown as "Vendor binding".

Keycodes are handled as integers in Vial's v6 numbering (QMK 0.20+), which the
SdcxKeyboard selects by reporting Vial protocol 6.
"""
from keycodes.keycodes import Keycode

T_NONE = 0
T_MOUSE = 16
T_POINTER = 17
T_DISABLED = 19
T_LIGHT = 31
T_KEY = 32
T_COMBO = 33
T_CONSUMER = 48
T_SYSTEM = 64
T_MACRO = 96
T_PROFILE = 112
T_WEBSITE = 128

DISABLED = (T_DISABLED, 0, 0, 0)

POINTER_STEP = 10

# placeholder keycode for a binding Vial cannot express (pointer move with a
# diagonal, open a website, mixed left/right modifiers...). It keeps whatever
# the slot holds; it cannot be assigned to another key.
VENDOR_KEYCODE = "USER00"


class SdcxUnsupported(Exception):
    """ A keycode the keypad cannot store """


# custom keycodes, in USERxx order: (name, label, description, raw binding)
CUSTOM_KEYCODES = [
    ("SDCX_VENDOR", "Vendor\nbinding",
     "A vendor binding Vial cannot display (e.g. pointer move, open a website). "
     "It is kept as it is; to change it, assign another keycode.", None),
    ("SDCX_PROFILE", "Profile\nswitch", "Switch to the next profile", (T_LIGHT, 19, 0, 0)),
    ("SDCX_PROFILE_UP", "Profile\n+", "Profile wheel: next profile", (T_PROFILE, 1, 0, 0)),
    ("SDCX_PROFILE_DOWN", "Profile\n-", "Profile wheel: previous profile", (T_PROFILE, 255, 0, 0)),
    ("SDCX_LIGHT_DIR", "Light\ndirection", "Reverse the direction of the lighting effect", (T_LIGHT, 20, 0, 0)),
    ("SDCX_LOCK", "Lock\nkeypad", "Lock or unlock the keypad", (T_LIGHT, 25, 0, 0)),
]


def custom_keycodes_definition():
    """ "customKeycodes" for the generated Vial definition """
    return [{"name": name, "title": desc, "shortName": label} for name, label, desc, _ in CUSTOM_KEYCODES]


# lighting actions (type 31), from the vendor keycode catalogue:
# 0 light on/off, 1 brightness+, 2 brightness-, 3 next effect, 4 next colour,
# 5 speed+, 6 speed-
LIGHT_ACTIONS = [
    ("RGB_TOG", 0), ("RGB_VAI", 1), ("RGB_VAD", 2), ("RGB_MOD", 3),
    ("RGB_HUI", 4), ("RGB_SPI", 5), ("RGB_SPD", 6),
]
# RGB Matrix spellings of the same actions, accepted when writing
LIGHT_ALIASES = [
    ("RM_TOGG", 0), ("RM_VALU", 1), ("RM_VALD", 2), ("RM_NEXT", 3),
    ("RM_HUEU", 4), ("RM_SPDU", 5), ("RM_SPDD", 6),
]

# HID consumer usages
CONSUMER = [
    ("KC_VOLU", 0x0E9), ("KC_VOLD", 0x0EA), ("KC_MUTE", 0x0E2),
    ("KC_MPLY", 0x0CD), ("KC_MSTP", 0x0B7), ("KC_MPRV", 0x0B6), ("KC_MNXT", 0x0B5),
    ("KC_MFFD", 0x0B3), ("KC_MRWD", 0x0B4), ("KC_EJCT", 0x0B8),
    ("KC_BRIU", 0x06F), ("KC_BRID", 0x070),
    ("KC_MSEL", 0x183), ("KC_MAIL", 0x18A), ("KC_CALC", 0x192), ("KC_MYCM", 0x194),
    ("KC_WSCH", 0x221), ("KC_WHOM", 0x223), ("KC_WBAK", 0x224), ("KC_WFWD", 0x225),
    ("KC_WSTP", 0x226), ("KC_WREF", 0x227), ("KC_WFAV", 0x22A),
]

SYSTEM = [("KC_PWR", 1), ("KC_SLEP", 2), ("KC_WAKE", 4)]

MOUSE_BUTTONS = [("KC_BTN1", 1), ("KC_BTN2", 2), ("KC_BTN3", 4), ("KC_BTN4", 8), ("KC_BTN5", 16)]
MOUSE_WHEEL = [("KC_WH_U", 1), ("KC_WH_D", 255)]

MACRO_COUNT = 16


def is_basic_hid(code):
    """ Keyboard usages the keypad and QMK number the same way """
    return 0x04 <= code <= 0xA4 or 0xE0 <= code <= 0xE7


def _kc(name):
    return Keycode.deserialize(name)


def _name(code):
    return Keycode.serialize(code)


def _decode_key(c1, c2):
    mods, hid = c1, c2
    if hid == 0:
        if mods == 0:
            return "KC_NO"
        # modifier-only binding: the lowest modifier becomes the key
        bit = (mods & -mods).bit_length() - 1
        hid = 0xE0 + bit
        mods &= ~(1 << bit)
    elif not is_basic_hid(hid):
        return None

    left, right = mods & 0x0F, (mods >> 4) & 0x0F
    if left and right:
        return None
    qmk_mods = left if left else (right | 0x10 if right else 0)
    return _name((qmk_mods << 8) | hid)


def decode(raw):
    """ Slot binding -> qmk_id, or None if Vial cannot express it """
    t, c1, c2, c3 = raw

    if t in (T_NONE, T_DISABLED):
        return "KC_NO"
    if t == T_KEY:
        return _decode_key(c1, c2)
    if t == T_CONSUMER:
        usage = c1 | (c2 << 8)
        for name, u in CONSUMER:
            if u == usage:
                return name
        return None
    if t == T_SYSTEM:
        for name, v in SYSTEM:
            if v == c1:
                return name
        return None
    if t == T_MOUSE:
        if c1 == 0:
            for name, v in MOUSE_WHEEL:
                if v == c3:
                    return name
            return None
        if c3 == 0:
            for name, v in MOUSE_BUTTONS:
                if v == c1:
                    return name
        return None
    if t == T_POINTER:
        horiz, vert = c2, c3
        if horiz and not vert:
            return "KC_MS_L" if c1 & 0x80 else "KC_MS_R"
        if vert and not horiz:
            return "KC_MS_U" if c1 & 0x08 else "KC_MS_D"
        return None
    if t == T_MACRO:
        if c1 < MACRO_COUNT:
            return "M{}".format(c1)
        return None
    if t == T_LIGHT:
        for name, v in LIGHT_ACTIONS:
            if v == c1:
                return name
    for x, (name, label, desc, binding) in enumerate(CUSTOM_KEYCODES):
        if binding is not None and binding == (t, c1, c2, c3):
            return "USER{:02}".format(x)
    return None


def decode_display(raw):
    """ Like decode(), but never None: falls back to the vendor placeholder """
    kc = decode(raw)
    return VENDOR_KEYCODE if kc is None else kc


def encode(qmk_id):
    """ qmk_id -> slot binding; raises SdcxUnsupported """
    code = _kc(qmk_id)

    if code == 0:
        return DISABLED

    for table, make in [
        (CONSUMER, lambda u: (T_CONSUMER, u & 0xFF, u >> 8, 0)),
        (SYSTEM, lambda v: (T_SYSTEM, v, 0, 0)),
        (MOUSE_BUTTONS, lambda v: (T_MOUSE, v, 0, 0)),
        (MOUSE_WHEEL, lambda v: (T_MOUSE, 0, 0, v)),
        (LIGHT_ACTIONS + LIGHT_ALIASES, lambda v: (T_LIGHT, v, 0, 0)),
    ]:
        for name, value in table:
            if code == _kc(name):
                return make(value)

    pointer = {
        "KC_MS_U": (T_POINTER, 0x08, 0, POINTER_STEP),
        "KC_MS_D": (T_POINTER, 0x00, 0, POINTER_STEP),
        "KC_MS_L": (T_POINTER, 0x80, POINTER_STEP, 0),
        "KC_MS_R": (T_POINTER, 0x00, POINTER_STEP, 0),
    }
    for name, raw in pointer.items():
        if code == _kc(name):
            return raw

    for x in range(MACRO_COUNT):
        if code == _kc("M{}".format(x)):
            return (T_MACRO, x, 1, 0)

    for x, (name, label, desc, binding) in enumerate(CUSTOM_KEYCODES):
        if code == _kc("USER{:02}".format(x)):
            if binding is None:
                raise SdcxUnsupported("\"Vendor binding\" only keeps an existing vendor binding; "
                                      "it cannot be assigned")
            return binding

    # keyboard key, optionally with modifiers: QMK's QK_MODS range is 0x0000-0x1FFF
    if code < 0x2000:
        mods, base = (code >> 8) & 0x1F, code & 0xFF
        if base and not is_basic_hid(base):
            raise SdcxUnsupported("{} is not a key the keypad can send".format(qmk_id))
        mask = (mods & 0x0F) << 4 if mods & 0x10 else mods & 0x0F
        return (T_KEY, mask, base, 0)

    raise SdcxUnsupported("{} has no equivalent on this keypad".format(qmk_id))


def is_supported(qmk_id):
    """ Whether a keycode button should be offered for this keypad """
    if qmk_id == VENDOR_KEYCODE:
        return False
    if qmk_id.endswith("(kc)"):
        qmk_id = qmk_id.replace("(kc)", "(KC_A)")
    try:
        code = Keycode.deserialize(qmk_id, reraise=True)
    except Exception:
        return False
    if code == 1:
        # KC_TRNS: the keypad has no transparency between layers
        return False
    try:
        encode(code)
    except SdcxUnsupported:
        return False
    return True

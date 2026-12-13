# SPDX-License-Identifier: GPL-2.0-or-later
"""
Support for SDCX-family macro keypads (vendor configurator at sdcx-tech.com).

These keypads do not run QMK, VIA or Vial firmware. They speak a vendor HID
protocol on a separate interface (usage page 0xFF00, usage 0x02) with 64-byte
reports. This package is a translation layer: it reads and writes the keypad
in its own protocol and presents it to the rest of Vial as an ordinary
Vial keyboard (keymap, encoders, macros, lighting).

    transport.py   64-byte request/reply framing over hidapi
    protocol.py    every vendor command (command 6 and its subcommands)
    models.py      known keypads: drawing, matrix, and slot numbering
    keycodes.py    vendor binding <-> QMK keycode translation
    macros.py      vendor macro buffer <-> Vial macro actions
    keyboard.py    SdcxKeyboard, the Keyboard subclass the editors talk to

Firmware-update commands (85 and 90) are never sent from here.
"""

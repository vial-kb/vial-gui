# SDCX keypads in Vial

Vial can configure SDCX-family macro keypads, which run the vendor's own
firmware rather than QMK. Supported so far:

| Model | VID:PID | Default slot numbering |
|---|---|---|
| k16_n3: 16 keys, 3 dials | `36ae:2475` | `stride7` |
| k16_n3 twin | `0816:2475` | `compact` |
| k16_n3 twin | `6d7d:dcfc` | `compact` |

Plug the keypad in and it appears in the device list as `… [SDCX]`. Nothing
needs to be flashed, and nothing is flashed: Vial never sends the vendor's
firmware-update commands.

On Linux, install `misc/60-vial-sdcx.rules` first (see the comments in it).

## How it works

These keypads speak a vendor HID protocol on a separate interface (usage page
`0xFF00`, usage `0x02`, 64-byte reports). `src/main/python/sdcx/` is a
translation layer: `SdcxKeyboard` subclasses Vial's `Keyboard`, reads the
keypad in its own protocol, and presents it to the editors as an ordinary Vial
keyboard. Each edit is translated back into vendor commands.

| Vial | SDCX keypad |
|---|---|
| Keymap: 16 keys and 3 dial presses | binding slots, through the model's slot map |
| Encoders: turn left / turn right | binding slots, through the model's slot map |
| Keycodes | 4-byte bindings: key + modifiers, media, system, mouse, macro, lighting |
| Macros M0–M15 | the 4 KB macro buffer: keys, mouse buttons, wheel, delays |
| Lighting tab | effect, brightness, speed, direction, colour, per-key colours |
| Device tab (new) | profile, slot numbering, auto sleep, erase macros, factory reset |
| Save / load layout (`.vil`) | saved byte for byte, including bindings Vial cannot show |

The keycode picker only offers what the keypad can store. Layer keys, tap
dance, combos, key overrides, QMK settings, the matrix tester and the security
menu have no equivalent on this firmware and are hidden.

### What doesn't map one to one

- **Vendor bindings.** Pointer moves with a diagonal, "open a website", and
  shortcuts that mix left and right modifiers show as *Vendor binding*. They
  are kept unchanged until you assign something else to that key.
- **Macros.** A macro can hold keyboard keys, mouse buttons, the wheel and
  delays. Media keys can't go in a macro. Text is typed with the US layout,
  like QMK's `send_string`. A delay before a macro's first event can't be
  stored and is dropped. A macro reads back as presses and taps, not as text.
- **Lighting keycodes.** RGB Toggle, Mode +, Hue +, Bright ±, Effect ± map to
  the keypad's light on/off, next effect, next colour, brightness and speed
  keys. The *User* tab holds the keypad's own actions: profile switch, profile
  ±, light direction and keypad lock.

### Slot numbering

The firmware never reports where each physical key sits in its binding table,
and the vendor ships no layout file for `36ae:2475`. Two numberings are
possible, and both are offered in the **Device** tab:

- `stride7`: keys `0-3, 7-10, 14-17, 21-24`; dial *n* is at `7n+4` (press),
  `7n+5` (left) and `7n+6` (right).
- `compact`: keys `0-15`; dial *n* is at `16+3n` (press), `17+3n` (right) and
  `18+3n` (left).

**Check...** reads the bindings already loaded and suggests the numbering
whose dial slots hold volume/mute, which is how the dials leave the factory.
If the dials were already rebound, pick one, bind a key, and press it. If the
wrong key responds, switch. The choice is remembered for each VID:PID.

## Tests

`src/main/python/test/sdcx_fake.py` simulates the keypad's firmware.
`test_sdcx.py` covers the codecs and the adapter, and `test_gui_sdcx.py` runs
the main window against the simulated keypad.

# SPDX-License-Identifier: GPL-2.0-or-later
"""
Known SDCX keypads.

The firmware never reports its own geometry: the configuration reply has no key
count. Where each physical key lives in the firmware's binding table (its
"slot") therefore has to be known in advance. That is what a model describes:

  - the drawing, as a Vial KLE keymap with a synthetic matrix
  - the slot of every matrix position and every encoder direction

The k16_n3 (36ae:2475) ships with no vendor layout file, so its numbering was
inferred. Two candidates exist and both are offered (see SLOT_MAPS):

               stride7 (36ae default)        compact (0816 / 6d7d twins)
  keys         0-3, 7-10, 14-17, 21-24        0-15
  dial 1       press 4,  ccw 5,  cw 6         press 16, cw 17, ccw 18
  dial 2       press 11, ccw 12, cw 13        press 19, cw 20, ccw 21
  dial 3       press 18, ccw 19, cw 20        press 22, cw 23, ccw 24

Within a dial's three slots the turn order differs between vendor ids too:
36ae files store press, ccw, cw while 0816 files store press, cw, ccw.
"""
from collections import OrderedDict


class SlotMap:

    def __init__(self, name, slot_count, pads, encoders, description):
        """
        pads: slot of each pad key, row-major
        encoders: one dict per encoder with "press", "ccw" and "cw" slots
        """
        self.name = name
        self.slot_count = slot_count
        self.pads = list(pads)
        self.encoders = [dict(e) for e in encoders]
        self.description = description

    def all_encoder_slots(self):
        out = []
        for e in self.encoders:
            out += [e["press"], e["ccw"], e["cw"]]
        return out


class Effect:

    def __init__(self, value, name, brightness, speed, color, direction, per_key=False):
        self.value = value
        self.name = name
        self.brightness = brightness
        self.speed = speed
        self.color = color
        self.direction = direction
        self.per_key = per_key


class SdcxModel:

    def __init__(self, key, name, pad_rows, pad_cols, encoder_count, slot_maps, default_slot_map,
                 effects, brightness_levels=5, speed_levels=5):
        self.key = key
        self.name = name
        self.pad_rows = pad_rows
        self.pad_cols = pad_cols
        self.encoder_count = encoder_count
        self.slot_maps = OrderedDict((m.name, m) for m in slot_maps)
        self.default_slot_map = default_slot_map
        self.effects = effects
        self.brightness_levels = brightness_levels
        self.speed_levels = speed_levels

    # Vial matrix: pads occupy (row, col) for col < pad_cols; the press of
    # encoder i sits at (i, pad_cols)
    @property
    def rows(self):
        return max(self.pad_rows, self.encoder_count)

    @property
    def cols(self):
        return self.pad_cols + (1 if self.encoder_count else 0)

    @property
    def max_slot_count(self):
        return max(m.slot_count for m in self.slot_maps.values())

    def slot_map(self, name):
        return self.slot_maps.get(name) or self.slot_maps[self.default_slot_map]

    def slot_for_matrix(self, slot_map, row, col):
        m = self.slot_map(slot_map)
        if col < self.pad_cols:
            return m.pads[row * self.pad_cols + col]
        return m.encoders[row]["press"]

    def slot_for_encoder(self, slot_map, idx, direction):
        """ direction follows Vial: 0 counter-clockwise, 1 clockwise """
        return self.slot_map(slot_map).encoders[idx]["ccw" if direction == 0 else "cw"]

    def pad_slots(self, slot_map):
        return list(self.slot_map(slot_map).pads)

    def effect(self, mode):
        for e in self.effects:
            if e.value == mode:
                return e
        return None

    def definition(self, vid, pid, custom_keycodes):
        """ A Vial keyboard definition (as the firmware would provide it) for this model """
        keymap = []
        for r in range(self.rows):
            row = []
            if r < self.pad_rows:
                row += ["{},{}".format(r, c) for c in range(self.pad_cols)]
            if r < self.encoder_count:
                gap = 0.5 + (0 if r < self.pad_rows else self.pad_cols)
                row += [{"x": gap},
                        "{},0\n\n\n\n\n\n\n\n\ne".format(r),
                        "{},{}".format(r, self.pad_cols),
                        "{},1\n\n\n\n\n\n\n\n\ne".format(r)]
            keymap.append(row)

        return {
            "name": self.name,
            "vendorId": "0x{:04X}".format(vid),
            "productId": "0x{:04X}".format(pid),
            "matrix": {"rows": self.rows, "cols": self.cols},
            "layouts": {"keymap": keymap},
            "customKeycodes": custom_keycodes,
        }


# effects as declared in the vendor's own layout for this model
K16_N3_EFFECTS = [
    Effect(0, "Off", brightness=False, speed=False, color=False, direction=False),
    Effect(1, "Static", brightness=True, speed=False, color=True, direction=False),
    Effect(2, "Breathing", brightness=True, speed=True, color=True, direction=False),
    Effect(3, "Light on press", brightness=True, speed=True, color=True, direction=False),
    Effect(4, "Spectrum", brightness=True, speed=True, color=True, direction=False),
    Effect(5, "Per-key colours", brightness=True, speed=False, color=False, direction=False, per_key=True),
]

STRIDE7 = SlotMap(
    "stride7", 28,
    pads=[r * 7 + c for r in range(4) for c in range(4)],
    encoders=[{"press": 7 * i + 4, "ccw": 7 * i + 5, "cw": 7 * i + 6} for i in range(3)],
    description="Rows of seven slots: four keys, then that row's dial (press, ccw, cw). "
                "How every other 36ae keypad is numbered.",
)

COMPACT = SlotMap(
    "compact", 25,
    pads=list(range(16)),
    encoders=[{"press": 16 + 3 * i, "cw": 17 + 3 * i, "ccw": 18 + 3 * i} for i in range(3)],
    description="Keys 0-15, then the dials (press, cw, ccw). "
                "How the 0816:2475 and 6d7d:dcfc twins are numbered.",
)


def _k16_n3(default):
    return SdcxModel(
        key="k16_n3", name="SDCX k16_n3",
        pad_rows=4, pad_cols=4, encoder_count=3,
        slot_maps=[STRIDE7, COMPACT], default_slot_map=default,
        effects=K16_N3_EFFECTS,
    )


# (vid, pid) -> model. The same case ships under several vendor ids with a
# different default numbering.
SDCX_MODELS = {
    (0x36AE, 0x2475): _k16_n3("stride7"),
    (0x0816, 0x2475): _k16_n3("compact"),
    (0x6D7D, 0xDCFC): _k16_n3("compact"),
}


def find_model(vid, pid):
    return SDCX_MODELS.get((vid, pid))

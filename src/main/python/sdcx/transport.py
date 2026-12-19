# SPDX-License-Identifier: GPL-2.0-or-later
"""
Request/reply framing for the SDCX vendor interface.

    out : report id 0, 64 bytes  -> [cmd, subcmd, len, offLo, offHi, ...]
    in  : 64 bytes               -> [cmd, subcmd, len, offLo, offHi, ...data]

Reports that begin AA FA are unsolicited lighting notifications, not replies,
and are skipped. The firmware does not tolerate overlapping commands, so every
write waits for its reply before the next one goes out.
"""
import logging
import time

REPORT_SIZE = 64

# command byte for every configuration request
CMD_DATA = 6

# firmware update commands: listed so nothing ever reuses them by accident.
# Nothing in Vial sends these to an SDCX keypad.
CMD_IAP = 85
CMD_ARTERY_IAP = 90

USAGE_PAGE = 0xFF00
USAGE = 0x02


class SdcxTransportError(RuntimeError):
    pass


def frame(payload):
    """ Builds the 64-byte report for CMD_DATA + payload """
    payload = bytes(bytearray(payload))
    if len(payload) > REPORT_SIZE - 1:
        raise ValueError("SDCX payload too long: {} bytes".format(len(payload)))
    out = bytes([CMD_DATA]) + payload
    return out + b"\x00" * (REPORT_SIZE - len(out))


def is_light_notification(data):
    return len(data) >= 2 and data[0] == 0xAA and data[1] == 0xFA


def _drain(dev, limit=32):
    """ Discards input reports nobody asked for, so the next read is our reply """
    for _ in range(limit):
        try:
            data = dev.read(REPORT_SIZE, timeout_ms=1)
        except (OSError, ValueError):
            return
        if not data:
            return


def sdcx_send(dev, payload, retries=3, timeout_ms=1000):
    """
    Sends one configuration command and returns the 64-byte reply.

    payload excludes the command byte, i.e. [5] reads the configuration.
    """
    out = frame(payload)
    last_error = None

    for attempt in range(retries):
        if attempt:
            time.sleep(0.1)
        try:
            _drain(dev)
            # leading 0x00 is the report id for hidapi (unnumbered reports)
            written = dev.write(b"\x00" + out)
            if written is not None and written < 0:
                last_error = "write failed"
                continue

            deadline = time.monotonic() + timeout_ms / 1000.0
            while True:
                remaining = int((deadline - time.monotonic()) * 1000)
                if remaining <= 0:
                    last_error = "no reply within {} ms".format(timeout_ms)
                    break
                data = bytes(dev.read(REPORT_SIZE, timeout_ms=remaining))
                if not data:
                    continue
                if is_light_notification(data):
                    continue
                return data + b"\x00" * (REPORT_SIZE - len(data))
        except OSError as e:
            last_error = str(e)
            continue

    logging.warning("SDCX: command %s failed: %s", bytes(payload[:4]).hex(), last_error)
    raise SdcxTransportError("the SDCX keypad did not answer ({})".format(last_error))

"""Bounded JSON Lines framing and controller input validation."""

import json
import re

VERSION = 1
MAX_FRAME = 4096
FRAME_TIMEOUT = 3
SECURITY = ("wpa2-personal", "wpa3-personal")
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,64}")
PASSPHRASE = re.compile(r"[ -~]{8,63}")
PSK = re.compile(r"[0-9A-Fa-f]{64}")
SSID_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\ufeff]")
CLOSE_REASONS = ("success", "cancelled", "timeout", "host_stale", "expired", "user_cancelled")

CONTROLLER_FIELDS = {
    "hello": {"role", "firmware", "boot_id"},
    "setup_open": {"id", "session", "source"},
    "scan_request": {"id", "session"},
    "credentials_submit": {"id", "session", "ssid", "password", "security", "hidden"},
    "setup_close": {"session", "reason"},
}


def unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate field")
        obj[key] = value
    return obj


def reject_constant(_value):
    raise ValueError("invalid JSON number")


def valid_ssid(value):
    if not isinstance(value, str) or SSID_CONTROLS.search(value):
        return False
    try:
        return 1 <= len(value.encode("utf-8")) <= 32
    except UnicodeError:
        return False


def valid_password(password, security):
    return isinstance(password, str) and (
        PASSPHRASE.fullmatch(password) is not None
        or (security == "wpa2-personal" and PSK.fullmatch(password) is not None)
    )


def controller_message(line):
    try:
        obj = json.loads(
            line.decode("utf-8"), object_pairs_hook=unique_fields, parse_constant=reject_constant
        )
    except (ValueError, RecursionError):
        return None
    if not isinstance(obj, dict) or type(obj.get("v")) is not int or obj["v"] != VERSION:
        return None

    message_type = obj.get("type")
    if not isinstance(message_type, str) or message_type not in CONTROLLER_FIELDS:
        return None
    if obj.keys() != CONTROLLER_FIELDS[message_type] | {"v", "type"}:
        return None

    for key in ("id", "session", "boot_id", "firmware"):
        if key in obj and (
            not isinstance(obj[key], str)
            or not (IDENTIFIER.fullmatch(obj[key]) if key != "firmware"
                    else re.fullmatch(r"[A-Za-z0-9._+-]{1,64}", obj[key]))
        ):
            return None

    if message_type == "hello" and obj["role"] != "controller":
        return None
    if message_type == "setup_open" and obj["source"] != "physical_button":
        return None
    if message_type == "setup_close" and obj["reason"] not in CLOSE_REASONS:
        return None
    if message_type == "credentials_submit" and (
        not valid_ssid(obj["ssid"])
        or obj["security"] not in SECURITY
        or not valid_password(obj["password"], obj["security"])
        or type(obj["hidden"]) is not bool
    ):
        return None
    return obj


class FrameReader:
    def __init__(self):
        self.buffer = bytearray()
        self.started = None
        self.discarding = False

    def feed(self, data, now):
        """Drop the whole line on overflow or timeout, then resynchronize at LF."""
        if self.started is not None and now - self.started >= FRAME_TIMEOUT:
            self.buffer.clear()
            self.discarding = True
        for byte in data:
            if byte == 10:
                if not self.discarding and self.buffer:
                    message = controller_message(bytes(self.buffer))
                    if message is not None:
                        yield message
                self.buffer.clear()
                self.started = None
                self.discarding = False
            elif not self.discarding:
                if len(self.buffer) >= MAX_FRAME:
                    self.buffer.clear()
                    self.discarding = True
                else:
                    if self.started is None:
                        self.started = now
                    self.buffer.append(byte)


def encode(message_type, **fields):
    payload = json.dumps(
        {"v": VERSION, "type": message_type, **fields},
        ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    if len(payload) > MAX_FRAME:
        raise ValueError("serial frame too large")
    return payload + b"\n"


def scan_frame(request_id, networks):
    rows = []
    for network in networks:
        if len(rows) >= 24:
            break
        ssid = network.get("ssid")
        security = network.get("security")
        signal = network.get("signal")
        if (
            valid_ssid(ssid)
            and security in (*SECURITY, "unsupported", "open", "enterprise")
            and type(signal) is int and 0 <= signal <= 100
        ):
            rows.append({"ssid": ssid, "security": security, "signal": signal})
    while True:
        try:
            return encode("scan_result", id=request_id, networks=rows)
        except ValueError:
            rows.pop()

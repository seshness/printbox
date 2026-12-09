"""Select an exact CUPS driver for one attached legacy USB printer."""

import re
from pathlib import Path

USB_DEVICES = Path("/sys/bus/usb/devices")
USB_DEVICE_NAME = re.compile(r"[0-9]+-[0-9]+(?:\.[0-9]+)*")
USB_URI = re.compile(r"usb://[^/:@?#\s]+/[^?#\s]+(?:\?[^#\s]+)?")


def printer_protocols(descriptors):
    """Read every interface descriptor, including inactive alternate settings."""
    protocols = set()
    offset = 0
    while offset < len(descriptors):
        if offset + 2 > len(descriptors):
            raise ValueError("Truncated USB descriptor")
        size, kind = descriptors[offset : offset + 2]
        if size < 2 or offset + size > len(descriptors) or (kind == 4 and size < 9):
            raise ValueError("Malformed USB descriptor")
        if kind == 4 and descriptors[offset + 5 : offset + 7] == b"\x07\x01":
            protocols.add(descriptors[offset + 7])
        offset += size
    return protocols


def single_native_usb_device():
    """Return the sysfs path and USB address of the sole native printer."""
    printers = []
    try:
        for device in USB_DEVICES.iterdir():
            if not USB_DEVICE_NAME.fullmatch(device.name):
                continue
            protocols = printer_protocols((device / "descriptors").read_bytes())
            if 4 in protocols:
                return None  # ipp-usb may still be initializing this device.
            if protocols & {1, 2}:
                printers.append(device)
        if len(printers) != 1:
            return None
        (device,) = printers
        address = (device / "devnum").read_text().strip()
    except FileNotFoundError:
        return None  # USB may have changed during enumeration.
    return (device, address) if address.isdecimal() else None


def ieee_make_model(device_id):
    """Extract the IEEE 1284 make/model pair, rejecting contradictory aliases."""
    make = set()
    model = set()
    for field in device_id.split(";"):
        key, _, value = field.partition(":")
        key = key.strip().upper()
        value = value.strip().casefold()
        if key in {"MFG", "MANUFACTURER"}:
            make.add(value)
        elif key in {"MDL", "MODEL"}:
            model.add(value)
    if len(make) == len(model) == 1 and "" not in (make | model):
        return (next(iter(make)), next(iter(model)))
    return None


def find_legacy_printer(connection) -> tuple[str, str] | None:
    """Select one native USB printer and its exact IEEE 1284 driver."""
    attached = single_native_usb_device()
    if attached is None:
        return None

    devices = connection.getDevices(include_schemes=["usb"])
    native = [
        (uri, attrs)
        for uri, attrs in devices.items()
        if USB_URI.fullmatch(uri) and attrs.get("device-class") == "direct"
    ]
    if len(native) != 1:
        return None
    ((uri, attrs),) = native
    make_model = ieee_make_model(attrs.get("device-id", ""))
    if make_model is None:
        return None

    # CUPS' device-ID filter ranks partial matches too. Compare the actual
    # device ID metadata independently and reject multiple matching PPDs.
    drivers = connection.getPPDs2(exclude_schemes=["driverless", "driverless-fax"])
    matches = []
    for name, attrs in drivers.items():
        if (
            not name
            or name in {"raw", "everywhere"}
            or name.startswith("driverless")
            or "fax" in attrs.get("ppd-type", [])
        ):
            continue
        ids = attrs.get("ppd-device-id", [])
        if len(ids) == 1 and ieee_make_model(ids[0]) == make_model:
            matches.append(name)
    if len(matches) == 1 and single_native_usb_device() == attached:
        return (uri, matches[0])
    return None

"""Identify one real USB CDC node and verify the udev-created serial path."""

import glob
import grp
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

LINK = Path("/dev/print-appliance")
USB_MODEL = "Printbox-Controller"
USB_FIELDS = {
    "vendor": ("ID_VENDOR_ID", r"[a-f0-9]{4}"),
    "product": ("ID_MODEL_ID", r"[a-f0-9]{4}"),
    "serial": ("ID_SERIAL_SHORT", r"[A-Za-z0-9._:-]+"),
    "interface": ("ID_USB_INTERFACE_NUM", r"[a-f0-9]{2}"),
}


def udev_properties(device):
    output = subprocess.check_output(
        ["/usr/bin/udevadm", "info", "--query=property", "--name", device],
        stderr=subprocess.DEVNULL, text=True,
    )
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def matching_controller(vendor, product, serial_number, interface):
    explicit = bool(vendor or product or interface)
    values = (vendor, product, serial_number, interface)
    if explicit and not all(values):
        sys.exit("Supply all four legacy USB selectors, or only an optional USB serial for discovery")
    expected = dict(zip(USB_FIELDS, values))
    matches = []
    for device in glob.glob("/dev/ttyACM[0-9]*"):
        try:
            if not stat.S_ISCHR(os.stat(device).st_mode):
                continue
            properties = udev_properties(device)
        except (FileNotFoundError, subprocess.CalledProcessError):
            # The board may have re-enumerated during the scan.
            continue
        if properties.get("ID_BUS") != "usb" or (not explicit and properties.get("ID_MODEL") != USB_MODEL):
            continue
        identity = {field: properties.get(key, "") for field, (key, _) in USB_FIELDS.items()}
        if not all(re.fullmatch(pattern, identity[field]) for field, (_, pattern) in USB_FIELDS.items()):
            continue
        if not all(not value or identity[field] == value for field, value in expected.items()):
            continue
        matches.append({
            **identity, "device": device, "model": USB_MODEL if properties.get("ID_MODEL") == USB_MODEL else "",
            "syspath": "/sys" + properties["DEVPATH"],
        })
    if not matches:
        sys.exit("No matching USB CDC controller. Attach a board running Printbox firmware and check the data cable.")
    if len(matches) > 1:
        serials = ", ".join(sorted({match["serial"] for match in matches}))
        sys.exit(f"Found {len(matches)} matching ports. Disconnect extra boards or set printbox_serial_usb_serial ({serials}).")
    return matches[0]


def verify_link(device):
    if not LINK.is_symlink() or LINK.resolve(strict=True) != device:
        sys.exit("The appliance serial link does not point to the verified controller")
    status = LINK.stat()
    if (
        not stat.S_ISCHR(status.st_mode)
        or status.st_uid != 0
        or status.st_gid != grp.getgrnam("print-appliance-serial").gr_gid
        or stat.S_IMODE(status.st_mode) != 0o660
    ):
        sys.exit("Unexpected access mode on the verified controller")
    for probe in ["-r", "-w"]:
        subprocess.run(
            ["/usr/sbin/runuser", "-u", "print-appliance", "--", "/usr/bin/test", probe, LINK],
            check=True,
        )


if __name__ == "__main__":
    action, *identity = sys.argv[1:]
    controller = matching_controller(*identity)
    if action == "find":
        print(json.dumps(controller))
    elif action == "verify":
        verify_link(Path(controller["device"]))
    else:
        sys.exit(f"Invalid verification action: {action}")

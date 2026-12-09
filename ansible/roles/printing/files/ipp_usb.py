"""Discover the active local endpoint owned by Debian's ipp-usb service."""

import re
import subprocess

import cups


def find_driverless_printer():
    process = subprocess.run(
        [
            "/usr/bin/systemctl",
            "show",
            "--property=MainPID",
            "--value",
            "ipp-usb.service",
        ],
        check=True,
        timeout=5,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not process.isdecimal() or process == "0":
        return None

    listeners = subprocess.run(
        ["/usr/bin/ss", "-H", "-ltnp"],
        check=True,
        timeout=5,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    ports = set()
    for row in listeners:
        fields = row.split(maxsplit=5)
        if len(fields) != 6 or not re.search(rf"pid={process},", fields[5]):
            continue
        match = re.fullmatch(r"127\.0\.0\.1:([0-9]{5})", fields[3])
        if match and 60000 <= (port := int(match[1])) <= 65535:
            ports.add(port)
    if len(ports) != 1:
        return None

    (port,) = ports
    uri = f"ipp://localhost:{port}/ipp/print"
    try:
        printer = cups.Connection(host="localhost", port=port)
        attributes = printer.getPrinterAttributes(
            uri=uri,
            requested_attributes=[
                "printer-uuid",
                "printer-make-and-model",
                "printer-device-id",
                "document-format-supported",
                "media-supported",
                "sides-supported",
            ],
        )
    except (cups.IPPError, cups.HTTPError):
        return None
    if not attributes.get("document-format-supported"):
        return None
    return uri, "everywhere", attributes

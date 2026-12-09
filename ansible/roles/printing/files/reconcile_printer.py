"""Assign the persistent letters queue to the single usable USB printer."""

import json
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

import cups
from ipp_usb import find_driverless_printer
from legacy_usb import USB_DEVICE_NAME, find_legacy_printer, printer_protocols

TOOLS = Path(__file__).parent
STATE = Path("/var/lib/printbox-auto-printer/target.json")
USB_SYSFS = Path("/sys/bus/usb/devices")
SOCKET = "/run/cups/cups.sock"
QUEUE = "letters"
WAITING = "Waiting for a compatible USB printer"


def write_state(target):
    with tempfile.NamedTemporaryFile(
        mode="w", dir=STATE.parent, delete=False
    ) as output:
        temporary = Path(output.name)
        try:
            json.dump(target, output, sort_keys=True)
            output.flush()
            temporary.replace(STATE)
        finally:
            temporary.unlink(missing_ok=True)


def select_printer(connection):
    devices = []
    for device in USB_SYSFS.iterdir():
        if not USB_DEVICE_NAME.fullmatch(device.name):
            continue
        try:
            protocols = printer_protocols((device / "descriptors").read_bytes())
        except FileNotFoundError:
            return None  # Enumeration changed. The monitor will retry.
        if protocols:
            devices.append(protocols)
    if len(devices) != 1:
        return None
    if 4 in devices[0]:
        return find_driverless_printer()
    candidate = find_legacy_printer(connection)
    return (*candidate, None) if candidate else None


def queue_command(action, *arguments):
    subprocess.run(
        [f"/usr/sbin/{action}", "-h", SOCKET, *arguments, QUEUE],
        check=True,
        timeout=10,
        stdin=subprocess.DEVNULL,
    )


def configure_target(uri, model, force_driver):
    configure_queue = runpy.run_path(str(TOOLS / "configure-queue.py"))["main"]
    if model != "everywhere":
        configure_queue(uri, model, "", force_driver=force_driver)
        return
    # -m everywhere may resume an already paused queue during PPD generation.
    with tempfile.NamedTemporaryFile(suffix=".ppd") as ppd:
        subprocess.run(
            ["/usr/bin/driverless", "cat", uri],
            stdout=ppd,
            stderr=subprocess.PIPE,
            check=True,
            timeout=30,
        )
        configure_queue(uri, model, "", force_driver=force_driver, ppd_file=ppd.name)


def main():
    connection = cups.Connection(host=SOCKET)
    queues = connection.getPrinters()
    if any(name.casefold() == QUEUE for name in connection.getClasses()) or any(
        name.casefold() == QUEUE and name != QUEUE for name in queues
    ):
        return
    existing = queues.get(QUEUE)
    managed = STATE.exists()
    if existing is not None and not managed:
        return

    target = select_printer(connection)
    current_uri = existing.get("device-uri") if existing is not None else None
    if target is None:
        if existing is not None and existing.get("printer-state") != 5:
            queue_command("cupsdisable", "-r", WAITING)
        return

    uri, model, attributes = target
    target = json.loads(json.dumps([uri, model, attributes], sort_keys=True))
    previous = json.loads(STATE.read_text()) if managed else None
    stopped_for_usb = (
        existing is not None and existing.get("printer-state-message") == WAITING
    )
    if existing is None or target != previous or current_uri != uri:
        if existing is not None and existing.get("printer-state") != 5:
            queue_command("cupsdisable", "-r", WAITING)
            stopped_for_usb = True
        if not managed:
            write_state(None)  # Recover queue creation after a partial CUPS failure.
        configure_target(uri, model, force_driver=target != previous)
        write_state(target)
    if stopped_for_usb and json.loads(json.dumps(select_printer(connection))) == target:
        queue_command("cupsenable")


if __name__ == "__main__":
    try:
        main()
    except (
        cups.IPPError,
        cups.HTTPError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        sys.exit(f"automatic printer setup: {error}")

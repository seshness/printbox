"""Reconcile the USB printer queue on startup and after USB hotplug."""

import subprocess
import sys
import time
from collections import deque
from pathlib import Path

DEBOUNCE = 1
CHECK_OFFSETS = (0, 2, 5, 10, 20, 40, 60)
IDLE_CHECK_SECONDS = 300
RECONCILER = Path(__file__).with_name("reconcile_printer.py")


def reconcile():
    # Bound the whole process group, including any helpers spawned by CUPS setup.
    subprocess.run(
        [
            "/usr/bin/timeout",
            "--verbose",
            "--kill-after=5s",
            "90s",
            sys.executable,
            "-B",
            str(RECONCILER),
        ],
        stdin=subprocess.DEVNULL,
        check=False,
    )


def printer_event(event):
    if event is None or event.action not in {"add", "remove"}:
        return False
    interfaces = event.get("ID_USB_INTERFACES")
    # Debian udev provides the interface IDs. Some removals may lack them.
    return not interfaces or ":0701" in interfaces


def watch(monitor, check, clock=time.monotonic):
    monitor.start()  # Queue events before the first scan and during CUPS operations.
    start = clock()
    pending = deque(start + offset for offset in CHECK_OFFSETS)
    next_idle_check = start + IDLE_CHECK_SECONDS
    while True:
        now = clock()
        next_check = pending[0] if pending else next_idle_check
        event = monitor.poll(timeout=max(0, next_check - now))
        now = clock()
        if printer_event(event):
            start = now + DEBOUNCE
            pending = deque(start + offset for offset in CHECK_OFFSETS)
        elif next_check <= now:
            # Coalesce checks that became due during a slow reconciliation.
            while pending and pending[0] <= now:
                pending.popleft()
            # After a swap, an apparently ready ipp-usb listener may still
            # belong to the previous printer. Keep the rest of the window.
            check()
            next_idle_check = clock() + IDLE_CHECK_SECONDS


def main():
    import pyudev

    monitor = pyudev.Monitor.from_netlink(pyudev.Context(), source="udev")
    monitor.filter_by("usb", device_type="usb_device")
    watch(monitor, reconcile)


if __name__ == "__main__":
    main()

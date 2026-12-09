"""Keep the PlatformIO uploader on the selected USB port across the Arduino touch."""

import os
import subprocess
import time
from pathlib import Path

from platformio.builder.tools.pioupload import TouchSerialPort
from serial.tools.list_ports import comports


APP_PRODUCT = "Printbox-Controller"
ESPRESSIF_ROM_USB = (0x303A, 0x1001)


def usb_location(port):
    # Linux may append the USB configuration and interface to the port location.
    return port.location.partition(":")[0] if port.location else None


def touch_controller(env, port, baudrate):
    device = env.subst(port)
    if os.path.isabs(device):
        device = os.path.realpath(device)
    selected = next((port for port in comports() if port.device == device), None)
    if selected is None or not usb_location(selected) or (selected.vid, selected.pid) != ESPRESSIF_ROM_USB:
        raise RuntimeError(f"Select the LILYGO's native USB serial port (got {device})")
    env["PRINTBOX_USB_LOCATION"] = usb_location(selected)
    if os.environ.get("PRINTBOX_APPLIANCE_UPLOAD") == "1" and selected.product == APP_PRODUCT:
        env["PRINTBOX_USB_DEVICE"] = getattr(selected, "usb_device_path", None)
    TouchSerialPort(env, port, baudrate)


def refresh_usb_device(device):
    path = Path(device)
    try:
        ids = tuple(int((path / name).read_text().strip(), 16) for name in ("idVendor", "idProduct"))
        bus, address = (int((path / name).read_text().strip()) for name in ("busnum", "devnum"))
        if ids != ESPRESSIF_ROM_USB:
            return
    except (OSError, ValueError):
        return  # The original device may have disappeared while Linux enumerates the loader.
    print("Refreshing the selected USB device after the Arduino touch...")
    try:
        # The ioctl can return ENODEV while Linux replaces the old USB device with the loader.
        subprocess.run(
            ["sudo", "-n", "/usr/bin/usbreset", f"{bus:03d}/{address:03d}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def wait_for_controller(env, _previous_ports):
    location = env["PRINTBOX_USB_LOCATION"]
    print(f"Waiting for the ESP32-S3 loader on USB port {location}...")
    start = time.monotonic()
    deadline = start + 10
    refresh_at = start + 3
    usb_device = env.get("PRINTBOX_USB_DEVICE")
    while time.monotonic() < deadline:
        matching = [
            port.device for port in comports()
            if usb_location(port) == location
            and (port.vid, port.pid) == ESPRESSIF_ROM_USB
            and port.product != APP_PRODUCT
        ]
        if len(matching) == 1:
            return matching[0]
        if len(matching) > 1:
            raise RuntimeError(f"Multiple ESP32-S3 loader ports found at USB port {location}")
        if usb_device and time.monotonic() >= refresh_at:
            refresh_usb_device(usb_device)
            usb_device = None
            deadline = time.monotonic() + 10
        time.sleep(0.25)
    raise RuntimeError("The ESP32-S3 loader did not appear. Use BOOT/RST if the installed sketch has no Arduino USB reset.")


Import("env")  # noqa: F821 - SCons provides the active PlatformIO environment.
platformio_env = globals()["env"]
platformio_env.AddMethod(touch_controller, "TouchSerialPort")
platformio_env.AddMethod(wait_for_controller, "WaitForNewSerialPort")

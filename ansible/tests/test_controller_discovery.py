import importlib.util
import stat
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PATH = Path(__file__).parents[1] / "roles/management/files/verify-controller.py"
spec = importlib.util.spec_from_file_location("verify_controller", PATH)
controller = importlib.util.module_from_spec(spec)
spec.loader.exec_module(controller)


def usb_port(model, serial):
    return {
        "ID_BUS": "usb",
        "ID_MODEL": model,
        "ID_VENDOR_ID": "303a",
        "ID_MODEL_ID": "1001",
        "ID_SERIAL_SHORT": serial,
        "ID_USB_INTERFACE_NUM": "00",
        "DEVPATH": "/devices/usb/tty",
    }


class ControllerDiscoveryTests(unittest.TestCase):
    def find(self, ports, vendor="", product="", serial="", interface=""):
        with (
            patch.object(controller.glob, "glob", return_value=list(ports)),
            patch.object(controller.os, "stat", return_value=SimpleNamespace(st_mode=stat.S_IFCHR)),
            patch.object(controller, "udev_properties", side_effect=ports.__getitem__),
        ):
            return controller.matching_controller(vendor, product, serial, interface)

    def test_ignores_bootloader_with_the_same_numeric_ids_and_serial(self):
        ports = {
            "/dev/ttyACM0": usb_port("USB_JTAG_serial_debug_unit", "A123"),
            "/dev/ttyACM1": usb_port(controller.USB_MODEL, "A123"),
        }
        selected = self.find(ports)
        self.assertEqual(selected["device"], "/dev/ttyACM1")
        self.assertEqual(selected["model"], controller.USB_MODEL)
        self.assertEqual(selected["interface"], "00")

    def test_requires_selection_when_two_controllers_are_present(self):
        ports = {
            "/dev/ttyACM0": usb_port(controller.USB_MODEL, "A123"),
            "/dev/ttyACM1": usb_port(controller.USB_MODEL, "B456"),
        }
        with self.assertRaisesRegex(SystemExit, "Found 2 matching ports"):
            self.find(ports)
        self.assertEqual(self.find(ports, serial="B456")["device"], "/dev/ttyACM1")

    def test_keeps_existing_manual_inventory_working_for_older_firmware(self):
        ports = {"/dev/ttyACM0": usb_port("LILYGO_T_DISPLAY_S3", "A123")}
        with self.assertRaisesRegex(SystemExit, "No matching USB CDC controller"):
            self.find(ports)
        selected = self.find(ports, "303a", "1001", "A123", "00")
        self.assertEqual(selected["device"], "/dev/ttyACM0")

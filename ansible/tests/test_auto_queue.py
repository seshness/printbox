"""Exercise automatic queue selection with synthetic Linux USB and CUPS data."""

import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).parents[1] / "roles" / "printing" / "files" / "legacy_usb.py"
spec = importlib.util.spec_from_file_location("legacy_usb", SCRIPT)
legacy_usb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy_usb)

USB = "usb://Brother/HL-2240D%20series"
DEVICE_ID = "MFG:Brother;MDL:HL-2240D series;CMD:PJL,HBP;"
DRIVER = "drv:///brlaser.drv/br2240d.ppd"


class AutoQueueTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.usb_root = root / "usb"
        self.usb_root.mkdir()
        self.enterContext(patch.object(legacy_usb, "USB_DEVICES", self.usb_root))
        self.connection = Mock()
        self.connection.getDevices.return_value = {
            USB: {"device-class": "direct", "device-id": DEVICE_ID},
        }
        self.connection.getPPDs2.return_value = {
            DRIVER: {
                "ppd-device-id": ["MANUFACTURER:Brother;MODEL:hl-2240d series;"],
                "ppd-type": ["raster"],
            },
        }
        self.printer = self.usb_device("1-1", [2])

    def usb_device(self, name, protocols, interface_class=7):
        device = self.usb_root / name
        device.mkdir()
        # A device descriptor, followed by a configuration and its interfaces.
        device_header = bytes([18, 1] + [0] * 16)
        config_header = bytes([9, 2, 9 * (1 + len(protocols)), 0, 1, 1, 0, 128, 0])
        interfaces = b"".join(
            bytes([9, 4, 0, index, 0, interface_class, 1, protocol, 0])
            for index, protocol in enumerate(protocols)
        )
        (device / "descriptors").write_bytes(device_header + config_header + interfaces)
        (device / "devnum").write_text("2\n")
        return device

    def test_creates_native_usb_queue_without_serial_with_exact_driver(self):
        self.usb_device("2-1", [4], interface_class=6)  # A scanner, not IPP-over-USB.
        self.connection.getDevices.return_value.update(
            {
                "hp:/net/HP_LaserJet_1020?ip=192.0.2.15": {
                    "device-class": "direct",
                    "device-id": DEVICE_ID,
                },
                "dnssd://Office._ipp._tcp.local./": {
                    "device-class": "network",
                    "device-id": DEVICE_ID,
                },
            }
        )
        self.connection.getPPDs2.return_value["lookalike.ppd"] = {
            "ppd-make-and-model": ["Brother HL-2240D series"],
            "ppd-device-id": ["MFG:Brother;MDL:HL-2240 series;"],
        }

        self.assertEqual(legacy_usb.find_legacy_printer(self.connection), (USB, DRIVER))
        self.connection.getDevices.assert_called_once_with(include_schemes=["usb"])

    def test_requires_one_native_cups_uri_with_ieee_device_id(self):
        printer = self.connection.getDevices.return_value[USB]
        for devices in (
            {"usb": printer},
            {"usb://Brother/": printer},
            {"dnssd://Office._ipp._tcp.local./": printer},
            {"hp:/usb/HP_LaserJet_1020?serial=PB123": printer},
            {USB: {**printer, "device-class": "network"}},
            {USB: {"device-class": "direct"}},
            {USB: printer, f"{USB}?interface=1": printer},
        ):
            with self.subTest(devices=devices):
                self.connection.getDevices.return_value = devices
                self.assertIsNone(legacy_usb.find_legacy_printer(self.connection))
        self.connection.getPPDs2.assert_not_called()

    def test_preserves_cups_usb_uri_options(self):
        uri = f"{USB}?serial=PB123&interface=1"
        self.connection.getDevices.return_value = {
            uri: {"device-class": "direct", "device-id": DEVICE_ID},
        }
        self.assertEqual(legacy_usb.find_legacy_printer(self.connection), (uri, DRIVER))

    def test_rejects_lookalike_driver_even_with_matching_display_name(self):
        self.connection.getPPDs2.return_value = {
            "lookalike.ppd": {
                "ppd-make-and-model": ["Brother HL-2240D series"],
                "ppd-device-id": ["MFG:Brother;MDL:HL-2240 series;"],
            },
        }
        self.assertIsNone(legacy_usb.find_legacy_printer(self.connection))

    def test_rejects_ambiguous_matching_drivers_and_fax(self):
        drivers = self.connection.getPPDs2.return_value
        drivers["also-exact.ppd"] = {"ppd-device-id": [DEVICE_ID]}
        self.assertIsNone(legacy_usb.find_legacy_printer(self.connection))
        del drivers["also-exact.ppd"]
        drivers[DRIVER]["ppd-type"] = ["fax"]
        self.assertIsNone(legacy_usb.find_legacy_printer(self.connection))

    def test_rejects_conflicting_ieee_aliases(self):
        self.connection.getDevices.return_value[USB]["device-id"] += (
            "MODEL:Another Printer;"
        )
        self.assertIsNone(legacy_usb.find_legacy_printer(self.connection))
        self.connection.getPPDs2.assert_not_called()

    def test_two_physical_printers_are_ambiguous_even_if_cups_deduplicates(self):
        self.usb_device("2-1.3", [2])
        self.assertIsNone(legacy_usb.find_legacy_printer(self.connection))
        self.connection.getDevices.assert_not_called()

    def test_ipp_usb_alternate_setting_defers_legacy_until_detach(self):
        modern = self.usb_device("2-1", [2, 4])
        self.assertIsNone(legacy_usb.find_legacy_printer(self.connection))
        self.connection.getDevices.assert_not_called()
        for entry in modern.iterdir():
            entry.unlink()
        modern.rmdir()
        self.assertEqual(legacy_usb.find_legacy_printer(self.connection), (USB, DRIVER))

    def test_rechecks_usb_identity_after_driver_lookup(self):
        drivers = self.connection.getPPDs2.return_value

        def lookup(**kwargs):
            (self.printer / "devnum").write_text("3\n")
            return drivers

        self.connection.getPPDs2.side_effect = lookup
        self.assertIsNone(legacy_usb.find_legacy_printer(self.connection))


if __name__ == "__main__":
    unittest.main()

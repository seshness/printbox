"""Keep private Wi-Fi settings valid across NetworkManager keyfile imports."""

import runpy
import unittest
from pathlib import Path

from ansible.errors import AnsibleFilterError

wifi_keyfiles = runpy.run_path(
    str(Path(__file__).parents[1] / "filter_plugins" / "printbox_wifi.py"),
)["wifi_keyfiles"]

WPA2 = {
    "id": "example",
    "ssid": " 1;2;3; ",
    "password": " example\\pass ",
    "security": "wpa2-personal",
    "priority": 100,
}


class WifiKeyfileTests(unittest.TestCase):
    def test_keeps_exact_ssid_and_password_without_binding_to_one_radio(self):
        rendered, = wifi_keyfiles([WPA2], "printbox1")
        self.assertEqual(
            rendered["path"], "/etc/NetworkManager/system-connections/printbox-vault-example.nmconnection",
        )
        self.assertIn("ssid=32;49;59;50;59;51;59;32;\n", rendered["content"])
        self.assertIn("psk=\\sexample\\\\pass\\s\n", rendered["content"])
        self.assertIn("key-mgmt=wpa-psk\n", rendered["content"])
        self.assertIn("autoconnect-priority=100\n", rendered["content"])
        self.assertIn("autoconnect-retries=0\n", rendered["content"])
        self.assertNotIn("interface-name=", rendered["content"])

    def test_wpa3_uses_sae_and_requires_management_frame_protection(self):
        profile = {**WPA2, "security": "wpa3-personal", "hidden": True}
        rendered, = wifi_keyfiles([profile], "printbox1")
        self.assertIn("key-mgmt=sae\n", rendered["content"])
        self.assertIn("pmf=3\n", rendered["content"])
        self.assertIn("hidden=true\n", rendered["content"])

    def test_keeps_uuid_stable_for_a_host_and_unique_to_it(self):
        first, = wifi_keyfiles([WPA2], "printbox1")
        updated, = wifi_keyfiles([{**WPA2, "password": "different-example"}], "printbox1")
        second, = wifi_keyfiles([WPA2], "printbox2")
        self.assertEqual(first["uuid"], updated["uuid"])
        self.assertNotEqual(first["uuid"], second["uuid"])

    def test_rejects_invalid_input_with_errors_that_omit_profile_contents(self):
        variants = [
            [{**WPA2, "id": "../../outside"}],
            [WPA2, WPA2],
            [{**WPA2, "ssid": "é" * 17}],
            [{**WPA2, "password": "short"}],
            [{**WPA2, "priority": True}],
            [{**WPA2, "priority": 1000}],
            [{**WPA2, "hidden": "yes"}],
            [{**WPA2, "security": "enterprise"}],
            [{**WPA2, "unexpected": "placeholder"}],
        ]
        for profiles in variants:
            with self.assertRaises(AnsibleFilterError) as result:
                wifi_keyfiles(profiles, "printbox1")
            self.assertNotIn("example", str(result.exception))


if __name__ == "__main__":
    unittest.main()

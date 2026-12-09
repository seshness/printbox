import json
import unittest
from pathlib import Path

from appliance.serial_protocol import (
    MAX_FRAME,
    FrameReader,
    controller_message,
    encode,
    scan_frame,
)

HELLO = encode("hello", role="controller", firmware="1.0.0", boot_id="esp-1")
CREDENTIALS = {
    "id": "wifi-1", "session": "session-1", "ssid": "Example Wi-Fi",
    "password": "   abcdef ", "security": "wpa2-personal", "hidden": False,
}


class SerialProtocolTests(unittest.TestCase):
    def test_fragmented_hello_and_combined_frames(self):
        reader = FrameReader()
        self.assertEqual(list(reader.feed(HELLO[:8], 0)), [])
        self.assertEqual(
            [message["type"] for message in reader.feed(HELLO[8:] + HELLO, 1)],
            ["hello", "hello"],
        )

    def test_fragment_timeout_and_oversize_resync(self):
        reader = FrameReader()
        self.assertEqual(list(reader.feed(HELLO[:8], 0)), [])
        self.assertEqual(len(list(reader.feed(HELLO[8:] + HELLO, 3))), 1)
        self.assertEqual(len(list(reader.feed(b"x" * (MAX_FRAME + 1) + b"\n" + HELLO, 4))), 1)

    def test_schema_rejects_wrong_direction_and_ambiguous_input(self):
        for invalid in (
            HELLO.replace(b'"v":1', b'"v":true'),
            HELLO.replace(b'"v":1', b'"v":2'),
            HELLO.replace(b'"v":1', b'"v":1,"v":1'),
            HELLO.replace(b'"v":1', b'"v":NaN'),
            HELLO.replace(b'esp-1', b'esp-\xff'),
            HELLO.replace(b'esp-1', b'bad\\ud800'),
            HELLO.replace(b'controller', b'host'),
            encode("reboot_request", id="reboot-1", source="physical_button", confirmed=True),
            encode("credentials_submit", **{**CREDENTIALS, "hidden": 0}),
            encode("credentials_submit", **{**CREDENTIALS, "ssid": "é" * 17}),
            encode("credentials_submit", **{**CREDENTIALS, "password": "short"}),
            encode("credentials_submit", **{
                **CREDENTIALS, "password": "a" * 64, "security": "wpa3-personal",
            }),
        ):
            with self.subTest(frame=invalid):
                self.assertIsNone(controller_message(invalid))

    def test_preserves_valid_ssid_and_password_exactly(self):
        expected = {**CREDENTIALS, "ssid": " é บ้าน "}
        actual = controller_message(encode("credentials_submit", **expected))
        self.assertEqual(actual, {"v": 1, "type": "credentials_submit", **expected})
        actual = controller_message(encode(
            "credentials_submit", **{**CREDENTIALS, "password": "ab" * 32},
        ))
        self.assertEqual(actual["password"], "ab" * 32)

    def test_scan_result_bounded_and_escaped(self):
        ssid = '"&<é>' * 4
        rows = [{"ssid": ssid, "security": "wpa3-personal", "signal": 100}] * 100
        result = scan_frame("scan-1", rows)
        self.assertLessEqual(len(result) - 1, MAX_FRAME)
        self.assertEqual(len(json.loads(result)["networks"]), 24)
        self.assertEqual(json.loads(result)["networks"][0]["ssid"], ssid)

    def test_controller_examples_are_valid_frames(self):
        fixture = Path(__file__).resolve().parents[2] / "protocol/fixtures/success.jsonl"
        messages = list(FrameReader().feed(fixture.read_bytes(), 0))
        self.assertEqual(
            [frame["type"] for frame in messages],
            ["hello", "setup_open", "scan_request", "credentials_submit", "setup_close"],
        )

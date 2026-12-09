import asyncio
import json
import unittest

from appliance.provisioning import Controller
from appliance.state import Health


class TestClock:
    now = 0

    def __call__(self):
        return self.now


class FakeNetwork:
    def __init__(self):
        self.started = asyncio.Event()
        self.gate = asyncio.Event()
        self.cancelled = asyncio.Event()
        self.calls = 0
        self.result = {"result": "accepted"}

    async def provision(self, ssid, password, security, hidden):
        self.calls += 1
        self.started.set()
        try:
            await self.gate.wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        return self.result

    async def scan(self):
        return [{"ssid": "Example", "security": "wpa2-personal", "signal": 83}]


class ControllerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = TestClock()
        self.network = FakeNetwork()
        self.controller = Controller(self.network, Health(self.clock()), self.clock)
        self.controller.network_ready = True
        self.session = {
            "type": "setup_open", "session": "session-1", "id": "open-1",
            "source": "physical_button",
        }
        self.submit = {
            "type": "credentials_submit", "id": "wifi-1", "session": "session-1",
            "ssid": "Example", "password": "PLACEHOLDER_ONLY",
            "security": "wpa2-personal", "hidden": False,
        }

    async def asyncTearDown(self):
        await self.controller.close()

    def hello(self, boot_id="esp-1"):
        self.controller.receive({"type": "hello", "role": "controller", "boot_id": boot_id})

    def open(self):
        self.hello()
        self.controller.receive(self.session)

    def messages(self, kind):
        return [message for message in map(json.loads, self.controller.tx) if message["type"] == kind]

    async def test_only_live_physical_session_can_submit(self):
        self.controller.receive(self.session)
        self.controller.receive(self.submit)
        self.hello()
        self.controller.receive(self.submit)
        self.controller.receive(self.session)
        self.controller.receive({**self.submit, "session": "wrong"})
        self.assertEqual(self.network.calls, 0)
        self.assertIsNone(self.controller.transaction)

    async def test_duplicate_and_concurrent_submissions(self):
        self.open()
        self.controller.receive(self.submit)
        await self.network.started.wait()
        self.controller.receive(self.submit)
        self.controller.receive({**self.submit, "id": "wifi-2"})
        self.assertEqual(self.messages("credentials_result")[-1]["reason"], "busy")
        self.network.gate.set()
        await self.controller.transaction
        self.assertEqual(self.messages("credentials_result")[-1]["result"], "accepted")
        self.controller.receive(self.submit)
        self.assertEqual(self.messages("credentials_result")[-1]["result"], "accepted")
        self.assertEqual(self.network.calls, 1)

    async def test_rejection_allows_a_new_request_and_hides_backend_error(self):
        self.network.result = {"result": "rejected", "reason": "PLACEHOLDER_ONLY"}
        self.network.gate.set()
        self.open()
        self.controller.receive(self.submit)
        await self.controller.transaction
        result = self.messages("credentials_result")[-1]
        self.assertEqual(result["reason"], "connection_failed")
        self.assertNotIn("PLACEHOLDER_ONLY", repr(result))
        self.controller.receive({**self.submit, "id": "retry-1"})
        await self.controller.transaction
        self.assertEqual(self.network.calls, 2)

    async def test_boot_change_cancels_provisioning(self):
        self.open()
        self.controller.receive(self.submit)
        await self.network.started.wait()
        self.hello()
        self.assertFalse(self.controller.transaction.done())
        self.hello("esp-2")
        await self.network.cancelled.wait()
        self.assertIsNone(self.controller.session)
        self.controller.receive(self.submit)
        self.assertEqual(self.network.calls, 1)

    def test_repeated_hello_replays_host_hello_without_closing_session(self):
        self.open()
        self.controller.tx.clear()
        self.hello()
        self.assertEqual(self.messages("hello")[0]["boot_id"], self.controller.host_boot)
        self.assertEqual(self.messages("status")[0]["provisioning"], "open")

    async def test_session_idle_and_absolute_timeout(self):
        self.open()
        self.clock.now = 300
        self.controller.expire()
        self.assertIsNone(self.controller.session)
        self.controller.receive(self.session)
        self.assertIsNone(self.controller.session)
        self.controller.receive({**self.session, "session": "new"})
        for time, scan_id in ((500, "a"), (700, "b"), (900, "c"), (1100, "d")):
            self.clock.now = time
            self.controller.receive({"type": "scan_request", "id": scan_id, "session": "new"})
            await self.controller.scan
        self.clock.now = 1200
        self.controller.expire()
        self.assertIsNone(self.controller.session)

    async def test_reconnect_resets_host_id_and_session(self):
        self.open()
        original = self.controller.host_boot
        self.controller.reset()
        self.assertNotEqual(self.controller.host_boot, original)
        self.assertIsNone(self.controller.session)
        self.assertIsNone(self.controller.controller_boot)
        self.assertEqual(len(self.controller.tx), 0)

    def test_offline_prompt_independent_of_tailscale(self):
        self.controller.health.update_wifi({"state": "disconnected"}, 0)
        self.clock.now = 300
        self.assertTrue(json.loads(self.controller.status())["setup_hint"])
        self.controller.health.update_wifi({"state": "associated"}, self.clock.now)
        self.clock.now += 420
        self.assertFalse(json.loads(self.controller.status())["setup_hint"])
        self.assertEqual(json.loads(self.controller.status())["tailscale"]["peer"], "unknown")

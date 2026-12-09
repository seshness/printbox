import asyncio
import json
import os
import stat
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from dbus_next import BusType, Message, Variant

from appliance import networking
from appliance.network_dbus import (
    ACTIVE, AP, DBUS, DEVICE, NM, NONE, PROPERTIES, ROOT, SETTINGS, WIRELESS,
    NetworkError,
)
from appliance.network_journal import Journal, Transaction

DEVICE_PATH = ROOT + "/Devices/1"
IP_PATH = ROOT + "/IP4Config/1"
OLD_AP = ROOT + "/AccessPoint/1"
NEW_AP = ROOT + "/AccessPoint/2"
OLD_ACTIVE = ROOT + "/ActiveConnection/1"
NEW_ACTIVE = ROOT + "/ActiveConnection/2"
CHECKPOINT = ROOT + "/Checkpoint/1"
OLD_PROFILE = ROOT + "/Settings/1"
NEW_PROFILE = ROOT + "/Settings/2"
OLD_UUID = "00000000-0000-4000-8000-000000000001"
BUS_ID = "ab" * 16
PASSWORD = "fixture-secret"


class FakeBus:
    """NetworkManager model behind dbus-next's message boundary."""

    def __init__(self):
        self.connected = False
        self.owner = ":1.42"
        self.calls = []
        self.match_rules = []
        self.handler = None
        self.devices = [DEVICE_PATH]
        self.other_properties = {}
        self.profiles = {
            OLD_PROFILE: {
                "connection": {
                    "uuid": Variant("s", OLD_UUID),
                    "autoconnect": Variant("b", True),
                    "autoconnect-priority": Variant("i", 170),
                },
                "802-11-wireless": {"ssid": Variant("ay", b"Home")},
            },
        }
        self.on_disk = {OLD_PROFILE}
        self.aps = {
            OLD_AP: self.ap(b"Home", 57),
            NEW_AP: self.ap(b"New", 88),
        }
        self.state = 100
        self.reason = 0
        self.active = OLD_ACTIVE
        self.address = "192.168.1.17"
        self.gateway = "192.168.1.1"
        self.last_scan = 1
        self.scan_allowed = True
        self.checkpoint = False
        self.activation = "ready"
        self.activating = asyncio.Event()
        self.update_started = asyncio.Event()
        self.update_release = asyncio.Event()
        self.update_release.set()
        self.fail_delete = False
        self.lose_add_reply = False
        self.allow_checkpoint = True

    @staticmethod
    def ap(ssid, strength, rsn=0x100, flags=1, wpa=0):
        return {
            "Ssid": Variant("ay", ssid), "Strength": Variant("y", strength),
            "Flags": Variant("u", flags), "RsnFlags": Variant("u", rsn),
            "WpaFlags": Variant("u", wpa), "Mode": Variant("u", 2),
        }

    async def connect(self):
        self.connected = True
        return self

    def disconnect(self):
        self.connected = False

    def add_message_handler(self, handler):
        self.handler = handler

    def signal(self):
        if self.handler:
            self.handler(Message.new_signal(DEVICE_PATH, PROPERTIES, "PropertiesChanged"))

    def go_back(self):
        self.active = OLD_ACTIVE
        self.state = 100
        self.reason = 0
        self.address = "192.168.1.17"
        self.gateway = "192.168.1.1"
        self.signal()

    async def call(self, msg):
        member = msg.member
        msg.serial = len(self.calls) + 1
        msg._marshall()  # Validate concrete wire signatures, including nested Variants.
        self.calls.append(member)
        def reply(signature="", *body):
            return Message.new_method_return(msg, signature, list(body))

        def error(name):
            return Message.new_error(msg, name, "generic fake error")

        if msg.destination == DBUS:
            if member == "AddMatch":
                self.match_rules.append(msg.body[0])
                return reply()
            if member == "GetId":
                return reply("s", BUS_ID)
            if member == "GetNameOwner":
                if not self.owner:
                    return error(DBUS + ".Error.NameHasNoOwner")
                return reply("s", self.owner)
        if not self.owner or msg.destination != self.owner:
            return error(DBUS + ".Error.NameHasNoOwner")
        if msg.interface == PROPERTIES:
            return reply("a{sv}", self.properties(msg.path, msg.body[0]))
        if member == "GetDevices":
            return reply("ao", self.devices)
        if member == "GetDeviceByIpIface":
            if msg.body != ["wlan0"]:
                return error(NM + ".UnknownDevice")
            return reply("o", DEVICE_PATH)
        if member == "ListConnections":
            return reply("ao", list(self.profiles))
        if member == "GetSettings":
            return reply("a{sa{sv}}", self.profiles[msg.path])
        if member == "GetConnectionByUuid":
            for path, profile in self.profiles.items():
                if profile["connection"]["uuid"].value == msg.body[0]:
                    return reply("o", path)
            return error(SETTINGS + ".InvalidConnection")
        if member == "RequestScan":
            if not self.scan_allowed:
                return error(NM + ".PermissionDenied")
            self.last_scan += 1
            self.signal()
            return reply()
        if member == "GetAllAccessPoints":
            return reply("ao", list(self.aps))
        if member == "AddConnection2":
            settings, flags, options = msg.body
            assert flags == 0x02 and options == {}
            assert settings["connection"]["autoconnect"] == Variant("b", False)
            if self.lose_add_reply:
                def finish_add():
                    self.profiles[NEW_PROFILE] = deepcopy(settings)
                    self.signal()

                asyncio.get_running_loop().call_later(0.03, finish_add)
                return error(DBUS + ".Error.NoReply")
            self.profiles[NEW_PROFILE] = deepcopy(settings)
            return reply("oa{sv}", NEW_PROFILE, {})
        if member == "CheckpointCreate":
            assert msg.body == [[DEVICE_PATH], 120, 0]
            if not self.allow_checkpoint:
                return error(NM + ".PermissionDenied")
            self.checkpoint = True
            return reply("o", CHECKPOINT)
        if member == "ActivateConnection":
            profile, device, ap = msg.body
            assert device == DEVICE_PATH and ap == NONE
            if profile == OLD_PROFILE:
                self.go_back()
                return reply("o", OLD_ACTIVE)
            self.active = NEW_ACTIVE
            self.state = 100
            self.reason = 0
            settings = self.profiles[NEW_PROFILE]["802-11-wireless"]
            self.aps[NEW_AP] = self.ap(settings["ssid"].value, 88)
            if self.activation == "wrong_ssid":
                self.aps[NEW_AP] = self.ap(b"foreign", 90)
            elif self.activation == "ip_wait":
                self.state = 70
                self.address = "169.254.22.30"
            elif self.activation == "no_route":
                self.gateway = ""
            elif self.activation == "failed":
                self.state = 120
                self.reason = 7
            self.activating.set()
            self.signal()
            return reply("o", NEW_ACTIVE)
        if member == "Update2":
            self.update_started.set()
            await self.update_release.wait()
            settings, flags, options = msg.body
            assert flags == 0x01 and options == {}
            assert settings["connection"]["autoconnect"] == Variant("b", True)
            self.profiles[msg.path] = deepcopy(settings)
            self.on_disk.add(msg.path)
            return reply("a{sv}", {})
        if member == "Delete":
            if self.fail_delete:
                return error(SETTINGS + ".PermissionDenied")
            assert msg.path == NEW_PROFILE
            self.profiles.pop(NEW_PROFILE)
            self.on_disk.discard(NEW_PROFILE)
            if self.active == NEW_ACTIVE:
                self.active = NONE
                self.state = 30
            self.signal()
            return reply()
        if member in ("CheckpointRollback", "CheckpointDestroy"):
            assert msg.body == [CHECKPOINT] and self.checkpoint
            self.checkpoint = False
            if member == "CheckpointRollback":
                self.go_back()
                return reply("a{su}", {DEVICE_PATH: 0})
            return reply()
        raise AssertionError(f"Unexpected call {member}")

    def properties(self, path, interface):
        if (path, interface) in self.other_properties:
            return self.other_properties[path, interface]
        if interface == DEVICE:
            return {
                "DeviceType": Variant("u", 2), "Managed": Variant("b", True),
                "State": Variant("u", self.state),
                "StateReason": Variant("(uu)", [self.state, self.reason]),
                "ActiveConnection": Variant("o", self.active),
                "Ip4Config": Variant("o", IP_PATH), "Ip6Config": Variant("o", NONE),
            }
        if interface == WIRELESS:
            ap = {OLD_ACTIVE: OLD_AP, NEW_ACTIVE: NEW_AP}.get(self.active, NONE)
            return {"ActiveAccessPoint": Variant("o", ap), "LastScan": Variant("x", self.last_scan)}
        if interface == AP:
            return self.aps.get(path, {})
        if interface == NM + ".IP4Config":
            return {
                "AddressData": Variant("aa{sv}", [{"address": Variant("s", self.address)}]),
                "Gateway": Variant("s", self.gateway),
            }
        if interface == ACTIVE and path == self.active:
            profile_path = OLD_PROFILE if path == OLD_ACTIVE else NEW_PROFILE
            return {
                "Uuid": self.profiles[profile_path]["connection"]["uuid"],
                "State": Variant("u", {70: 1, 100: 2, 120: 4}[self.state]),
            }
        if interface == NM:
            return {"Checkpoints": Variant("ao", [CHECKPOINT] if self.checkpoint else [])}
        return {}


class NetworkManagerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.journal = Path(temp.name) / "transaction.json"
        self.fake = FakeBus()
        self.bus_constructor = self.enterContext(patch("dbus_next.aio.MessageBus", return_value=self.fake))
        self.enterContext(patch.object(networking, "ACTIVATION_TIMEOUT", 0.15))
        self.enterContext(patch.object(networking, "OBSERVATION_INTERVAL", 0.15))
        self.nm = networking.NetworkManager("wlan0", self.journal)
        self.addAsyncCleanup(self.nm.close)

    async def provision(self, ssid="New", password=PASSWORD, security="wpa2-personal", hidden=False):
        return await self.nm.provision(ssid, password, security, hidden)

    async def wait_for_state(self, state):
        async with asyncio.timeout(2):
            while (await self.nm.status())["state"] != state:
                await asyncio.sleep(0.01)

    async def test_observation_follows_signals_and_owner_changes(self):
        await self.nm.start()
        self.bus_constructor.assert_called_once_with(bus_type=BusType.SYSTEM)
        self.assertTrue(any("NameOwnerChanged" in rule for rule in self.fake.match_rules))
        self.assertEqual(await self.nm.status(), {"state": "ip_ready", "ssid": "Home", "signal": 57})
        self.fake.address = "169.254.22.30"
        self.fake.signal()
        await self.wait_for_state("associated")
        self.fake.owner = None
        self.fake.signal()
        await self.wait_for_state("unknown")
        self.assertEqual(await self.nm.scan(), [])
        self.assertEqual((await self.provision())["reason"], "network_manager_error")
        self.fake.owner = ":1.92"
        self.fake.go_back()
        await self.wait_for_state("ip_ready")
        self.assertEqual((await self.nm.status())["ssid"], "Home")

    async def test_observer_death_surfaces_to_status_and_allows_restart(self):
        await self.nm.start()
        self.assertEqual((await self.nm.status())["state"], "ip_ready")
        with patch.object(self.fake, "properties", side_effect=RuntimeError("observer fault")):
            self.fake.signal()
            done, _ = await asyncio.wait([self.nm._observer], timeout=1)
            self.assertTrue(done)
            with self.assertRaisesRegex(NetworkError, "wifi_observer_failed"):
                await self.nm.status()
            self.assertEqual((await self.provision())["reason"], "wifi_unavailable")
        await self.nm.close()
        self.assertEqual(await self.nm.status(), {"state": "unknown"})
        await self.nm.start()
        self.assertEqual((await self.nm.status())["state"], "ip_ready")

    async def test_observation_switches_to_connected_usb_wifi(self):
        ethernet = ROOT + "/Devices/2"
        usb_wifi = ROOT + "/Devices/3"
        self.fake.state = 30
        self.fake.devices.append(ethernet)
        self.fake.other_properties = {
            (ethernet, DEVICE): {"DeviceType": Variant("u", 1), "State": Variant("u", 100)},
            (usb_wifi, DEVICE): {
                "DeviceType": Variant("u", 2), "State": Variant("u", 100),
                "Ip4Config": Variant("o", IP_PATH),
            },
            (usb_wifi, WIRELESS): {"ActiveAccessPoint": Variant("o", NEW_AP)},
        }
        await self.nm.start()
        self.assertEqual(await self.nm.status(), {"state": "disconnected"})

        self.fake.devices.append(usb_wifi)
        self.fake.signal()
        await self.wait_for_state("ip_ready")
        self.assertEqual(await self.nm.status(), {"state": "ip_ready", "ssid": "New", "signal": 88})

        self.fake.devices.remove(usb_wifi)
        self.fake.signal()
        await self.wait_for_state("disconnected")

        self.fake.devices.append(usb_wifi)
        self.fake.go_back()
        await self.wait_for_state("ip_ready")
        self.assertEqual((await self.nm.status())["ssid"], "Home")

    async def test_scan_filters_and_deduplicates_and_uses_cached_aps_if_denied(self):
        self.fake.aps.update({
            ROOT + "/AccessPoint/3": self.fake.ap(b"Home", 90),
            ROOT + "/AccessPoint/4": self.fake.ap(b"Home", 67, rsn=0x500),
            ROOT + "/AccessPoint/5": self.fake.ap(b"Cafe", 60, rsn=0, flags=0),
            ROOT + "/AccessPoint/6": self.fake.ap(b"Work", 53, rsn=0x200),
            ROOT + "/AccessPoint/7": self.fake.ap(b"Legacy", 51, rsn=0, wpa=0x100),
            ROOT + "/AccessPoint/8": self.fake.ap(b"", 99),
            ROOT + "/AccessPoint/9": self.fake.ap(b"\xff", 99),
        })
        await self.nm.start()
        rows = await self.nm.scan()
        self.assertEqual(rows, [
            {"ssid": "Home", "security": "wpa2-personal", "signal": 90},
            {"ssid": "New", "security": "wpa2-personal", "signal": 88},
            {"ssid": "Home", "security": "wpa3-personal", "signal": 67},
            {"ssid": "Cafe", "security": "open", "signal": 60},
            {"ssid": "Work", "security": "enterprise", "signal": 53},
            {"ssid": "Legacy", "security": "unsupported", "signal": 51},
        ])
        self.fake.scan_allowed = False
        self.assertEqual(await self.nm.scan(), rows)

    async def test_validated_profile_is_saved_and_previous_remains_usable(self):
        original = deepcopy(self.fake.profiles[OLD_PROFILE])
        await self.nm.start()
        result = await self.provision(ssid="Home", security="wpa3-personal", hidden=True)
        self.assertEqual(result, {"result": "accepted", "internet": "unknown"})
        self.assertEqual(self.fake.profiles[OLD_PROFILE], original)
        self.assertEqual(self.fake.on_disk, {OLD_PROFILE, NEW_PROFILE})
        profile = self.fake.profiles[NEW_PROFILE]
        self.assertNotIn("interface-name", profile["connection"])
        self.assertEqual(profile["connection"]["autoconnect-priority"], Variant("i", 171))
        self.assertEqual(profile["connection"]["autoconnect-retries"], Variant("i", 0))
        self.assertEqual(profile["802-11-wireless"]["hidden"], Variant("b", True))
        self.assertEqual(profile["802-11-wireless"]["ssid"], Variant("ay", b"Home"))
        security = profile["802-11-wireless-security"]
        self.assertEqual(security["key-mgmt"], Variant("s", "sae"))
        self.assertEqual(security["pmf"], Variant("i", 3))
        self.assertEqual(security["psk-flags"], Variant("u", 0))
        self.assertFalse(self.fake.checkpoint)
        self.assertFalse(self.journal.exists())
        await self.nm.close()
        self.assertEqual(self.fake.active, NEW_ACTIVE)

    async def test_internet_status_requires_a_configured_networkmanager_check(self):
        manager = {
            "ConnectivityCheckAvailable": Variant("b", True),
            "ConnectivityCheckEnabled": Variant("b", False),
            "Connectivity": Variant("u", 4),
        }
        self.fake.other_properties[ROOT, NM] = manager
        await self.nm.start()
        self.assertEqual(self.nm.internet, "unknown")
        manager["ConnectivityCheckEnabled"] = Variant("b", True)
        await self.nm._refresh()
        self.assertEqual(self.nm.internet, "reachable")
        manager["Connectivity"] = Variant("u", 3)
        await self.nm._refresh()
        self.assertEqual(self.nm.internet, "degraded")

    async def test_validation_rejects_bad_input_before_mutations(self):
        await self.nm.start()
        for args, reason in (
            ({"ssid": "é" * 17}, "invalid_ssid"),
            ({"ssid": "Home\n"}, "invalid_ssid"),
            ({"ssid": "\ud800"}, "invalid_ssid"),
            ({"password": "é" * 8}, "invalid_password"),
            ({"password": "a" * 64, "security": "wpa3-personal"}, "invalid_password"),
            ({"security": "open"}, "unsupported_security"),
            ({"hidden": 1}, "invalid_hidden"),
        ):
            with self.subTest(args=args):
                self.assertEqual((await self.provision(**args))["reason"], reason)
        self.assertNotIn("AddConnection2", self.fake.calls)
        self.assertEqual((await self.provision(ssid="é" * 16, password="A" * 64))["result"], "accepted")

    async def test_bad_association_or_no_route_or_no_usable_address_rolls_back(self):
        await self.nm.start()
        for activation, reason in (
            ("failed", "activation_failed"),
            ("wrong_ssid", "activation_timeout"),
            ("ip_wait", "ip_timeout"),
            ("no_route", "ip_timeout"),
        ):
            with self.subTest(activation=activation):
                self.fake.activation = activation
                self.assertEqual(await self.provision(), {"result": "rejected", "reason": reason})
                self.assertEqual(self.fake.active, OLD_ACTIVE)
                self.assertEqual(set(self.fake.profiles), {OLD_PROFILE})
                self.assertFalse(self.fake.checkpoint)
                self.assertFalse(self.journal.exists())

    async def test_cancelled_operation_waits_for_inflight_save_then_rolls_back(self):
        await self.nm.start()
        self.fake.update_release.clear()
        task = asyncio.create_task(self.provision())
        await asyncio.wait_for(self.fake.update_started.wait(), 1)
        data = self.journal.read_text()
        self.assertNotIn(PASSWORD, data)
        self.assertNotIn('"New"', data)
        self.assertEqual(json.loads(data)["phase"], "pending")
        self.assertEqual(stat.S_IMODE(os.stat(self.journal).st_mode), 0o600)
        self.assertEqual((await self.provision())["reason"], "busy")
        task.cancel()
        await asyncio.sleep(0)
        self.assertFalse(task.done())
        self.fake.update_release.set()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
        self.assertEqual(self.fake.on_disk, {OLD_PROFILE})
        self.assertEqual(self.fake.active, OLD_ACTIVE)
        self.assertFalse(self.journal.exists())

    async def test_close_cancels_candidate_and_restores_previous(self):
        await self.nm.start()
        self.fake.activation = "ip_wait"
        task = asyncio.create_task(self.provision())
        await asyncio.wait_for(self.fake.activating.wait(), 1)
        await self.nm.close()
        self.assertEqual((await task)["reason"], "cancelled")
        self.assertEqual(self.fake.active, OLD_ACTIVE)
        self.assertEqual(await self.nm.status(), {"state": "unknown"})

    async def test_checkpoint_denial_leaves_active_profile_in_service(self):
        self.fake.allow_checkpoint = False
        await self.nm.start()
        self.assertEqual((await self.provision())["reason"], "permission_denied")
        self.assertNotIn("ActivateConnection", self.fake.calls)
        self.assertEqual(self.fake.active, OLD_ACTIVE)
        self.assertEqual(set(self.fake.profiles), {OLD_PROFILE})
        self.assertFalse(self.journal.exists())

    async def test_lost_add_reply_keeps_journal_for_late_candidate(self):
        self.fake.lose_add_reply = True
        await self.nm.start()
        self.assertEqual((await self.provision())["reason"], "network_manager_error")
        self.assertTrue(self.journal.exists())
        self.assertEqual((await self.provision())["reason"], "recovery_pending")
        async with asyncio.timeout(1):
            while self.journal.exists():
                await asyncio.sleep(0.01)
        self.assertIn("Delete", self.fake.calls)
        self.assertEqual(set(self.fake.profiles), {OLD_PROFILE})
        self.assertEqual(self.fake.active, OLD_ACTIVE)

    def seed_crash(self, phase="pending", owner=":1.42", bus_id=BUS_ID, on_disk=True):
        candidate = str(uuid4())
        self.fake.profiles[NEW_PROFILE] = {"connection": {"uuid": Variant("s", candidate)}}
        if on_disk:
            self.fake.on_disk.add(NEW_PROFILE)
        self.fake.checkpoint = True
        self.fake.active = NEW_ACTIVE
        Journal(self.journal).write(Transaction(candidate, OLD_UUID, phase, CHECKPOINT, bus_id, owner))

    async def test_restart_rolls_back_uncommitted_disk_profile(self):
        self.seed_crash()
        await self.nm.start()
        self.assertEqual(self.fake.on_disk, {OLD_PROFILE})
        self.assertEqual(self.fake.active, OLD_ACTIVE)
        self.assertEqual(self.fake.calls.count("CheckpointRollback"), 1)
        self.assertFalse(self.journal.exists())

    async def test_restart_restores_previous_when_checkpoint_already_destroyed(self):
        self.seed_crash()
        self.fake.checkpoint = False
        await self.nm.start()
        self.assertEqual(self.fake.active, OLD_ACTIVE)
        self.assertEqual(self.fake.on_disk, {OLD_PROFILE})
        self.assertNotIn("CheckpointRollback", self.fake.calls)
        self.assertEqual(self.fake.calls.count("ActivateConnection"), 1)
        self.assertFalse(self.journal.exists())

    async def test_restart_keeps_committed_profile(self):
        self.seed_crash(phase="committed")
        self.fake.checkpoint = False
        await self.nm.start()
        self.assertEqual(self.fake.on_disk, {OLD_PROFILE, NEW_PROFILE})
        self.assertEqual(self.fake.active, NEW_ACTIVE)
        self.assertNotIn("Delete", self.fake.calls)
        self.assertFalse(self.journal.exists())

    async def test_restart_ignores_checkpoint_path_reused_by_different_bus(self):
        self.seed_crash(bus_id="12" * 16, on_disk=False)
        await self.nm.start()
        self.assertEqual(set(self.fake.profiles), {OLD_PROFILE})
        self.assertEqual(self.fake.active, OLD_ACTIVE)
        self.assertNotIn("CheckpointRollback", self.fake.calls)
        self.assertTrue(self.fake.checkpoint)
        self.assertFalse(self.journal.exists())

    async def test_recovery_retries_when_networkmanager_returns(self):
        self.seed_crash()
        self.fake.owner = None
        with self.assertLogs("appliance.networking", level="WARNING"):
            await self.nm.start()
        self.assertTrue(self.journal.exists())
        self.assertEqual(await self.nm.status(), {"state": "unknown"})
        self.fake.owner = ":1.42"
        self.fake.signal()
        async with asyncio.timeout(1):
            while self.journal.exists():
                await asyncio.sleep(0.01)
        self.assertEqual(self.fake.active, OLD_ACTIVE)

    async def test_recovery_retains_journal_on_denial_and_retries(self):
        self.seed_crash()
        self.fake.fail_delete = True
        with self.assertLogs("appliance.networking", level="WARNING") as logs:
            await self.nm.start()
        self.assertNotIn(PASSWORD, "".join(logs.output))
        self.assertEqual((await self.provision())["reason"], "recovery_pending")
        self.assertTrue(self.journal.exists())
        self.fake.fail_delete = False
        self.fake.signal()
        async with asyncio.timeout(1):
            while self.journal.exists():
                await asyncio.sleep(0.01)
        self.assertEqual(self.fake.active, OLD_ACTIVE)

    async def test_corrupt_journal_blocks_mutation(self):
        self.journal.write_text('{"candidate":"invalid uuid"}')
        with self.assertLogs("appliance.networking", level="WARNING"):
            await self.nm.start()
        self.assertEqual((await self.provision())["reason"], "recovery_pending")
        self.assertTrue(self.journal.exists())
        self.assertNotIn("Delete", self.fake.calls)
        self.assertNotIn("AddConnection2", self.fake.calls)

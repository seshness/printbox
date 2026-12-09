import importlib.util
import sys
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import Mock, patch

TOOLS = Path(__file__).parents[1] / "roles" / "printing" / "files"
spec = importlib.util.spec_from_file_location(
    "monitor_printer", TOOLS / "monitor_printer.py"
)
watcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watcher)


class UsbEvent(dict):
    def __init__(self, action, interfaces=":070104:"):
        self.action = action
        if interfaces is not None:
            self["ID_USB_INTERFACES"] = interfaces


class EndOfSimulation(Exception):
    pass


class FakeMonitor:
    def __init__(self, events, stop_at):
        self.events = deque(events)
        self.now = 0
        self.started = False
        self.stop_at = stop_at

    def start(self):
        self.started = True

    def poll(self, timeout):
        assert self.started
        deadline = self.now + timeout
        if self.events and self.events[0][0] <= min(deadline, self.stop_at):
            when, event = self.events.popleft()
            self.now = max(self.now, when)
            return event
        if deadline > self.stop_at:
            raise EndOfSimulation
        self.now = deadline
        return None


class MonitorPrinterTests(unittest.TestCase):
    def run_monitor(self, events=(), reconcile=lambda monitor: None, stop_at=None):
        if stop_at is None:
            stop_at = (events[-1][0] if events else 0) + 100
        monitor = FakeMonitor(events, stop_at)
        checks = []

        def check():
            checks.append(monitor.now)
            reconcile(monitor)

        with self.assertRaises(EndOfSimulation):
            watcher.watch(monitor, check, clock=lambda: monitor.now)
        return checks

    def test_subscribes_to_processed_usb_device_events(self):
        pyudev = Mock()
        with (
            patch.dict(sys.modules, {"pyudev": pyudev}),
            patch.object(watcher, "watch") as watch,
        ):
            watcher.main()

        monitor = pyudev.Monitor.from_netlink.return_value
        pyudev.Monitor.from_netlink.assert_called_once_with(
            pyudev.Context.return_value, source="udev"
        )
        monitor.filter_by.assert_called_once_with("usb", device_type="usb_device")
        watch.assert_called_once_with(monitor, watcher.reconcile)

    def test_startup_checks_allow_for_slow_ipp_usb(self):
        online = []

        def reconcile(monitor):
            if monitor.now >= 45:
                online.append(monitor.now)

        checks = self.run_monitor(reconcile=reconcile)
        self.assertEqual(checks, [0, 2, 5, 10, 20, 40, 60])
        self.assertEqual(online, [60])

    def test_idle_check_runs_without_a_printer_event(self):
        checks = self.run_monitor([(359, UsbEvent("add", ":030101:"))], stop_at=660)
        self.assertEqual(checks, [0, 2, 5, 10, 20, 40, 60, 360, 660])

    def test_removal_without_properties_wakes_an_idle_monitor(self):
        checks = self.run_monitor([(120, UsbEvent("remove", None))])
        self.assertEqual(checks[7:], [121, 123, 126, 131, 141, 161, 181])

    def test_rapid_swaps_coalesce_and_retry_after_the_old_endpoint_disappears(self):
        observed = []

        def reconcile(monitor):
            if monitor.now >= 120:
                observed.append("old" if monitor.now < 124 else "replacement")

        checks = self.run_monitor(
            [
                (120, UsbEvent("remove")),
                (120.25, UsbEvent("add")),
                (120.5, UsbEvent("remove")),
                (120.75, UsbEvent("add")),
            ],
            reconcile=reconcile,
        )
        self.assertEqual(
            checks[7:], [121.75, 123.75, 126.75, 131.75, 141.75, 161.75, 181.75]
        )
        self.assertEqual(observed, ["old", "old"] + ["replacement"] * 5)

    def test_handles_hotplug_queued_during_a_slow_reconciliation(self):
        def reconcile(monitor):
            if monitor.now == 0:
                monitor.now = 20

        checks = self.run_monitor(
            [(2, UsbEvent("remove")), (3, UsbEvent("add", ":070102:"))],
            reconcile=reconcile,
        )
        self.assertEqual(checks, [0, 21, 23, 26, 31, 41, 61, 81])

    def test_missed_checks_are_coalesced_after_a_slow_reconciliation(self):
        def reconcile(monitor):
            if monitor.now == 0:
                monitor.now = 17

        checks = self.run_monitor(reconcile=reconcile)
        self.assertEqual(checks, [0, 17, 20, 40, 60])

    def test_ignores_unrelated_usb_and_driver_events(self):
        checks = self.run_monitor(
            [(120, UsbEvent("add", ":030101:")), (200, UsbEvent("bind"))],
        )
        self.assertEqual(checks, [0, 2, 5, 10, 20, 40, 60])

import importlib.util
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import Mock, call, patch

TOOLS = Path(__file__).parents[1] / "roles" / "printing" / "files"
spec = importlib.util.spec_from_file_location(
    "reconcile_printer", TOOLS / "reconcile_printer.py"
)
reconciler = importlib.util.module_from_spec(spec)
cups = ModuleType("cups")
cups.Connection = Mock()
with (
    patch.object(sys, "path", [str(TOOLS), *sys.path]),
    patch.dict(sys.modules, {"cups": cups}),
):
    spec.loader.exec_module(reconciler)


class ReconcilePrinterTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.state = root / "target.json"
        self.enterContext(patch.object(reconciler, "STATE", self.state))
        self.connection = self.enterContext(
            patch.object(cups, "Connection")
        ).return_value
        self.connection.getClasses.return_value = {}
        self.command = self.enterContext(patch.object(reconciler, "queue_command"))
        self.select = self.enterContext(patch.object(reconciler, "select_printer"))
        self.configure = self.enterContext(patch.object(reconciler, "configure_target"))
        self.old = (
            "ipp://localhost:60000/ipp/print",
            "everywhere",
            {"printer-uuid": "old"},
        )
        self.new = (self.old[0], "everywhere", {"printer-uuid": "new"})

    def test_keeps_manual_queue(self):
        self.connection.getPrinters.return_value = {"letters": {"printer-state": 3}}
        reconciler.main()
        self.select.assert_not_called()
        self.command.assert_not_called()
        self.configure.assert_not_called()

    def test_leaves_managed_queue_accepting_while_printer_is_absent(self):
        self.state.write_text(json.dumps(self.old))
        self.connection.getPrinters.return_value = {"letters": {"printer-state": 3}}
        self.select.return_value = None
        reconciler.main()
        self.command.assert_called_once_with("cupsdisable", "-r", reconciler.WAITING)
        self.configure.assert_not_called()

    def test_rebuilds_driver_when_a_replacement_reuses_the_endpoint(self):
        self.state.write_text(json.dumps(self.old))
        self.connection.getPrinters.return_value = {
            "letters": {"device-uri": self.old[0], "printer-state": 3},
        }
        self.select.return_value = self.new
        reconciler.main()
        self.configure.assert_called_once_with(
            self.new[0], self.new[1], force_driver=True
        )
        self.assertEqual(
            self.command.call_args_list,
            [
                call("cupsdisable", "-r", reconciler.WAITING),
                call("cupsenable"),
            ],
        )
        self.assertEqual(json.loads(self.state.read_text()), list(self.new))

    def test_waits_when_replacement_disappears_during_configuration(self):
        self.state.write_text(json.dumps(self.old))
        self.connection.getPrinters.return_value = {
            "letters": {"device-uri": self.old[0], "printer-state": 3},
        }
        self.select.side_effect = [self.new, None]
        reconciler.main()
        self.command.assert_called_once_with("cupsdisable", "-r", reconciler.WAITING)

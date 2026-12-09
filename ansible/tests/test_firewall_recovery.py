import importlib.machinery
import importlib.util
import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

PATH = Path(__file__).parents[1] / "roles/firewall/files/printbox-firewall"
loader = importlib.machinery.SourceFileLoader("firewall", str(PATH))
spec = importlib.util.spec_from_loader(loader.name, loader)
firewall = importlib.util.module_from_spec(spec)
loader.exec_module(firewall)

FULL = "table inet printbox {\n# full rules\n}\n"
RESCUE = "table inet printbox {\n# recovery rules\n}\n"


class FirewallRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        directory = Path(temporary)
        self.enterContext(patch.multiple(
            firewall,
            COMMITTED=directory / "rules.nft",
            LAST_GOOD=directory / "rules.last-good.nft",
            RECOVERY=directory / "recovery.nft",
            PENDING=directory / "pending.json",
        ))
        self.run_nft = self.enterContext(patch.object(firewall, "run"))
        self.enterContext(redirect_stderr(io.StringIO()))

    def test_supports_rules_committed_before_checksums_were_added(self):
        firewall.COMMITTED.write_text("# digest token\n" + FULL)
        firewall.load()
        self.run_nft.assert_called_once_with("/usr/sbin/nft", "-f", "-", data=firewall.REPLACE + FULL)

    def test_corrupt_primary_loads_identical_last_good_copy(self):
        firewall.COMMITTED.write_text(firewall.encode_rules("# primary", FULL).replace("full", "damaged"))
        firewall.LAST_GOOD.write_text(firewall.encode_rules("# previous", FULL))
        firewall.load()
        self.run_nft.assert_called_once_with("/usr/sbin/nft", "-f", "-", data=firewall.REPLACE + FULL)

    def test_kernel_rejection_loads_rescue_rules(self):
        firewall.COMMITTED.write_text(firewall.encode_rules("# primary", FULL))
        firewall.LAST_GOOD.write_text(firewall.encode_rules("# previous", FULL))
        firewall.RECOVERY.write_text(firewall.encode_rules("# rescue", RESCUE))
        rejected = subprocess.CalledProcessError(1, "nft")
        self.run_nft.side_effect = [rejected, rejected, ""]
        firewall.load()
        self.assertEqual(self.run_nft.call_count, 3)
        self.assertEqual(self.run_nft.call_args.kwargs["data"], firewall.REPLACE + RESCUE)

    def test_absent_or_empty_rules_fail_without_clearing_the_firewall(self):
        firewall.COMMITTED.write_text("")
        with self.assertRaisesRegex(ValueError, "No usable"):
            firewall.load()
        self.run_nft.assert_not_called()

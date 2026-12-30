"""RC1 regressions against real, synthetic Git checkouts; no network."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from lexagent.provision_inventory import FILES, inventory_checkout
from lexagent.openhands_adapter import V5


class InventoryIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        self.git("init", "-q")
        self.git("config", "user.name", "Offline fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("remote", "add", "origin", "https://github.com/" + V5)
        for name in FILES[:2]:
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("BNS section 103")
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)

    def test_missing_tracked_file_is_not_silently_omitted(self):
        (self.repo / FILES[1]).unlink()
        with self.assertRaises(ValueError):
            inventory_checkout(self.repo)

    def test_dangling_symlink_is_not_silently_omitted(self):
        path = self.repo / FILES[1]
        path.unlink()
        path.symlink_to("missing")
        with self.assertRaises(ValueError):
            inventory_checkout(self.repo)

    def test_untracked_approved_path_denied(self):
        path = self.repo / FILES[2]
        path.write_text("BSA section 63")
        with self.assertRaises(ValueError):
            inventory_checkout(self.repo)

    def test_clean_partial_manifest_remains_valid(self):
        report = inventory_checkout(self.repo)
        self.assertEqual(len(report["files"]), 2)
        self.assertFalse(report["coverage_verified"])
        self.assertFalse(report["publication_allowed"])

    def test_committed_symlink_mode_denied_even_with_matching_regular_bytes(self):
        path = self.repo / FILES[1]
        path.unlink()
        path.symlink_to("BNS section 103")
        self.git("add", FILES[1])
        self.git("commit", "-qm", "symlink fixture")
        path.unlink()
        path.write_text("BNS section 103")
        with self.assertRaises(ValueError):
            inventory_checkout(self.repo)

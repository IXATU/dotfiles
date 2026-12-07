"""Repository/temp fixtures only. Never invoke the real Windows staging bootstrap."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "dc_transport", REPO / "scripts/dc/windows/launch_from_wsl.py"
)
transport = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(transport)


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        names = (*transport.FILES, "scripts/dc/windows/launch_from_wsl.py", "scripts/dc/windows/run-from-wsl.sh")
        for name in names:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"reviewed\r\nexact bytes\n")

    def snapshot(self, action="Update", apply=False):
        with patch.object(transport.subprocess, "check_output", return_value="\\\\wsl.localhost\\Ubuntu\\fixture\n"):
            return transport.snapshot(self.root, action, apply)

    def test_exact_bytes_and_no_other_files(self):
        (self.root / "unrelated-private-data").write_text("not copied or read")
        request = self.snapshot()
        self.assertEqual(len(request["files"]), 9)
        self.assertFalse(request["apply"])
        self.assertEqual({x["path"] for x in request["files"]}, set(transport.FILES))
        for entry in request["files"]:
            self.assertEqual(entry["sha256"], hashlib.sha256(b"reviewed\r\nexact bytes\n").hexdigest())
        path = self.root / transport.FILES[0]
        path.write_bytes(b"reviewed\nexact bytes\n")
        self.assertNotEqual(request["files"][0]["sha256"], self.snapshot()["files"][0]["sha256"])

    def test_zone_sidecar_rejected_before_native_process(self):
        path = self.root / transport.FILES[0]
        Path(str(path) + ":Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n")
        with self.assertRaisesRegex(ValueError, "Zone.Identifier"):
            self.snapshot()

    def test_installed_operations_do_not_copy_or_hash_checkout_controls(self):
        for action in ("Status", "Verify", "Stop", "Rollback"):
            with patch.object(Path, "read_bytes", side_effect=AssertionError("Source must not be read")):
                request = self.snapshot(action)
            self.assertEqual(request["files"], [])
            self.assertIsNone(request["source"])

    def test_zone_xattr_rejected(self):
        with patch.object(transport.os, "listxattr", return_value=["user.Zone.Identifier"]):
            with self.assertRaisesRegex(ValueError, "Zone-marked"):
                self.snapshot()

    def test_uninspectable_metadata_rejected(self):
        with patch.object(transport.os, "listxattr", side_effect=PermissionError("fixture")):
            with self.assertRaises(PermissionError):
                self.snapshot()

    def test_symlink_rejected(self):
        path = self.root / transport.FILES[0]
        path.unlink()
        path.symlink_to(self.root / transport.FILES[1])
        with self.assertRaisesRegex(ValueError, "Symlink"):
            self.snapshot()

    def test_native_dispatch_uses_fixed_code_and_data_only(self):
        request = self.snapshot()
        for apply, dry, expected in (("0", "0", False), ("1", "0", True), ("1", "1", False)):
            with patch.object(transport, "snapshot", return_value=request) as snapshot:
                with patch.object(transport.subprocess, "run", return_value=subprocess.CompletedProcess([], 17)) as native:
                    with patch.object(transport.sys, "argv", ["launcher", "Update"]):
                        with patch.dict(os.environ, {"APPLY": apply, "DRY_RUN": dry}):
                            self.assertEqual(transport.main(), 17)
                self.assertEqual(snapshot.call_args.args[2], expected)
                args = native.call_args.args[0]
                self.assertEqual(args[-2:], ["-Command", transport.BOOTSTRAP])
                self.assertEqual(json.loads(native.call_args.kwargs["input"]), request)
                self.assertNotIn("-ExecutionPolicy", args)
                self.assertNotIn("-File", args)  # Only the bootstrap dispatches local -File.

    def test_bootstrap_path_boundaries_and_action_routing(self):
        drive = re.search(r"\$path -notmatch '([^']+)'", transport.BOOTSTRAP)[1]
        source = re.search(r"\$request.source -notmatch '([^']+)'", transport.BOOTSTRAP)[1]
        self.assertRegex("C:\\Users\\Fixture\\stage", drive)
        self.assertIsNone(re.search(drive, "\\\\server\\share\\script.ps1"))
        self.assertRegex("\\\\wsl.localhost\\Ubuntu\\home\\fixture", source)
        self.assertRegex("\\\\wsl$\\Ubuntu\\home\\fixture", source)
        self.assertIsNone(re.search(source, "\\\\other-server\\share"))
        self.assertIn("@('Status','Verify','Stop','Rollback')", transport.BOOTSTRAP)
        self.assertIn("$target = $installed", transport.BOOTSTRAP)
        self.assertIn("$target = Join-Path $stage", transport.BOOTSTRAP)
        self.assertNotIn("Invoke-Expression", transport.BOOTSTRAP)
        self.assertNotIn("Unblock-File", transport.BOOTSTRAP)
        self.assertNotIn("Set-ExecutionPolicy", transport.BOOTSTRAP)


if __name__ == "__main__":
    unittest.main()

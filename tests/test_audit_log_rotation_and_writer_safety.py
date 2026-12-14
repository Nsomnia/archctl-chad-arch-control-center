# SPDX-License-Identifier: GPL-2.0-only
"""Audit-log rotation plus atomic-writer safety (backup, modes, dry-run, failure)."""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.core_configuration_logging_and_paths.audit_action_logger import ArchctlAuditActionLogger
from archctl.core_configuration_logging_and_paths.persistent_application_configuration import (
    ArchctlPersistentApplicationConfiguration,
)
from archctl.core_configuration_logging_and_paths.xdg_config_and_data_directory_paths import xdg_config_dir
from archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer import (
    ArchctlPrivilegedCommandRunner,
)


class AuditLogRotationAndWriterSafety(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.root = Path(self._tmpdir.name)
        self._env = mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_DATA_HOME": str(self.root / "data"),
        })
        self._env.start()
        self.addCleanup(self._env.stop)
        self.data_dir = self.root / "data" / "archctl"
        self.data_dir.mkdir(parents=True)

    # -- audit log rotation --------------------------------------------------
    def test_oversized_log_is_rotated_to_numbered_archive(self):
        log = self.data_dir / "archctl.log"
        log.write_text("x" * 4096 + "\n")
        logger = ArchctlAuditActionLogger(max_kib=1, keep_archives=2)
        self.assertTrue((self.data_dir / "archctl.log.1").exists())
        self.assertIn("rotated", log.read_text())
        self.assertLess(log.stat().st_size, 4096)
        self.assertIn("rotated", "\n".join(logger.entries))

    def test_second_rotation_shifts_archives(self):
        (self.data_dir / "archctl.log").write_text("first\n" * 400)
        ArchctlAuditActionLogger(max_kib=1, keep_archives=2)
        (self.data_dir / "archctl.log").write_text("second\n" * 400)
        ArchctlAuditActionLogger(max_kib=1, keep_archives=2)
        self.assertIn("first", (self.data_dir / "archctl.log.2").read_text())
        self.assertIn("second", (self.data_dir / "archctl.log.1").read_text())

    def test_rotation_can_be_disabled_for_dry_run(self):
        log = self.data_dir / "archctl.log"
        log.write_text("x" * 4096)
        ArchctlAuditActionLogger(max_kib=1, rotate=False)
        self.assertEqual(log.stat().st_size, 4096)
        self.assertFalse((self.data_dir / "archctl.log.1").exists())

    def test_small_log_is_left_alone(self):
        log = self.data_dir / "archctl.log"
        log.write_text("small\n")
        ArchctlAuditActionLogger(max_kib=1024)
        self.assertEqual(log.read_text(), "small\n")
        self.assertFalse((self.data_dir / "archctl.log.1").exists())

    # -- config robustness ---------------------------------------------------
    def test_corrupt_config_is_quarantined_and_defaults_recreated(self):
        config_dir = xdg_config_dir()
        config_dir.mkdir(parents=True, exist_ok=True)
        (config_dir / "config.json").write_text("{definitely not json", encoding="utf-8")
        cfg = ArchctlPersistentApplicationConfiguration.load()
        self.assertIsInstance(cfg, ArchctlPersistentApplicationConfiguration)
        self.assertEqual(len(list(config_dir.glob("config.json.corrupt-*"))), 1)
        self.assertIsInstance(json.loads((config_dir / "config.json").read_text(encoding="utf-8")), dict)

    def test_relative_xdg_environment_value_is_ignored(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "relative/path", "HOME": str(self.root)}):
            self.assertTrue(xdg_config_dir().is_absolute())
            self.assertEqual(xdg_config_dir(), self.root / ".config" / "archctl")

    # -- atomic writer -------------------------------------------------------
    def _runner(self, dry_run=False):
        return ArchctlPrivilegedCommandRunner(ArchctlAuditActionLogger(), dry_run=dry_run)

    def test_writer_backs_up_and_preserves_mode(self):
        target = self.root / "pacman.conf"
        target.write_text("original\n")
        target.chmod(0o600)
        ok, msg = self._runner().write_system_file(target, "changed\n")
        self.assertTrue(ok, msg)
        self.assertEqual(target.read_text(), "changed\n")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        backups = list((self.data_dir / "backups").glob("pacman.conf.*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), "original\n")

    def test_writer_creates_missing_parent_directories(self):
        target = self.root / "deep" / "nested" / "file.conf"
        ok, msg = self._runner().write_system_file(target, "hello\n")
        self.assertTrue(ok, msg)
        self.assertEqual(target.read_text(), "hello\n")

    def test_writer_dry_run_writes_no_file_and_no_backup(self):
        target = self.root / "pacman.conf"
        target.write_text("original\n")
        runner = self._runner(dry_run=True)
        ok, msg = runner.write_system_file(target, "changed\n")
        self.assertTrue(ok)
        self.assertIn("[dry-run]", msg)
        self.assertEqual(target.read_text(), "original\n")
        self.assertEqual(list((self.data_dir / "backups").iterdir()), [])

    def test_backup_failure_refuses_to_overwrite(self):
        target = self.root / "pacman.conf"
        target.write_text("original\n")
        with mock.patch(
            "archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer.shutil.copy2",
            side_effect=OSError("disk full"),
        ):
            ok, msg = self._runner().write_system_file(target, "changed\n")
        self.assertFalse(ok)
        self.assertIn("refusing", msg)
        self.assertEqual(target.read_text(), "original\n")

    def test_run_without_privilege_tool_reports_cleanly(self):
        runner = self._runner()
        runner.priv_tool = None
        with mock.patch("os.geteuid", return_value=1000):
            rc, _, err = runner.run(["pacman", "-Sy"], need_root=True)
        self.assertEqual(rc, 126)
        self.assertIn("No privilege escalation tool", err)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: GPL-2.0-only
"""Sysctl module: parser, precedence, drift, drop-in preview and safe writes."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.core_configuration_logging_and_paths.audit_action_logger import ArchctlAuditActionLogger
from archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer import (
    ArchctlPrivilegedCommandRunner,
)
from archctl.system_tweaks_and_performance_optimization.sysctl_kernel_parameter_tweak_module import (
    SysctlParameterAssignment,
    apply_sysctl_dropin_write_plan,
    build_sysctl_dropin_write_plan,
    build_sysctl_parameter_reports,
    canonical_sysctl_key,
    collect_persistent_sysctl_assignments,
    discover_sysctl_configuration_files,
    parse_sysctl_configuration_text,
    read_live_sysctl_value,
    render_sysctl_dropin,
)

SAMPLE = """\
# a comment
; another comment
vm.swappiness = 10
net.ipv4.tcp_fin_timeout=30
-kernel.printk = 4 4 1 7
net/ipv4/ip_forward = 1
this is not an assignment
"""


class FakeRunner:
    """Records writes/runs; optionally rejects sysctl validation."""

    def __init__(self, run_rc=0):
        self.run_rc = run_rc
        self.writes = []
        self.runs = []
        self.removed = []
        self.dry_run = False

    def write_system_file(self, target, content, backup=True):
        self.writes.append((Path(target), content, backup))
        return True, f"Saved {target}"

    def run(self, cmd, need_root=False, stdin_bytes=None, timeout=120):
        self.runs.append(cmd)
        return self.run_rc, "", "boom" if self.run_rc else ""

    def remove_system_file(self, target):
        self.removed.append(Path(target))
        return True


class SysctlKernelParameterModule(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.root = Path(self._tmpdir.name)

    # -- parser --------------------------------------------------------------
    def test_parse_comments_values_flags_and_slash_keys(self):
        parsed = parse_sysctl_configuration_text(SAMPLE, Path("/etc/sysctl.d/x.conf"))
        self.assertEqual([a.key for a in parsed], [
            "vm.swappiness", "net.ipv4.tcp_fin_timeout", "kernel.printk", "net.ipv4.ip_forward",
        ])
        self.assertEqual(parsed[0].value, "10")
        self.assertEqual(parsed[2].value, "4 4 1 7")
        self.assertTrue(parsed[2].ignore_errors)
        self.assertEqual(parsed[3].line_number, 6)
        self.assertEqual(canonical_sysctl_key("net/ipv4/ip_forward"), "net.ipv4.ip_forward")

    def test_parse_round_trips_values_with_tabs_as_display_tokens(self):
        parsed = parse_sysctl_configuration_text("net.ipv4.ip_local_port_range = 32768\t60999\n", Path("x"))
        self.assertEqual(parsed[0].value, "32768\t60999")

    # -- discovery / precedence ---------------------------------------------
    def test_discovery_resolves_same_name_by_directory_precedence(self):
        etc, run, usr = self.root / "etc", self.root / "run", self.root / "usr"
        for directory in (etc, run, usr):
            (directory / "sysctl.d").mkdir(parents=True)
        (usr / "sysctl.d" / "40-c.conf").write_text("a.b = 1\n")
        (usr / "sysctl.d" / "50-a.conf").write_text("a.b = 9\n")
        (run / "sysctl.d" / "50-a.conf").write_text("a.b = 8\n")
        (etc / "sysctl.d" / "50-a.conf").write_text("a.b = 7\n")
        (etc / "sysctl.d" / "60-b.conf").write_text("a.c = 1\n")
        legacy = etc / "sysctl.conf"
        legacy.write_text("a.d = 1\n")
        files = discover_sysctl_configuration_files(
            (etc / "sysctl.d", run / "sysctl.d", usr / "sysctl.d"), legacy
        )
        self.assertEqual([p.name for p in files], ["40-c.conf", "50-a.conf", "60-b.conf", "sysctl.conf"])
        self.assertEqual(files[1], etc / "sysctl.d" / "50-a.conf")

    def test_collect_persistent_later_file_wins(self):
        first, second = self.root / "10-first.conf", self.root / "20-second.conf"
        first.write_text("vm.x = 1\nvm.y = 2\n")
        second.write_text("vm.x = 3\n")
        merged = collect_persistent_sysctl_assignments([first, second])
        self.assertEqual(merged["vm.x"].value, "3")
        self.assertEqual(merged["vm.y"].value, "2")
        self.assertEqual(merged["vm.x"].source_path, second)

    # -- live overlay / drift ------------------------------------------------
    def test_live_value_read_and_whitespace_normalisation(self):
        (self.root / "net" / "ipv4").mkdir(parents=True)
        (self.root / "net" / "ipv4" / "ip_forward").write_text("1\n")
        (self.root / "kernel").mkdir()
        (self.root / "kernel" / "x").write_text("a\tb\n")
        self.assertEqual(read_live_sysctl_value("net.ipv4.ip_forward", self.root), "1")
        self.assertEqual(read_live_sysctl_value("kernel.x", self.root), "a b")
        self.assertIsNone(read_live_sysctl_value("does.not.exist", self.root))

    def test_reports_flag_drift_only_when_both_sides_exist(self):
        (self.root / "vm").mkdir()
        (self.root / "vm" / "swappiness").write_text("150\n")
        persistent = {
            "vm.swappiness": SysctlParameterAssignment("vm.swappiness", "100", Path("p"), 1, "vm.swappiness = 100"),
            "vm.not_live": SysctlParameterAssignment("vm.not_live", "1", Path("p"), 2, "vm.not_live = 1"),
        }
        reports = {r.key: r for r in build_sysctl_parameter_reports(persistent, proc_root=self.root)}
        self.assertTrue(reports["vm.swappiness"].drift)
        self.assertFalse(reports["vm.not_live"].drift)
        self.assertIsNone(reports["vm.not_live"].live_value)

    # -- drop-in rendering / plans -------------------------------------------
    def test_render_dropin_is_deterministic_and_sorted(self):
        text = render_sysctl_dropin({"zzz.b": "2", "aaa.a": "1"})
        self.assertLess(text.index("aaa.a = 1"), text.index("zzz.b = 2"))
        self.assertIn("Managed by archctl", text)
        self.assertTrue(text.endswith("\n"))

    def test_plan_merges_existing_dropin_and_shows_diff(self):
        target = self.root / "99-archctl.conf"
        target.write_text("vm.a = 1\n")
        plan = build_sysctl_dropin_write_plan(target, {"vm.b": "2"})
        self.assertTrue(plan.target_existed)
        self.assertIn("vm.a = 1", plan.proposed_text)
        self.assertIn("vm.b = 2", plan.proposed_text)
        diff = plan.unified_diff()
        self.assertIn("+vm.b = 2", diff)
        self.assertTrue(plan.has_changes())

    # -- apply / validate / rollback -----------------------------------------
    def test_apply_success_writes_then_validates(self):
        target = self.root / "99.conf"
        runner = FakeRunner()
        ok, msg = apply_sysctl_dropin_write_plan(build_sysctl_dropin_write_plan(target, {"vm.a": "1"}), runner, log_cb=lambda _: None)
        self.assertTrue(ok, msg)
        self.assertEqual(len(runner.writes), 1)
        self.assertEqual(runner.runs, [["sysctl", "-p", str(target)]])

    def test_apply_validation_failure_restores_previous_dropin(self):
        target = self.root / "99.conf"
        target.write_text("vm.a = 1\n")
        runner = FakeRunner(run_rc=1)
        ok, msg = apply_sysctl_dropin_write_plan(build_sysctl_dropin_write_plan(target, {"vm.a": "2"}), runner, log_cb=lambda _: None)
        self.assertFalse(ok)
        self.assertIn("rejected", msg)
        self.assertEqual(runner.writes[-1][1], "vm.a = 1\n")  # prior content restored
        self.assertFalse(runner.writes[-1][2])                # no backup of our own rollback

    def test_apply_validation_failure_removes_brand_new_dropin(self):
        target = self.root / "99.conf"
        runner = FakeRunner(run_rc=1)
        ok, _ = apply_sysctl_dropin_write_plan(build_sysctl_dropin_write_plan(target, {"vm.a": "1"}), runner, log_cb=lambda _: None)
        self.assertFalse(ok)
        self.assertEqual(runner.removed, [target])

    def test_dry_run_touches_nothing(self):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        with mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(Path(tmpdir.name) / "config"),
            "XDG_DATA_HOME": str(Path(tmpdir.name) / "data"),
        }):
            runner = ArchctlPrivilegedCommandRunner(ArchctlAuditActionLogger(), dry_run=True)
            target = self.root / "dry.conf"
            ok, msg = apply_sysctl_dropin_write_plan(build_sysctl_dropin_write_plan(target, {"vm.a": "1"}), runner, log_cb=lambda _: None)
            self.assertTrue(ok, msg)
            self.assertFalse(target.exists())
            backups = Path(tmpdir.name) / "data" / "archctl" / "backups"
            self.assertEqual(list(backups.iterdir()), [])


if __name__ == "__main__":
    unittest.main()

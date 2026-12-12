#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Privilege escalation (sudo/doas/pkexec), subprocess runner, atomic writers."""

import datetime
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from archctl.core_configuration_logging_and_paths.audit_action_logger import ArchctlAuditActionLogger
from archctl.core_configuration_logging_and_paths.xdg_config_and_data_directory_paths import xdg_data_dir

def find_priv_esc() -> Optional[str]:
    """Locate sudo/doas/pkexec when not running as UID 0."""
    if os.geteuid() == 0:
        return None
    return next((t for t in ("sudo", "doas", "pkexec") if shutil.which(t)), None)


class ArchctlPrivilegedCommandRunner:
    """
    class ArchctlPrivilegedCommandRunner - Safe subprocess executor & atomic privileged writer
    """

    def __init__(self, logger: ArchctlAuditActionLogger, dry_run: bool = False) -> None:
        self.logger = logger
        self.dry_run = dry_run
        self.priv_tool = find_priv_esc()

    def run(
        self,
        cmd: List[str],
        need_root: bool = False,
        stdin_bytes: Optional[bytes] = None,
        timeout: int = 120,
    ) -> Tuple[int, str, str]:
        """
        ArchctlPrivilegedCommandRunner.run() - Execute command with privilege escalation if needed
        @cmd: Argument vector
        @need_root: Prepend sudo/doas/pkexec if euid != 0
        @stdin_bytes: Optional bytes fed to stdin
        @timeout: Timeout in seconds
        Return: (exit_code, stdout, stderr).
        """
        full = ([self.priv_tool] + cmd) if (need_root and os.geteuid() != 0 and self.priv_tool) else cmd
        if self.dry_run and need_root:
            self.logger.log("INFO", f"[DRY-RUN] {' '.join(full)}")
            return 0, f"[dry-run] {' '.join(full)}", ""
        try:
            p = subprocess.run(full, input=stdin_bytes, capture_output=True, timeout=timeout)
            out, err = p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
            self.logger.log("OK" if p.returncode == 0 else "WARN", f"rc={p.returncode}: {' '.join(full)}")
            return p.returncode, out, err
        except subprocess.TimeoutExpired:
            self.logger.log("ERR", f"timeout({timeout}s): {' '.join(full)}")
            return 124, "", f"Timed out after {timeout}s"
        except OSError as exc:
            self.logger.log("ERR", f"exec error ({exc}): {' '.join(full)}")
            return 127, "", str(exc)

    def write_system_file(self, target: Path, content: str, backup: bool = True) -> Tuple[bool, str]:
        """
        ArchctlPrivilegedCommandRunner.write_system_file() - Backup & atomically write system config
        @target: Destination file path
        @content: Complete file payload
        @backup: Copy prior file to $XDG_DATA_HOME/archctl/backups first
        Return: (success, message).
        """
        if backup and target.exists():
            ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            bkp = xdg_data_dir() / "backups" / f"{target.name}.{ts}.bak"
            try:
                shutil.copy2(target, bkp)
                self.logger.log("INFO", f"Backup: {target} -> {bkp}")
            except OSError as exc:
                self.logger.log("WARN", f"Backup failed: {exc}")

        if self.dry_run:
            return True, f"[dry-run] Saved {target}"

        if os.access(target if target.exists() else target.parent, os.W_OK):
            try:
                tmp = target.with_suffix(target.suffix + ".archctl.tmp")
                tmp.write_text(content, encoding="utf-8")
                os.replace(tmp, target)
                self.logger.log("OK", f"Wrote {target}")
                return True, f"Saved {target}"
            except OSError as exc:
                return False, f"Write failed: {exc}"

        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as tf:
            tf.write(content)
            tmp_path = tf.name
        try:
            rc, _, err = self.run(["install", "-Dm644", tmp_path, str(target)], need_root=True, timeout=30)
            return (True, f"Saved {target} (privileged)") if rc == 0 else (False, f"Write failed (rc={rc}): {err.strip()}")
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

# Backwards-compatible alias for the pre-refactor monolith name.
SysRunner = ArchctlPrivilegedCommandRunner

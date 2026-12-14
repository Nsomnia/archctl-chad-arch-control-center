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
from typing import List, Optional, Tuple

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
        if need_root and os.geteuid() != 0 and not self.priv_tool:
            msg = "No privilege escalation tool found (sudo/doas/pkexec); run as root or install one."
            self.logger.log("ERR", msg)
            return 126, "", msg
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

        Safety rules: a requested backup that cannot be made aborts the write
        (fail closed -- "probably fine" is how configs die), --dry-run touches
        nothing including the backup dir, target permissions are preserved,
        and the temp file is cleaned up on every failure path.
        """
        target = Path(target)

        if self.dry_run:
            bkp_note = f" (would back up to {xdg_data_dir() / 'backups'})" if backup and target.exists() else ""
            self.logger.log("INFO", f"[DRY-RUN] Would write {target}{bkp_note}")
            return True, f"[dry-run] Saved {target}"

        if backup and target.exists():
            # Microseconds: a safe-add batch writes several times per second,
            # and two backups sharing a name means one of them never existed.
            ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            bkp = xdg_data_dir() / "backups" / f"{target.name}.{ts}.bak"
            try:
                shutil.copy2(target, bkp)
                self.logger.log("INFO", f"Backup: {target} -> {bkp}")
            except OSError as exc:
                self.logger.log("ERR", f"Backup failed (refusing to overwrite): {exc}")
                return False, f"Backup failed; refusing to overwrite {target}: {exc}"

        # Fast path: we can write the directory ourselves (user-owned config,
        # or a sandboxed path in tests). Unique temp name in the same dir keeps
        # os.replace atomic and two archctl instances from sharing a tmp file.
        direct_error: Optional[OSError] = None
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".archctl.tmp", dir=str(target.parent))
            os.close(fd)
            tmp = Path(tmp_name)
            try:
                tmp.write_text(content, encoding="utf-8")
                if target.exists():
                    shutil.copymode(target, tmp)
                os.replace(tmp, target)
            finally:
                if tmp.exists():
                    tmp.unlink()
            self.logger.log("OK", f"Wrote {target}")
            return True, f"Saved {target}"
        except OSError as exc:
            direct_error = exc

        self.logger.log("INFO", f"Direct write failed ({direct_error}); trying privileged install.")
        mode = 0o644
        if target.exists():
            try:
                mode = target.stat().st_mode & 0o7777
            except OSError:
                pass
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as tf:
            tf.write(content)
            tmp_path = tf.name
        try:
            rc, _, err = self.run(["install", f"-Dm{mode:o}", tmp_path, str(target)], need_root=True, timeout=30)
            return (True, f"Saved {target} (privileged)") if rc == 0 else (False, f"Write failed (rc={rc}): {err.strip()}")
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    def remove_system_file(self, target: Path) -> bool:
        """Remove a file we own (rollback path), escalating only if needed."""
        target = Path(target)
        if self.dry_run:
            self.logger.log("INFO", f"[DRY-RUN] Would remove {target}")
            return True
        try:
            target.unlink()
            self.logger.log("OK", f"Removed {target}")
            return True
        except FileNotFoundError:
            return True
        except OSError:
            rc, _, err = self.run(["rm", "-f", str(target)], need_root=True, timeout=30)
            if rc != 0:
                self.logger.log("ERR", f"Remove failed ({target}): {err.strip()}")
            return rc == 0


# Backwards-compatible alias for the pre-refactor monolith name.
SysRunner = ArchctlPrivilegedCommandRunner

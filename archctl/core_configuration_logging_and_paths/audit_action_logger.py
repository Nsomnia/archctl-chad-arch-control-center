#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Append-only audit trail: in-memory ring buffer mirrored to an XDG log file."""

import datetime
import threading
from typing import List

from archctl.core_configuration_logging_and_paths.xdg_config_and_data_directory_paths import xdg_data_dir

class ArchctlAuditActionLogger:
    """
    class ArchctlAuditActionLogger - In-memory ring buffer + disk audit trail

    The in-memory buffer is capped at 500 lines for the TUI; the on-disk trail
    is rotated at startup once it grows past @max_kib (default 1 MiB) into
    numbered archives (archctl.log.1 = previous, .2 = older, ...), keeping at
    most @keep_archives of them. That bounds total disk use without silently
    deleting the audit trail -- something something anime backlog storage.
    """

    def __init__(self, max_kib: int = 1024, keep_archives: int = 2, rotate: bool = True) -> None:
        self.log_path = xdg_data_dir() / "archctl.log"
        self.max_bytes = max(1, int(max_kib)) * 1024
        self.keep_archives = max(0, int(keep_archives))
        self.entries: List[str] = []
        self.rotated_archive: str = ""
        # The TUI runs provisioning in a worker thread; log() is called from
        # both sides, so the buffer/file pair gets one small lock.
        self._lock = threading.Lock()
        if rotate:  # --dry-run passes False: no state changes, not even log rotation
            self._rotate_if_oversized()

    def _archive_path(self, index: int):
        return self.log_path.with_name(f"{self.log_path.name}.{index}")

    def _rotate_if_oversized(self) -> None:
        try:
            if self.log_path.stat().st_size <= self.max_bytes:
                return
        except OSError:
            return
        if self.keep_archives == 0:
            try:
                self.log_path.unlink()
            except OSError:
                return
            self.rotated_archive = "(deleted)"
            return
        oldest = self._archive_path(self.keep_archives)
        if oldest.exists():
            try:
                oldest.unlink()
            except OSError:
                pass
        for index in range(self.keep_archives - 1, 0, -1):
            src, dst = self._archive_path(index), self._archive_path(index + 1)
            if src.exists():
                try:
                    src.replace(dst)
                except OSError:
                    pass
        try:
            self.log_path.replace(self._archive_path(1))
            self.rotated_archive = str(self._archive_path(1))
        except OSError:
            return
        self.log("INFO", f"Audit log exceeded {self.max_bytes // 1024} KiB; rotated to {self.rotated_archive}.")

    def log(self, level: str, msg: str) -> None:
        """Append timestamped log record to buffer and XDG log file."""
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] [{level:<4}] {msg}"
        with self._lock:
            self.entries = (self.entries + [line])[-500:]
            try:
                with self.log_path.open("a", encoding="utf-8") as fh:
                    fh.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {line}\n")
            except OSError:
                pass

# Backwards-compatible alias for the pre-refactor monolith name.
ActionLogger = ArchctlAuditActionLogger

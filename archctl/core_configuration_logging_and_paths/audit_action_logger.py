#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Append-only audit trail: in-memory ring buffer mirrored to an XDG log file."""

import datetime
from typing import List

from archctl.core_configuration_logging_and_paths.xdg_config_and_data_directory_paths import xdg_data_dir

class ArchctlAuditActionLogger:
    """
    class ArchctlAuditActionLogger - In-memory ring buffer + disk audit trail
    """

    def __init__(self) -> None:
        self.log_path = xdg_data_dir() / "archctl.log"
        self.entries: List[str] = []

    def log(self, level: str, msg: str) -> None:
        """Append timestamped log record to buffer and XDG log file."""
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] [{level:<4}] {msg}"
        self.entries = (self.entries + [line])[-500:]
        try:
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {line}\n")
        except OSError:
            pass

# Backwards-compatible alias for the pre-refactor monolith name.
ActionLogger = ArchctlAuditActionLogger

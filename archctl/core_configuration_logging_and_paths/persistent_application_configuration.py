#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Persistent JSON-backed user settings (mirror probing, backups, keyservers)."""

import json
from dataclasses import asdict, dataclass, field
from typing import List

from archctl.core_configuration_logging_and_paths.application_constants import (
    DEFAULT_KEYSERVERS,
    DEFAULT_PACMAN_CONF,
)
from archctl.core_configuration_logging_and_paths.xdg_config_and_data_directory_paths import xdg_config_dir

@dataclass
class ArchctlPersistentApplicationConfiguration:
    """
    struct ArchctlPersistentApplicationConfiguration - Persistent user settings stored in XDG config
    @pacman_conf: Target pacman.conf path
    @mirror_timeout_sec: Per-mirror HTTP probe timeout
    @mirror_sample_kb: Payload cap in KiB during throughput probes
    @mirror_threads: Concurrent worker threads for mirror benchmarking
    @mirror_keep_top: Top N reachable mirrors uncommented on rewrite
    @https_only_mirrors: Skip insecure plain-HTTP mirrors during ranking
    @auto_backup: Snapshot /etc/pacman* files before overwriting
    @keyservers: Ordered HKPS keyservers for pacman-key --recv-keys
    """
    pacman_conf: str = str(DEFAULT_PACMAN_CONF)
    mirror_timeout_sec: float = 5.0
    mirror_sample_kb: int = 1024
    mirror_threads: int = 8
    mirror_keep_top: int = 10
    https_only_mirrors: bool = True
    auto_backup: bool = True
    keyservers: List[str] = field(default_factory=lambda: list(DEFAULT_KEYSERVERS))

    @classmethod
    def load(cls) -> "ArchctlPersistentApplicationConfiguration":
        """Load JSON config from XDG config dir, writing defaults if missing."""
        f = xdg_config_dir() / "config.json"
        if not f.exists():
            cfg = cls()
            cfg.save()
            return cfg
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        except Exception:
            return cls()

    def save(self) -> None:
        """Persist settings to $XDG_CONFIG_HOME/archctl/config.json."""
        (xdg_config_dir() / "config.json").write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

# Backwards-compatible alias for the pre-refactor monolith name.
AppConfig = ArchctlPersistentApplicationConfiguration

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""XDG Base Directory locations for archctl config, cache, logs and backups."""

import os
from pathlib import Path

from archctl.core_configuration_logging_and_paths.application_constants import APP_NAME

def xdg_config_dir() -> Path:
    """
    xdg_config_dir() - Resolve $XDG_CONFIG_HOME/archctl directory
    Return: Created Path for persistent user settings.
    """
    p = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def xdg_data_dir() -> Path:
    """
    xdg_data_dir() - Resolve $XDG_DATA_HOME/archctl directory
    Return: Created Path for wiki cache, logs, and config backups.
    """
    p = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME
    (p / "backups").mkdir(parents=True, exist_ok=True)
    return p

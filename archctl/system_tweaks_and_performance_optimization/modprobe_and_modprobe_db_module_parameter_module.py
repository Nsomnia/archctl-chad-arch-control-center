# SPDX-License-Identifier: GPL-2.0-only
"""Planned module: /etc/modprobe.d options/blacklist and modprobe-db."""

from __future__ import annotations

from archctl.system_tweaks_and_performance_optimization.system_tweak_module_definition import (
    SystemTweakModuleDefinition,
)


def build_modprobe_and_modprobe_db_module_parameter_module_definition() -> SystemTweakModuleDefinition:
    """Metadata for modprobe.d + modprobe-db module-parameter management."""
    return SystemTweakModuleDefinition(
        slug="modprobe",
        display_name="Modprobe module parameters",
        short_description="Manage /etc/modprobe.d/*.conf options/blacklist lines and modprobe-db's parameter database.",
        target_files_and_tools=(
            "/etc/modprobe.d/*.conf (`options`, `blacklist`, `install` lines)",
            "modprobe-db database (records module parameters across reboots)",
            "`depmod` after changes; `modinfo <module>` for parameter discovery",
        ),
        humour_note="Blacklisting a module is just breaking up over IPC: it's not you, it's the firmware.",
    )

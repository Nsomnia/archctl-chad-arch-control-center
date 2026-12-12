# SPDX-License-Identifier: GPL-2.0-only
"""Planned module: /etc/sysctl.d/*.conf kernel-parameter tweaking."""

from __future__ import annotations

from archctl.system_tweaks_and_performance_optimization.system_tweak_module_definition import (
    SystemTweakModuleDefinition,
)


def build_sysctl_kernel_parameter_tweak_module_definition() -> SystemTweakModuleDefinition:
    """Metadata for the future sysctl module (`sysctl -a`, sysctl.d drop-ins)."""
    return SystemTweakModuleDefinition(
        slug="sysctl",
        display_name="Sysctl kernel parameters",
        short_description="View and tune persistent /etc/sysctl.d/*.conf values (vm.*, net.*, kernel.*).",
        target_files_and_tools=(
            "/etc/sysctl.d/*.conf (persistent values)",
            "/proc/sys/* (live values, read via `sysctl -n <key>`)",
            "`sysctl --system` reload / `sysctl -p <file>` validation",
        ),
        humour_note="vm.swappiness: lower is smugger, but your RAM is the real judge.",
    )

# SPDX-License-Identifier: GPL-2.0-only
"""Planned module: makepkg.conf compilation tuning for the current CPU."""

from __future__ import annotations

from archctl.system_tweaks_and_performance_optimization.system_tweak_module_definition import (
    SystemTweakModuleDefinition,
)


def build_makepkg_conf_compilation_tuning_module_definition() -> SystemTweakModuleDefinition:
    """Metadata for the future makepkg.conf module; CPU level comes from probes."""
    return SystemTweakModuleDefinition(
        slug="makepkg-conf",
        display_name="makepkg.conf compilation tuning",
        short_description="Tune CFLAGS/CXXFLAGS/LDFLAGS, MAKEFLAGS and debug/strip options for this CPU (x86-64-vN probe already exists).",
        target_files_and_tools=(
            "/etc/makepkg.conf (system-wide build flags)",
            "per-user makepkg.conf under the XDG config directory",
            "`makepkg --printsrcinfo` / a test build for validation",
        ),
        humour_note="-march=native: fast on your machine, a cry for help on everyone else's. Choose wisely.",
    )

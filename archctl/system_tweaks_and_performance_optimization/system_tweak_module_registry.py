# SPDX-License-Identifier: GPL-2.0-only
"""Registry of planned system-tweak modules, in menu order.

This is the single source of truth the TUI main menu, the
`archctl tweaks list` CLI command and the tests all read from. Adding a
tweak area = writing one builder module + one line here. "Planned" means
registered and documented but writing nothing -- again: confident lies
about `/etc` are how weekends die.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from archctl.system_tweaks_and_performance_optimization.bootloader_grub_and_limine_configuration_module import (
    build_bootloader_grub_and_limine_configuration_module_definition,
)
from archctl.system_tweaks_and_performance_optimization.gpu_driver_clock_and_power_configuration_module import (
    build_gpu_driver_clock_and_power_configuration_module_definition,
)
from archctl.system_tweaks_and_performance_optimization.kernel_command_line_boot_parameter_tweak_module import (
    build_kernel_command_line_boot_parameter_tweak_module_definition,
)
from archctl.system_tweaks_and_performance_optimization.makepkg_conf_compilation_tuning_module import (
    build_makepkg_conf_compilation_tuning_module_definition,
)
from archctl.system_tweaks_and_performance_optimization.modprobe_and_modprobe_db_module_parameter_module import (
    build_modprobe_and_modprobe_db_module_parameter_module_definition,
)
from archctl.system_tweaks_and_performance_optimization.sysctl_kernel_parameter_tweak_module import (
    build_sysctl_kernel_parameter_tweak_module_definition,
)
from archctl.system_tweaks_and_performance_optimization.system_tweak_module_definition import (
    SystemTweakModuleDefinition,
)

PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS: Tuple[SystemTweakModuleDefinition, ...] = (
    build_sysctl_kernel_parameter_tweak_module_definition(),
    build_makepkg_conf_compilation_tuning_module_definition(),
    build_kernel_command_line_boot_parameter_tweak_module_definition(),
    build_modprobe_and_modprobe_db_module_parameter_module_definition(),
    build_gpu_driver_clock_and_power_configuration_module_definition(),
    build_bootloader_grub_and_limine_configuration_module_definition(),
)


def get_system_tweak_module_definition_by_slug(slug: str) -> Optional[SystemTweakModuleDefinition]:
    """Return the registered module for `slug` (case-insensitive), or None."""
    wanted = slug.strip().lower()
    return next((m for m in PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS if m.slug == wanted), None)


def format_system_tweak_module_registry_for_human_readers() -> str:
    """Render the registry as plain text for `archctl tweaks list` and docs."""
    lines: List[str] = [
        "System tweak modules (registered roadmap -- none of these write to the system yet):",
        "",
    ]
    for m in PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS:
        lines.append(f"  {m.slug:<22} {m.display_name}")
        lines.append(f"  {'':<22} [{m.status_label()}]")
        lines.append(f"  {'':<22} {m.short_description}")
        for target in m.target_files_and_tools:
            lines.append(f"  {'':<22} - {target}")
        if m.humour_note:
            lines.append(f"  {'':<22} ({m.humour_note})")
        lines.append("")
    lines.append("Safety rules every future writer must obey: docs/system-tweaks-and-performance-roadmap.md")
    return "\n".join(lines).rstrip() + "\n"

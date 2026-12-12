# SPDX-License-Identifier: GPL-2.0-only
"""Planned module: kernel command-line parameters, owned by the bootloader."""

from __future__ import annotations

from archctl.system_tweaks_and_performance_optimization.system_tweak_module_definition import (
    SystemTweakModuleDefinition,
)


def build_kernel_command_line_boot_parameter_tweak_module_definition() -> SystemTweakModuleDefinition:
    """Metadata for kernel cmdline editing; the bootloader module owns the files."""
    return SystemTweakModuleDefinition(
        slug="kernel-command-line",
        display_name="Kernel command-line parameters",
        short_description="Inspect and edit kernel parameters (`quiet`, mitigations=, module params) through whichever bootloader is in charge.",
        target_files_and_tools=(
            "the kernel command line owned by the bootloader module (GRUB or Limine)",
            "/proc/cmdline (what the running kernel actually booted with)",
        ),
        humour_note="Adding `mitigations=off` is a personality trait some of us measure in benchmarks.",
    )

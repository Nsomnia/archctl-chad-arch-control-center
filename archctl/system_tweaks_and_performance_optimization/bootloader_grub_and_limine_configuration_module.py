# SPDX-License-Identifier: GPL-2.0-only
"""Planned module: bootloader configuration -- GRUB and Limine detection/editing.

The user's preferred bootloader is Limine, but a control centre that only
speaks Limine abandons everyone who booted in with GRUB. This module will
detect which bootloader actually owns the ESP/boot partition, edit only that
bootloader's *source* config, regenerate its output with its own tool, and
leave generated files (looking at you, grub.cfg) strictly alone.
"""

from __future__ import annotations

from archctl.system_tweaks_and_performance_optimization.system_tweak_module_definition import (
    SystemTweakModuleDefinition,
)


def build_bootloader_grub_and_limine_configuration_module_definition() -> SystemTweakModuleDefinition:
    """Metadata for the future GRUB/Limine bootloader configuration module."""
    return SystemTweakModuleDefinition(
        slug="bootloader",
        display_name="Bootloader configuration (GRUB / Limine)",
        short_description="Detect GRUB vs Limine and edit only the owning source config, then regenerate with the proper tool.",
        target_files_and_tools=(
            "GRUB: /etc/default/grub -> `grub-mkconfig -o /boot/grub/grub.cfg` (never hand-edit grub.cfg)",
            "Limine: limine.conf on the EFI system partition for this install",
            "kernel command-line parameters are edited through this module (see kernel-command-line)",
        ),
        humour_note="Limine fans and GRUB fans in one TUI: a community-service project in itself.",
    )

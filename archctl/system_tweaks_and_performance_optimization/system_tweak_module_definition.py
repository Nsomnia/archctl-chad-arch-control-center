# SPDX-License-Identifier: GPL-2.0-only
"""The immutable metadata record describing one planned system-tweak module.

A definition says *what a tweak module will own* and *what safety rules it
must obey before it is allowed to write anything*. It deliberately contains
no write logic: claiming to tweak a system you cannot yet tweak safely is
how you end up with a very confident, very broken `/etc`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

# A tweak module in this state is registered, documented and visible in the
# TUI/CLI (`archctl tweaks list`) — but it has no code path that writes to
# the system. The day a module gains a writer, it must first gain tests,
# backups and a diff preview; see docs/system-tweaks-and-performance-roadmap.md.
SYSTEM_TWEAK_STATUS_PLANNED_NOT_YET_IMPLEMENTED = "planned-not-yet-implemented"
# Earned, not declared: read path + diff preview + backup + owning-tool
# validation + dry-run + tests all landed in the same change.
SYSTEM_TWEAK_STATUS_IMPLEMENTED = "implemented"

# Innate safety rules every future tweak writer must honour. Restating them
# here means a new module starts from "paranoid" instead of "hopeful".
DEFAULT_SYSTEM_TWEAK_SAFETY_REQUIREMENTS: Tuple[str, ...] = (
    "Read and display the current value before offering to change it.",
    "Show a unified-diff style preview of exactly what would be written.",
    "Back up every system file before overwriting it (see xdg_data_dir()/backups).",
    "Validate the written file with the owning tool where one exists (e.g. sysctl -p, grub-mkconfig).",
    "Never edit a generated file directly when a generator owns it (GRUB/Limine configs included).",
    "Support --dry-run: simulate the write and print it, touching nothing.",
)


@dataclass(frozen=True)
class SystemTweakModuleDefinition:
    """
    struct SystemTweakModuleDefinition - Metadata for one system-tweak module.

    @slug: Stable machine-readable identifier used by CLI/TUI/tests
    @display_name: Human-readable name shown in menus
    @short_description: One line on what the module will control
    @target_files_and_tools: System files/tools the module will eventually own
    @implementation_status: SYSTEM_TWEAK_STATUS_* constant; be honest here
    @safety_requirements: Rules the implementation must satisfy before writing
    @humour_note: Light relief, because `rm` jokes write themselves
    """

    slug: str
    display_name: str
    short_description: str
    target_files_and_tools: Tuple[str, ...]
    implementation_status: str = SYSTEM_TWEAK_STATUS_PLANNED_NOT_YET_IMPLEMENTED
    safety_requirements: Tuple[str, ...] = DEFAULT_SYSTEM_TWEAK_SAFETY_REQUIREMENTS
    humour_note: str = ""

    def status_label(self) -> str:
        """Return a short, honest status label for menus and listings."""
        if self.implementation_status == SYSTEM_TWEAK_STATUS_PLANNED_NOT_YET_IMPLEMENTED:
            return "PLANNED (read-only roadmap entry; writes nothing)"
        if self.implementation_status == SYSTEM_TWEAK_STATUS_IMPLEMENTED:
            return "IMPLEMENTED (read + diff preview + validated writes)"
        return self.implementation_status.upper()

# SPDX-License-Identifier: GPL-2.0-only
"""Planned module: GPU driver/clock/power configuration, per-vendor.

There is no such thing as a vendor-neutral GPU tweak: NVIDIA, AMD and Intel
each answer to a different config file, ioctl and prayer circle. This module
will therefore grow per-vendor submodules (proprietary NVIDIA, amdgpu, early
KMS/Intel) instead of one pretend-universal "GPU settings" write path.
"""

from __future__ import annotations

from archctl.system_tweaks_and_performance_optimization.system_tweak_module_definition import (
    SystemTweakModuleDefinition,
)


def build_gpu_driver_clock_and_power_configuration_module_definition() -> SystemTweakModuleDefinition:
    """Metadata for the future multi-vendor GPU configuration module."""
    return SystemTweakModuleDefinition(
        slug="gpu",
        display_name="GPU driver, clock & power settings",
        short_description="Per-vendor GPU config: driver options, power/clock profiles and display-server snippets.",
        target_files_and_tools=(
            "vendor driver config under /etc/modprobe.d/ and /etc/X11/xorg.conf.d/ (where applicable)",
            "vendor tools such as `nvidia-smi` query output (read-only probing first)",
            "per-vendor submodules to be added as hardware allows(); no cross-vendor writes",
        ),
        humour_note="Your GPU fans, doing their best impression of a hairdryer since 20 minutes ago.",
    )

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Host probes: CPU flags -> x86-64-vN level, and uname machine string."""

import os
from pathlib import Path
from typing import Iterable


def x86_64_level_from_cpu_flag_set(flags: Iterable[str]) -> str:
    """
    x86_64_level_from_cpu_flag_set() - Pure mapping from a CPU flag set to vN.

    Split out of detect_x86_64_level() so the v2/v3/v4 ladder is unit-testable
    without anyone's actual CPU having to volunteer as a test fixture.
    Return: 'v4', 'v3', 'v2', or 'v1'.
    """
    have = set(flags)
    v2 = {"cx16", "lahf_lm", "popcnt", "sse4_1", "sse4_2", "ssse3"}
    v3 = v2 | {"avx", "avx2", "bmi1", "bmi2", "f16c", "fma", "abm", "movbe", "xsave"}
    v4 = v3 | {"avx512f", "avx512bw", "avx512cd", "avx512dq", "avx512vl"}
    return "v4" if v4 <= have else ("v3" if v3 <= have else ("v2" if v2 <= have else "v1"))


def detect_x86_64_level() -> str:
    """
    detect_x86_64_level() - Probe /proc/cpuinfo flags for x86-64-vN level
    Return: 'v4', 'v3', 'v2', or 'v1'.
    """
    flags = set()
    try:
        for ln in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.startswith("flags"):
                flags.update(ln.split(":", 1)[1].split())
                break
    except OSError:
        return "v3"
    return x86_64_level_from_cpu_flag_set(flags)


def detect_host_arch() -> str:
    """Return host machine architecture for pacman $arch substitution."""
    return os.uname().machine

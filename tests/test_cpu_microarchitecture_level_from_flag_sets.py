# SPDX-License-Identifier: GPL-2.0-only
"""x86-64-vN ladder: pure flag-set mapping, no actual CPU archaeology required."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.system_probes_and_privileged_execution.cpu_microarchitecture_and_host_architecture_probes import (
    detect_x86_64_level,
    x86_64_level_from_cpu_flag_set,
)

V2 = {"cx16", "lahf_lm", "popcnt", "sse4_1", "sse4_2", "ssse3"}
V3 = V2 | {"avx", "avx2", "bmi1", "bmi2", "f16c", "fma", "abm", "movbe", "xsave"}
V4 = V3 | {"avx512f", "avx512bw", "avx512cd", "avx512dq", "avx512vl"}


class CpuMicroarchitectureLevelFromFlagSets(unittest.TestCase):
    def test_empty_flags_are_v1(self):
        # A toaster with a bootloader. We support you, toaster.
        self.assertEqual(x86_64_level_from_cpu_flag_set(set()), "v1")

    def test_v2_baseline(self):
        self.assertEqual(x86_64_level_from_cpu_flag_set(V2), "v2")

    def test_v3_requires_full_v3_set(self):
        self.assertEqual(x86_64_level_from_cpu_flag_set(V3), "v3")
        self.assertEqual(x86_64_level_from_cpu_flag_set(V3 - {"avx2"}), "v2")

    def test_v4_requires_full_v4_set(self):
        self.assertEqual(x86_64_level_from_cpu_flag_set(V4), "v4")
        self.assertEqual(x86_64_level_from_cpu_flag_set(V4 - {"avx512vl"}), "v3")

    def test_extra_unknown_flags_do_not_change_level(self):
        self.assertEqual(x86_64_level_from_cpu_flag_set(V3 | {"hypervisor", "lahf_lm"}), "v3")

    def test_host_probe_returns_a_known_level(self):
        self.assertIn(detect_x86_64_level(), {"v1", "v2", "v3", "v4"})


if __name__ == "__main__":
    unittest.main()

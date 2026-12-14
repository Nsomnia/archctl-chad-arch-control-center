# SPDX-License-Identifier: GPL-2.0-only
"""System-tweak registry: registered, honest, and writing absolutely nothing."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.system_tweaks_and_performance_optimization import (
    PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS,
    SYSTEM_TWEAK_STATUS_IMPLEMENTED,
    SYSTEM_TWEAK_STATUS_PLANNED_NOT_YET_IMPLEMENTED,
    format_system_tweak_module_registry_for_human_readers,
    get_system_tweak_module_definition_by_slug,
)

EXPECTED_SLUGS = {"sysctl", "makepkg-conf", "kernel-command-line", "modprobe", "gpu", "bootloader"}


class SystemTweakModuleRegistry(unittest.TestCase):
    def test_all_planned_modules_registered(self):
        self.assertEqual({m.slug for m in PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS}, EXPECTED_SLUGS)

    def test_slugs_are_unique(self):
        slugs = [m.slug for m in PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS]
        self.assertEqual(len(slugs), len(set(slugs)))

    def test_module_statuses_are_honest(self):
        # The day a module starts writing to the system, this test must be
        # updated in the same commit as the writer + its tests. No sneaking.
        by_slug = {m.slug: m for m in PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS}
        self.assertEqual(by_slug["sysctl"].implementation_status, SYSTEM_TWEAK_STATUS_IMPLEMENTED)
        self.assertIn("IMPLEMENTED", by_slug["sysctl"].status_label())
        for m in PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS:
            if m.slug == "sysctl":
                continue
            self.assertEqual(m.implementation_status, SYSTEM_TWEAK_STATUS_PLANNED_NOT_YET_IMPLEMENTED, m.slug)
            self.assertIn("PLANNED", m.status_label())

    def test_every_module_declares_safety_requirements(self):
        for m in PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS:
            self.assertTrue(m.safety_requirements, m.slug)
            self.assertTrue(any("Back up" in s for s in m.safety_requirements), m.slug)
            self.assertTrue(m.target_files_and_tools, m.slug)

    def test_lookup_by_slug_case_insensitive_and_unknown_is_none(self):
        self.assertEqual(get_system_tweak_module_definition_by_slug("BootLoader").slug, "bootloader")
        self.assertEqual(get_system_tweak_module_definition_by_slug(" makepkg-conf ").slug, "makepkg-conf")
        self.assertIsNone(get_system_tweak_module_definition_by_slug("rm-rf-everything"))

    def test_bootloader_module_covers_grub_and_limine(self):
        m = get_system_tweak_module_definition_by_slug("bootloader")
        joined = " ".join(m.target_files_and_tools).lower()
        self.assertIn("grub", joined)
        self.assertIn("limine", joined)
        self.assertIn("grub-mkconfig", joined)

    def test_human_readable_listing_mentions_every_slug(self):
        text = format_system_tweak_module_registry_for_human_readers()
        for slug in EXPECTED_SLUGS:
            self.assertIn(slug, text)


if __name__ == "__main__":
    unittest.main()

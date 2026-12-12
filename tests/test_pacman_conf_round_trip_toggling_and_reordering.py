# SPDX-License-Identifier: GPL-2.0-only
"""PacmanConfigurationDocument behaviour: round-trip, toggling, moving, converting."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.pacman_repository_management.pacman_conf_document_parser_model_and_serializer import (
    parse_pacman_conf,
)

SAMPLE = """\
#
# /etc/pacman.conf
#
[options]
Color
Architecture = auto

#[core-testing]
#Include = /etc/pacman.d/mirrorlist

[core]
Include = /etc/pacman.d/mirrorlist

#[extra-testing]
#Include = /etc/pacman.d/mirrorlist

[extra]
Server = https://mirror.example.com/extra/$arch
Server = https://mirror2.example.com/extra/$arch
SigLevel = Required DatabaseOptional
"""


class PacmanConfRoundTripTogglingAndReordering(unittest.TestCase):
    def setUp(self):
        self.conf = parse_pacman_conf(SAMPLE)

    def test_parse_enumerates_repos_in_file_order_with_states(self):
        self.assertEqual(
            [(r.name, r.enabled) for r in self.conf.repos],
            [("core-testing", False), ("core", True), ("extra-testing", False), ("extra", True)],
        )

    def test_round_trip_is_byte_for_byte(self):
        self.assertEqual(self.conf.serialize(), SAMPLE)

    def test_servers_and_includes_extracted(self):
        self.assertEqual(self.conf.get_repo("extra").servers(),
                         ["https://mirror.example.com/extra/$arch", "https://mirror2.example.com/extra/$arch"])
        self.assertEqual(self.conf.get_repo("core").includes(), ["/etc/pacman.d/mirrorlist"])
        self.assertEqual(self.conf.get_repo("core-testing").includes(), ["/etc/pacman.d/mirrorlist"])

    def test_get_repo_is_case_insensitive_and_missing_returns_none(self):
        self.assertIs(self.conf.get_repo("CORE"), self.conf.get_repo("core"))
        self.assertIsNone(self.conf.get_repo("does-not-exist"))

    def test_disable_then_enable_preserves_directive_text(self):
        extra = self.conf.get_repo("extra")
        extra.set_enabled(False, reason="test")
        self.assertFalse(extra.enabled)
        disabled = self.conf.serialize()
        self.assertIn("#[extra]", disabled)
        self.assertIn("#Server = https://mirror.example.com/extra/$arch", disabled)
        self.assertIn("# [archctl] Auto-disabled: test", disabled)
        extra.set_enabled(True)
        self.assertTrue(extra.enabled)
        # NOTE: set_enabled strips one leading '#' per line; our disabled lines
        # were '#'+original, so enabling restores the original text exactly.
        self.assertIn("Server = https://mirror.example.com/extra/$arch", self.conf.serialize())
        self.assertNotIn("Auto-disabled: test", self.conf.serialize())

    def test_enable_disabled_repo_uncomments_header_and_directives(self):
        self.conf.get_repo("core-testing").set_enabled(True)
        out = self.conf.serialize()
        self.assertIn("\n[core-testing]\n", out)
        self.assertIn("\nInclude = /etc/pacman.d/mirrorlist\n\n[core]", out)

    def test_move_repo_shifts_priority_and_serializes_in_new_order(self):
        idx = [r.name for r in self.conf.repos].index("extra")
        new_idx = self.conf.move_repo(idx, -1)
        self.assertEqual(new_idx, idx - 1)
        self.assertEqual([r.name for r in self.conf.repos],
                         ["core-testing", "core", "extra", "extra-testing"])
        out = self.conf.serialize()
        self.assertLess(out.index("[extra]"), out.index("#[extra-testing]"))

    def test_move_repo_at_boundary_is_a_noop(self):
        self.assertEqual(self.conf.move_repo(0, -1), 0)
        self.assertEqual(self.conf.repos[0].name, "core-testing")

    def test_replace_servers_with_include_swaps_first_and_drops_rest(self):
        extra = self.conf.get_repo("extra")
        changed = extra.replace_servers_with_include("/etc/pacman.d/extra-mirrorlist")
        self.assertTrue(changed)
        self.assertEqual(extra.includes(), ["/etc/pacman.d/extra-mirrorlist"])
        self.assertEqual(extra.servers(), [])
        # SigLevel survives the surgery.
        self.assertIn("SigLevel", " ".join(extra.lines))


if __name__ == "__main__":
    unittest.main()

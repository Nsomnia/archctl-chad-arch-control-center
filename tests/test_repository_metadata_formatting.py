# SPDX-License-Identifier: GPL-2.0-only
"""The standard Name/Desc/KeyID header: rendering, replacement and drift scans."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.pacman_repository_management.pacman_conf_document_parser_model_and_serializer import (
    parse_pacman_conf,
)
from archctl.pacman_repository_management.pacman_conf_repository_stanza import (
    PacmanRepositoryStanza,
    canonical_repository_metadata_comment_lines,
)


class RepositoryMetadataFormatting(unittest.TestCase):
    def test_canonical_header_aligns_colons(self):
        self.assertEqual(
            canonical_repository_metadata_comment_lines("ArchZFS", "zfs support", "ABC123"),
            ["#  Name: ArchZFS", "#  Desc: zfs support", "# KeyID: ABC123"],
        )

    def test_set_metadata_replaces_stale_block_after_prose(self):
        stanza = PacmanRepositoryStanza(
            "archzfs", True,
            ["[archzfs]", "Server = https://example.invalid/$arch"],
            ["# prose", "#  Name: old-name", "# KeyID: OLD"],
        )
        stanza.set_metadata(name="archzfs", description="zfs support", key_ids="NEW")
        self.assertEqual(stanza.leading_comments, [
            "# prose", "#  Name: archzfs", "#  Desc: zfs support", "# KeyID: NEW",
        ])
        self.assertEqual(stanza.metadata(), {"Name": "archzfs", "Desc": "zfs support", "KeyID": "NEW"})

    def test_canonical_stanza_has_no_formatting_problems(self):
        stanza = PacmanRepositoryStanza(
            "core", True, ["[core]", "Include = /etc/pacman.d/mirrorlist"],
            canonical_repository_metadata_comment_lines("core"),
        )
        self.assertEqual(stanza.formatting_problems(), [])

    def test_stale_name_and_spacing_are_reported_and_fixed(self):
        stanza = PacmanRepositoryStanza(
            "core", True, ["[core]", "Include   =   /etc/pacman.d/mirrorlist  "],
            ["#  Name: wrong"],
        )
        problems = stanza.formatting_problems()
        self.assertTrue(any("Name metadata" in p for p in problems))
        self.assertTrue(any("spacing" in p for p in problems))
        leading, lines = stanza.render_normalized()
        self.assertIn("#  Name: core", leading)
        self.assertEqual(lines, ["[core]", "Include = /etc/pacman.d/mirrorlist"])

    def test_disabled_stanza_keeps_one_comment_marker_when_normalising(self):
        stanza = PacmanRepositoryStanza(
            "extra-testing", False, ["#[extra-testing]", "#Include= /etc/pacman.d/mirrorlist  "],
            canonical_repository_metadata_comment_lines("extra-testing"),
        )
        stanza.normalize_directive_spacing()
        self.assertEqual(stanza.lines, ["#[extra-testing]", "#Include = /etc/pacman.d/mirrorlist"])
        self.assertEqual(stanza.includes(), ["/etc/pacman.d/mirrorlist"])

    def test_document_scan_apply_and_idempotence(self):
        conf = parse_pacman_conf(
            "[options]\nColor\n\n[core]\nInclude=/etc/pacman.d/mirrorlist\n\n#[extra]\n#Server= https://example.invalid/$arch\n"
        )
        proposals = conf.scan_repository_formatting_drift()
        self.assertEqual([p.repository_name for p in proposals], ["core", "extra"])
        self.assertEqual(conf.apply_repository_formatting_proposals(proposals), 2)
        text = conf.serialize()
        self.assertIn("#  Name: core", text)
        self.assertIn("#  Name: extra", text)
        self.assertIn("Include = /etc/pacman.d/mirrorlist", text)
        self.assertIn("#Server = https://example.invalid/$arch", text)
        self.assertEqual(conf.scan_repository_formatting_drift(), [])

    def test_wiki_description_and_key_ids_fill_missing_metadata(self):
        conf = parse_pacman_conf("[zig]\nServer = https://example.invalid/$arch\n")
        proposals = conf.scan_repository_formatting_drift(
            known_descriptions={"zig": "A language pretending to be a package manager"},
            known_key_ids={"zig": ["ABC123"]},
        )
        self.assertIn("#  Desc: A language pretending to be a package manager", proposals[0].proposed_block)
        self.assertIn("# KeyID: ABC123", proposals[0].proposed_block)


if __name__ == "__main__":
    unittest.main()

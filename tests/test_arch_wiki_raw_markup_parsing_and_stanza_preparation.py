# SPDX-License-Identifier: GPL-2.0-only
"""Arch Wiki raw-markup parsing + stanza preparation (offline fixtures)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.pacman_repository_management.arch_wiki_unofficial_repository_scraper_and_cache import (
    parse_wiki_raw,
    strip_wiki_markup,
)
from archctl.pacman_repository_management.unofficial_repository_key_mirrorlist_provisioning_and_safe_syncer import (
    prepare_stanza_text,
)

RAW = """\
== Signed ==
=== example-repo ===
* '''Maintainer''': Example Person
* '''Description''': An example repository for tests.
* '''URL''': https://example.com
* '''Key-ID''': 0123456789ABCDEF0123456789ABCDEF01234567
{{bc|<nowiki>[example-repo]
Server = https://example.com/$repo/$arch</nowiki>}}

== Unsigned ==
=== unsigned-repo ===
* '''Description''': Needs no signature, bless its heart.
{{bc|<nowiki>[unsigned-repo]
Server = https://unsigned.example/$arch</nowiki>}}
"""


class ArchWikiRawMarkupParsingAndStanzaPreparation(unittest.TestCase):
    def test_parse_signed_and_unsigned_sections(self):
        repos = {r.name: r for r in parse_wiki_raw(RAW)}
        self.assertEqual(set(repos), {"example-repo", "unsigned-repo"})
        self.assertTrue(repos["example-repo"].signed)
        self.assertFalse(repos["unsigned-repo"].signed)

    def test_stanzas_and_conf_block_extracted(self):
        repos = {r.name: r for r in parse_wiki_raw(RAW)}
        self.assertEqual(repos["example-repo"].stanzas, ["example-repo"])
        self.assertIn("Server = https://example.com/$repo/$arch", repos["example-repo"].conf_block)

    def test_fingerprint_key_id_extracted(self):
        repos = {r.name: r for r in parse_wiki_raw(RAW)}
        self.assertIn("0123456789ABCDEF0123456789ABCDEF01234567", repos["example-repo"].key_ids)

    def test_prepare_stanza_injects_siglevel_for_unsigned_only(self):
        repos = {r.name: r for r in parse_wiki_raw(RAW)}
        unsigned_text = prepare_stanza_text(repos["unsigned-repo"])
        self.assertIn("SigLevel = PackageOptional", unsigned_text)
        signed_text = prepare_stanza_text(repos["example-repo"])
        self.assertNotIn("PackageOptional", signed_text)

    def test_strip_wiki_markup_cleans_templates_and_bold(self):
        messy = "A {{Pkg|coolpkg}} with '''bold''' and [[Some Page|a link]]"
        cleaned = strip_wiki_markup(messy)
        self.assertIn("coolpkg", cleaned)
        self.assertIn("bold", cleaned)
        self.assertIn("a link", cleaned)
        self.assertNotIn("'''", cleaned)
        self.assertNotIn("[[", cleaned)


if __name__ == "__main__":
    unittest.main()

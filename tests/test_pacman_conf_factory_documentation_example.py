# SPDX-License-Identifier: GPL-2.0-only
"""Regression tests: the stock pacman.conf documentation example is not a repo.

Factory text (all Arch installs, basically since forever):

    # Repository entries are of the format:
    #       [repo-name]
    #       Server = ServerName
    #       Include = IncludePath

Linus would call listing that as a repository 'a bug'. We call it a test.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.pacman_repository_management.pacman_conf_document_parser_model_and_serializer import (
    parse_pacman_conf,
)

FACTORY_EXAMPLE = """\
# Repository entries are of the format:
#       [repo-name]
#       Server = ServerName
#       Include = IncludePath
#
# The header [repo-name] is crucial - it must be present and
# uncommented to enable the repo.
#
"""


def repo_names(text):
    return [r.name for r in parse_pacman_conf(text).repos]


class FactoryDocumentationExampleIsNotARepository(unittest.TestCase):
    def test_factory_example_in_options_is_not_a_repo(self):
        text = "[options]\nColor\n\n" + FACTORY_EXAMPLE + "\n[core]\nInclude = /etc/pacman.d/mirrorlist\n\n#[extra-testing]\n#Include = /etc/pacman.d/mirrorlist\n"
        self.assertEqual(repo_names(text), ["core", "extra-testing"])

    def test_factory_example_lines_survive_round_trip_verbatim(self):
        text = "[options]\nColor\n\n" + FACTORY_EXAMPLE + "\n[core]\nInclude = /etc/pacman.d/mirrorlist\n"
        conf = parse_pacman_conf(text)
        self.assertEqual(conf.serialize(), text)
        self.assertIn("#       [repo-name]", conf.serialize())
        self.assertIsNone(conf.get_repo("repo-name"))

    def test_factory_example_at_eof_is_not_a_repo(self):
        text = "[core]\nInclude = /etc/pacman.d/mirrorlist\n\n" + FACTORY_EXAMPLE
        conf = parse_pacman_conf(text)
        self.assertEqual([r.name for r in conf.repos], ["core"])
        self.assertEqual(conf.serialize(), text)

    def test_factory_example_after_disabled_repo_closes_it_cleanly(self):
        text = ("#[foo]\n#Server = https://example.com/foo/$arch\n\n" + FACTORY_EXAMPLE
                + "\n[bar]\nServer = https://example.com/bar/$arch\n")
        conf = parse_pacman_conf(text)
        self.assertEqual([r.name for r in conf.repos], ["foo", "bar"])
        self.assertEqual(conf.serialize(), text)

    def test_placeholder_values_under_another_name_are_not_a_repo(self):
        text = "# [example]\n#Server = ServerName\n#Include = IncludePath\n\n[core]\nInclude = /etc/pacman.d/mirrorlist\n"
        self.assertEqual(repo_names(text), ["core"])
        self.assertEqual(parse_pacman_conf(text).serialize(), text)

    def test_tab_indented_factory_example_is_not_a_repo(self):
        text = "#\t[repo-name]\n#\tServer = ServerName\n#\tInclude = IncludePath\n[core]\nInclude = /etc/pacman.d/mirrorlist\n"
        self.assertEqual(repo_names(text), ["core"])

    def test_toggling_real_repo_does_not_uncomment_factory_prose(self):
        text = "[options]\nColor\n\n" + FACTORY_EXAMPLE + "\n#[core-testing]\n#Include = /etc/pacman.d/mirrorlist\n"
        conf = parse_pacman_conf(text)
        conf.get_repo("core-testing").set_enabled(True)
        out = conf.serialize()
        self.assertIn("\n[core-testing]\n", out)
        self.assertIn("#       [repo-name]", out)
        self.assertNotIn("\n[repo-name]", out)

    def test_add_stanza_block_skips_factory_example(self):
        conf = parse_pacman_conf("[options]\nColor\n")
        added = conf.add_stanza_block(FACTORY_EXAMPLE + "[core]\nInclude = /etc/pacman.d/mirrorlist\n")
        self.assertEqual([r.name for r in added], ["core"])

    @unittest.skipUnless(Path("/etc/pacman.conf").exists(), "needs a real /etc/pacman.conf")
    def test_stock_system_pacman_conf_round_trips_without_repo_name(self):
        text = Path("/etc/pacman.conf").read_text(encoding="utf-8", errors="replace")
        conf = parse_pacman_conf(text)
        self.assertNotIn("repo-name", conf.repo_names())
        self.assertEqual(conf.serialize(), text)


if __name__ == "__main__":
    unittest.main()

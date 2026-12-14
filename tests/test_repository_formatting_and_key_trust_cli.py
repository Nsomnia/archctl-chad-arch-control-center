# SPDX-License-Identifier: GPL-2.0-only
"""CLI: standard repo formatting (normalize) and PGP key trust, plus usage errors."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.cli_command_line_interface.command_line_argument_parser_and_program_entrypoint import main

SAMPLE_CONF = """\
[options]
Color

#[extra-testing]
#Include = /etc/pacman.d/mirrorlist

[core]
Include = /etc/pacman.d/mirrorlist
"""


class RepositoryFormattingAndKeyTrustCli(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        root = Path(self._tmpdir.name)
        self._env = mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(root / "config"),
            "XDG_DATA_HOME": str(root / "data"),
        })
        self._env.start()
        self.addCleanup(self._env.stop)
        self.conf_path = root / "pacman.conf"
        self.conf_path.write_text(SAMPLE_CONF, encoding="utf-8")

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_normalize_check_reports_drift_without_writing(self):
        before = self.conf_path.read_text()
        rc, out, _ = self.run_main(["-c", str(self.conf_path), "pacman", "repos", "normalize", "--check"])
        self.assertEqual(rc, 1)
        self.assertIn("Name", out)
        self.assertIn("--- core (current)", out)
        self.assertEqual(self.conf_path.read_text(), before)

    def test_normalize_non_interactive_without_yes_previews_only(self):
        before = self.conf_path.read_text()
        rc, out, _ = self.run_main(["-c", str(self.conf_path), "pacman", "repos", "normalize"])
        self.assertEqual(rc, 1)
        self.assertIn("--yes", out)
        self.assertEqual(self.conf_path.read_text(), before)

    def test_normalize_yes_writes_metadata_and_is_idempotent(self):
        rc, _, _ = self.run_main(["-c", str(self.conf_path), "pacman", "repos", "normalize", "--yes"])
        self.assertEqual(rc, 0)
        text = self.conf_path.read_text()
        self.assertIn("#  Name: core", text)
        self.assertIn("#  Name: extra-testing", text)
        rc, out, _ = self.run_main(["-c", str(self.conf_path), "pacman", "repos", "normalize", "--check"])
        self.assertEqual(rc, 0)
        self.assertIn("already use the standard", out)

    def test_normalize_dry_run_touches_nothing(self):
        before = self.conf_path.read_text()
        rc, out, _ = self.run_main(["--dry-run", "-c", str(self.conf_path), "pacman", "repos", "normalize", "--yes"])
        self.assertEqual(rc, 0)
        self.assertIn("[dry-run]", out)
        self.assertEqual(self.conf_path.read_text(), before)

    def test_repos_add_writes_canonical_metadata_stanza(self):
        rc, out, _ = self.run_main([
            "-c", str(self.conf_path), "pacman", "repos", "add", "archzfs",
            "--desc", "zfs support", "--key-id", "DEADBEEF", "--siglevel", "Required",
            "--server", "https://example.invalid/archzfs", "--yes",
        ])
        self.assertEqual(rc, 0, out)
        text = self.conf_path.read_text()
        self.assertIn("#  Name: archzfs\n#  Desc: zfs support\n# KeyID: DEADBEEF\n[archzfs]\nSigLevel = Required\nServer = https://example.invalid/archzfs", text)

    def test_repos_add_duplicate_fails(self):
        rc, _, err = self.run_main(["-c", str(self.conf_path), "pacman", "repos", "add", "core", "--server", "https://x", "--yes"])
        self.assertEqual(rc, 1)
        self.assertIn("already exists", err)

    def test_repos_add_dry_run_touches_nothing(self):
        before = self.conf_path.read_text()
        rc, _, _ = self.run_main([
            "--dry-run", "-c", str(self.conf_path), "pacman", "repos", "add", "newrepo",
            "--server", "https://example.invalid/$arch", "--trust-key", "--key-id", "DEADBEEF", "--yes",
        ])
        self.assertEqual(rc, 0)
        self.assertEqual(self.conf_path.read_text(), before)

    def test_repos_add_requires_server_or_include(self):
        rc, _, err = self.run_main(["-c", str(self.conf_path), "pacman", "repos", "add", "nope"])
        self.assertEqual(rc, 2)
        self.assertIn("--server", err)

    def test_repos_add_trust_key_requires_key_id(self):
        rc, _, err = self.run_main([
            "-c", str(self.conf_path), "pacman", "repos", "add", "nope",
            "--server", "https://example.invalid/$arch", "--trust-key", "--yes",
        ])
        self.assertEqual(rc, 2)
        self.assertIn("--key-id", err)

    def test_keys_trust_dry_run_needs_no_network_or_root(self):
        rc, out, _ = self.run_main(["--dry-run", "pacman", "keys", "trust", "DEADBEEFDEADBEEF"])
        self.assertEqual(rc, 0)
        self.assertIn("Trusted 1 key", out)

    def test_keys_usage_without_ids(self):
        rc, _, err = self.run_main(["pacman", "keys"])
        self.assertEqual(rc, 2)
        self.assertIn("keys trust", err)

    def test_unknown_repo_action_is_usage_error_not_a_tui_launch(self):
        rc, _, err = self.run_main(["-c", str(self.conf_path), "pacman", "repos", "frobnicate"])
        self.assertEqual(rc, 2)
        self.assertIn("repos list", err)

    def test_unknown_mirror_and_wiki_actions_are_usage_errors(self):
        for group in ("mirrors", "wiki"):
            rc, _, err = self.run_main(["-c", str(self.conf_path), "pacman", group, "frobnicate"])
            self.assertEqual(rc, 2, group)
            self.assertIn(group, err)

    def test_wiki_add_unknown_name_fails_cleanly(self):
        rc, _, err = self.run_main(["-c", str(self.conf_path), "pacman", "wiki", "add", "no-such-repo"])
        self.assertEqual(rc, 1)
        self.assertIn("No matching cached repositories", err)

    def test_rank_missing_mirrorlist_fails_cleanly(self):
        rc, _, err = self.run_main(["pacman", "mirrors", "rank", "/definitely/not/here"])
        self.assertEqual(rc, 1)
        self.assertIn("Cannot read mirrorlist", err)


if __name__ == "__main__":
    unittest.main()

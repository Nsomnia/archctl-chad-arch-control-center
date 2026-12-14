# SPDX-License-Identifier: GPL-2.0-only
"""CLI entrypoint: --usage/--help/-h/-V, pacman grouping, tweaks command.

main() loads XDG config/cache, so every test runs with XDG dirs pointed at a
tempdir. Touching the developer's real ~/.config from a unit test would be
rude and, frankly, a little bit criminal.
"""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.cli_command_line_interface.command_line_argument_parser_and_program_entrypoint import (
    build_arg_parser,
    main,
)

SAMPLE_CONF = """\
[options]
Color

# Repository entries are of the format:
#       [repo-name]
#       Server = ServerName
#       Include = IncludePath

[core]
Include = /etc/pacman.d/mirrorlist

#[extra-testing]
#Include = /etc/pacman.d/mirrorlist
"""


class CommandLineEntrypointUsageHelpAndPacmanGrouping(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        root = Path(self._tmpdir.name)
        self._env = unittest.mock.patch.dict(os.environ, {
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

    # -- --usage / --help / -h / -V -------------------------------------------------
    def test_usage_flag_prints_synopsis(self):
        rc, out, _ = self.run_main(["--usage"])
        self.assertEqual(rc, 0)
        self.assertIn("USAGE", out)
        self.assertIn("pacman repos", out)
        self.assertIn("tweaks", out)
        self.assertIn("python3 -m unittest discover -s tests -v", out)

    def test_help_and_h_print_nested_overview(self):
        for flag in ("--help", "-h"):
            rc, out, _ = self.run_main([flag])
            self.assertEqual(rc, 0, flag)
            self.assertIn("NESTED COMMAND OVERVIEW", out)
            self.assertIn("--usage", out)
            self.assertIn("tweaks", out)

    def test_version_flag(self):
        rc, out, _ = self.run_main(["-V"])
        self.assertEqual(rc, 0)
        self.assertIn("archctl", out)
        self.assertIn("x86-64-v", out)

    def test_arg_parser_recognises_usage(self):
        args = build_arg_parser().parse_args(["--usage", "pacman", "repos", "list"])
        self.assertTrue(args.usage)
        self.assertEqual(args.command, "pacman")
        self.assertEqual(args.subargs, ["repos", "list"])

    # -- pacman grouping + legacy spellings -----------------------------------------
    def test_pacman_repos_list_excludes_factory_example(self):
        rc, out, _ = self.run_main(["-c", str(self.conf_path), "pacman", "repos", "list"])
        self.assertEqual(rc, 0)
        self.assertIn("[core]", out)
        self.assertIn("[extra-testing]", out)
        self.assertNotIn("repo-name", out)
        self.assertNotIn("ServerName", out)

    def test_legacy_top_level_repos_still_works(self):
        rc, out, _ = self.run_main(["-c", str(self.conf_path), "repos", "list"])
        self.assertEqual(rc, 0)
        self.assertIn("[core]", out)
        self.assertNotIn("repo-name", out)

    def test_pacman_grouping_requires_a_subcommand(self):
        rc, _, err = self.run_main(["pacman"])
        self.assertEqual(rc, 2)
        self.assertIn("pacman repos|mirrors|wiki", err)

    def test_toggle_factory_example_repo_name_fails(self):
        rc, _, _ = self.run_main(["-c", str(self.conf_path), "pacman", "repos", "toggle", "repo-name"])
        self.assertEqual(rc, 1)

    # -- logs (persistent audit trail) ------------------------------------------------
    def test_logs_tail_and_path(self):
        log = Path(os.environ["XDG_DATA_HOME"]) / "archctl" / "archctl.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("one\ntwo\nthree\n", encoding="utf-8")
        rc, out, _ = self.run_main(["logs", "tail", "2"])
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines(), ["two", "three"])
        rc, out, _ = self.run_main(["logs", "path"])
        self.assertEqual(rc, 0)
        self.assertIn(str(log), out)

    def test_logs_unknown_action_is_usage_error(self):
        rc, _, err = self.run_main(["logs", "frobnicate"])
        self.assertEqual(rc, 2)
        self.assertIn("logs tail", err)

    # -- tweaks (read-only roadmap) ---------------------------------------------------
    def test_tweaks_list(self):
        rc, out, _ = self.run_main(["tweaks", "list"])
        self.assertEqual(rc, 0)
        for slug in ("sysctl", "makepkg-conf", "kernel-command-line", "modprobe", "gpu", "bootloader"):
            self.assertIn(slug, out)
        self.assertIn("PLANNED", out)

    def test_tweaks_show_bootloader(self):
        rc, out, _ = self.run_main(["tweaks", "show", "bootloader"])
        self.assertEqual(rc, 0)
        self.assertIn("Limine", out)
        self.assertIn("GRUB", out)

    def test_tweaks_show_unknown_slug_errors(self):
        rc, _, err = self.run_main(["tweaks", "show", "definitely-not-real"])
        self.assertEqual(rc, 2)
        self.assertIn("Unknown tweak module", err)

    def test_unknown_command_errors_point_at_usage(self):
        rc, _, err = self.run_main(["frobnicate"])
        self.assertEqual(rc, 2)
        self.assertIn("--usage", err)


if __name__ == "__main__":
    unittest.main()

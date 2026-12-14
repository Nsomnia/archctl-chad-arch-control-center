# SPDX-License-Identifier: GPL-2.0-only
"""TUI screen routing: main menu -> Pacman section -> tweaks/logs, Esc back.

Runs against a fake curses window: no real terminal is harmed (or required).
The fake `curses` module swapped into the controller module provides the
constants/color_pair behaviour draw() needs without initscr().
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.core_configuration_logging_and_paths.audit_action_logger import ArchctlAuditActionLogger
from archctl.core_configuration_logging_and_paths.persistent_application_configuration import (
    ArchctlPersistentApplicationConfiguration,
)
from archctl.curses_terminal_user_interface import interactive_tui_main_menu_and_tab_controller as tui_module
from archctl.pacman_repository_management.arch_wiki_unofficial_repository_scraper_and_cache import (
    ArchWikiUnofficialRepositoryCache,
)
from archctl.pacman_repository_management.pacman_conf_document_parser_model_and_serializer import (
    parse_pacman_conf,
)
from archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer import (
    ArchctlPrivilegedCommandRunner,
)

FAKE_CURSES = SimpleNamespace(
    color_pair=lambda n: n,
    A_BOLD=1,
    KEY_DOWN=9001,
    KEY_UP=9002,
    KEY_RIGHT=9003,
    KEY_LEFT=9004,
    KEY_SR=9005,
    KEY_SF=9006,
)

SAMPLE_CONF = """\
[options]
Color

[core]
Include = /etc/pacman.d/mirrorlist

#[extra-testing]
#Include = /etc/pacman.d/mirrorlist
"""


class FakeWindow:
    """Minimal curses-window stand-in recording everything drawn."""

    def __init__(self):
        self.lines = []

    def getmaxyx(self):
        return (30, 140)

    def addnstr(self, y, x, text, *rest):
        self.lines.append(str(text))

    def erase(self):
        pass

    def refresh(self):
        pass

    def keypad(self, *a):
        pass

    def box(self):
        pass

    def rendered(self):
        return "\n".join(self.lines)


class InteractiveTuiMainMenuScreenRouting(unittest.TestCase):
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
        self._curses_patch = mock.patch.object(tui_module, "curses", FAKE_CURSES)
        self._curses_patch.start()
        self.addCleanup(self._curses_patch.stop)
        self.win = FakeWindow()
        self.ctl = tui_module.ArchctlInteractiveCursesController(
            self.win,
            ArchctlPersistentApplicationConfiguration(),
            parse_pacman_conf(SAMPLE_CONF),
            ArchWikiUnofficialRepositoryCache(),
            ArchctlPrivilegedCommandRunner(ArchctlAuditActionLogger(), dry_run=True),
            ArchctlAuditActionLogger(),
        )

    def press(self, ch):
        return self.ctl._dispatch_key_press(ch)

    def test_starts_on_main_menu_and_draws_it(self):
        self.assertEqual(self.ctl.screen, "main-menu")
        self.ctl.draw()
        rendered = self.win.rendered()
        self.assertIn("MAIN MENU", rendered)
        self.assertIn("Pacman", rendered)
        self.assertIn("System Tweaks", rendered)

    def test_enter_opens_pacman_section_and_tab_keys_switch_tabs(self):
        self.press(ord("j"))          # Pacman -> System Tweaks cursor... back up first:
        self.press(ord("k"))          # ...to Pacman
        self.assertFalse(self.press(10))  # Enter: open, do not quit
        self.assertEqual(self.ctl.screen, "pacman")
        self.ctl.draw()
        self.assertIn("Repos (pacman.conf)", self.win.rendered())
        self.press(ord("2"))
        self.assertEqual(self.ctl.tab, 1)
        self.press(9)                 # Tab (ord 9) cycles within the Pacman section
        self.assertEqual(self.ctl.tab, 2)
        self.press(ord("1"))
        self.assertEqual(self.ctl.tab, 0)

    def test_esc_returns_from_pacman_to_main_menu(self):
        self.press(10)
        self.assertEqual(self.ctl.screen, "pacman")
        self.press(27)
        self.assertEqual(self.ctl.screen, "main-menu")

    def test_tweaks_screen_lists_planned_modules(self):
        self.press(ord("j"))          # cursor -> System Tweaks
        self.press(10)
        self.assertEqual(self.ctl.screen, "tweaks")
        self.ctl.draw()
        rendered = self.win.rendered()
        self.assertIn("sysctl", rendered)
        self.assertIn("PLANNED", rendered)

    def test_tweaks_enter_on_planned_module_shows_details_popup(self):
        self.press(ord("j"))
        self.press(10)               # open System Tweaks
        self.press(ord("j"))         # sysctl -> makepkg-conf (planned)
        with mock.patch.object(tui_module, "draw_popup_box") as popup:
            self.press(10)
            popup.assert_called_once()
            self.assertIn("makepkg-conf", popup.call_args[0][1])

    def test_tweaks_enter_on_sysctl_opens_parameter_browser_and_esc_steps_back(self):
        self.press(ord("j"))
        self.press(10)               # System Tweaks
        self.press(10)               # sysctl (first module)
        self.assertEqual(self.ctl.screen, "tweaks-sysctl")
        self.press(27)               # Esc: back to tweaks, not all the way out
        self.assertEqual(self.ctl.screen, "tweaks")

    def test_logs_screen_via_main_menu(self):
        self.press(ord("j"))
        self.press(ord("j"))          # cursor -> Logs & About
        self.press(10)
        self.assertEqual(self.ctl.screen, "logs")
        self.press(27)
        self.assertEqual(self.ctl.screen, "main-menu")

    def test_quit_from_main_menu_when_clean(self):
        self.assertTrue(self.press(ord("q")))

    def test_quit_with_unsaved_edits_prompts_and_cancel_stays(self):
        self.ctl.dirty_conf = True
        with mock.patch.object(tui_module, "select_from_list", return_value=2):  # Cancel
            self.assertFalse(self.press(ord("q")))
        with mock.patch.object(tui_module, "select_from_list", return_value=1):  # Discard & quit
            self.assertTrue(self.press(ord("q")))
        with mock.patch.object(tui_module, "select_from_list", return_value=0):  # Save & quit
            with mock.patch.object(self.ctl, "_save_pacman_conf", return_value=True) as save:
                self.assertTrue(self.press(ord("q")))
                save.assert_called_once()


if __name__ == "__main__":
    unittest.main()

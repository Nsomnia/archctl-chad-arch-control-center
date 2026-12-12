#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""The curses TUI: main menu -> Pacman section (repos/mirrors/wiki), tweaks, logs."""

import curses
import random
import textwrap
from dataclasses import asdict
from pathlib import Path
from typing import Any, List, Optional

from archctl.core_configuration_logging_and_paths.application_constants import (
    APP_NAME,
    APP_VERSION,
    NERD_QUIPS,
    OFFICIAL_REPOS,
)
from archctl.core_configuration_logging_and_paths.audit_action_logger import ArchctlAuditActionLogger
from archctl.core_configuration_logging_and_paths.persistent_application_configuration import (
    ArchctlPersistentApplicationConfiguration,
)
from archctl.core_configuration_logging_and_paths.xdg_config_and_data_directory_paths import xdg_data_dir
from archctl.curses_terminal_user_interface.curses_color_palette_and_modal_widget_primitives import (
    ArchctlCursesColorPalette,
    draw_popup_box,
    init_curses_colors,
    prompt_input,
    safe_addstr,
    select_from_list,
)
from archctl.pacman_repository_management.arch_wiki_unofficial_repository_scraper_and_cache import (
    ArchWikiUnofficialRepositoryCache,
    github_blob_to_raw,
)
from archctl.pacman_repository_management.pacman_conf_document_parser_model_and_serializer import (
    PacmanConfigurationDocument,
)
from archctl.pacman_repository_management.pacman_mirrorlist_discovery_benchmarking_and_rewriting import (
    benchmark_mirrors,
    discover_mirrorlist_files,
    format_ranked_mirrorlist,
    parse_mirrorlist,
    search_mirrorlist_packages,
)
from archctl.pacman_repository_management.pacman_conf_repository_stanza import PacmanRepositoryStanza
from archctl.pacman_repository_management.unofficial_repository_key_mirrorlist_provisioning_and_safe_syncer import (
    fetch_url_bytes,
    prepare_stanza_text,
    safe_add_unofficial_repos,
)
from archctl.system_probes_and_privileged_execution.cpu_microarchitecture_and_host_architecture_probes import (
    detect_host_arch,
    detect_x86_64_level,
)
from archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer import (
    ArchctlPrivilegedCommandRunner,
)
from archctl.system_tweaks_and_performance_optimization.system_tweak_module_registry import (
    PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS,
)

class ArchctlInteractiveCursesController:
    """class ArchctlInteractiveCursesController - Main curses application controller."""

    # Top level is a main menu; Pacman repository management is one section
    # inside it (the former tabs 1-3), Sysctl/Logs lives at the top level as
    # its own screen, and System Tweaks is the planned-modules showcase.
    MAIN_MENU_ITEMS = [
        ("pacman", "Pacman", "Repository management, mirrorlist rater & Arch Wiki repos"),
        ("tweaks", "System Tweaks & Performance", "sysctl | makepkg.conf | kernel cmdline | modprobe | GPU | GRUB/Limine (planned)"),
        ("logs", "Logs & About", "Audit log, session info and fresh nerd quips"),
        ("quit", "Quit", "Unsaved-edit prompts included, as is tradition"),
    ]
    PACMAN_TABS = ["1:Repos (pacman.conf)", "2:Mirrorlist Rater", "3:Arch Wiki Repos"]
    # Backwards-compatible alias: pre-refactor code called the tab strip TABS.
    TABS = PACMAN_TABS

    def __init__(self, stdscr: Any, cfg: ArchctlPersistentApplicationConfiguration, conf: PacmanConfigurationDocument, wiki_cache: ArchWikiUnofficialRepositoryCache, runner: ArchctlPrivilegedCommandRunner, logger: ArchctlAuditActionLogger, wiki_file: Optional[Path] = None) -> None:
        self.stdscr, self.cfg, self.conf, self.wiki_cache, self.runner, self.logger, self.wiki_file = (
            stdscr, cfg, conf, wiki_cache, runner, logger, wiki_file
        )
        self.screen = "main-menu"
        self.menu_cur = 0
        self.tweak_cur = 0
        self.tab, self.dirty_conf, self.status_msg = 0, False, random.choice(NERD_QUIPS)
        self.repo_cur = self.repo_scroll = 0
        self.mirror_files, self.mfile_cur, self.ranked_mirrors = discover_mirrorlist_files(), 0, {}
        self.mirror_row_cur = self.mirror_row_scroll = 0
        self.wiki_show_all, self.wiki_filter, self.wiki_cur, self.wiki_scroll, self.wiki_selected = False, "", 0, 0, set()
        self.log_scroll = 0

    def run(self) -> None:
        curses.curs_set(0)
        self.stdscr.keypad(True)
        init_curses_colors()
        while True:
            self.draw()
            if self._dispatch_key_press(self.stdscr.getch()):
                break

    def _confirm_quit_with_unsaved_edits(self) -> bool:
        """Return True when the user really wants to quit (saving if asked)."""
        if not self.dirty_conf:
            return True
        ans = select_from_list(self.stdscr, "Unsaved pacman.conf edits!", ["Save & quit", "Discard & quit", "Cancel"])
        if ans == 0:
            self._save_pacman_conf()
            return True
        if ans == 1:
            return True
        return False

    def _dispatch_key_press(self, ch: int) -> bool:
        """
        _dispatch_key_press() - Route one keypress by current screen.

        Split out of run() so screen routing is unit-testable with a fake
        window: yes, we test the menu. Judgement from the Arch devs pending.
        Return: True when the TUI should exit.
        """
        if self.screen == "main-menu":
            return self._handle_main_menu_key(ch)
        if ch in (ord("q"), ord("Q")):
            return self._confirm_quit_with_unsaved_edits()
        if ch == 27:  # Esc: back to the main menu, edits stay dirty-but-safe
            self.screen = "main-menu"
            self.status_msg = "Main menu. Pacman section saved nothing yet -- check [UNSAVED*] up top." if self.dirty_conf else "Main menu."
            return False
        if self.screen == "pacman":
            if ch == 9:
                self.tab = (self.tab + 1) % len(self.PACMAN_TABS)
            elif ch in (ord("1"), ord("2"), ord("3")):
                self.tab = ch - ord("1")
            elif ch == ord("?"):
                self._show_help_modal()
            elif self.tab == 0:
                self._handle_repos_key(ch)
            elif self.tab == 1:
                self._handle_mirrors_key(ch)
            else:
                self._handle_wiki_key(ch)
        elif self.screen == "tweaks":
            if ch == ord("?"):
                self._show_help_modal()
            else:
                self._handle_tweaks_key(ch)
        else:  # logs
            if ch == ord("?"):
                self._show_help_modal()
            else:
                self._handle_logs_key(ch)
        return False

    def _handle_main_menu_key(self, ch: int) -> bool:
        """Main-menu keys. Return True only when the chosen action is quit."""
        n = len(self.MAIN_MENU_ITEMS)
        if ch in (curses.KEY_DOWN, ord("j")):
            self.menu_cur = (self.menu_cur + 1) % n
        elif ch in (curses.KEY_UP, ord("k")):
            self.menu_cur = (self.menu_cur - 1) % n
        elif ch == ord("?"):
            self._show_help_modal()
        elif ch in (ord("q"), ord("Q")):
            return self._confirm_quit_with_unsaved_edits()
        elif ch in (10, 13, curses.KEY_RIGHT, ord("l")):
            slug = self.MAIN_MENU_ITEMS[self.menu_cur][0]
            if slug == "quit":
                return self._confirm_quit_with_unsaved_edits()
            self.screen = slug
            self.status_msg = {
                "pacman": "Pacman section: repos, mirrorlist rater and Arch Wiki repos. Esc = main menu.",
                "tweaks": "System Tweaks: registered roadmap modules (planned, write-free -- for now).",
                "logs": "Logs & About: audit trail and dangerously fresh nerd quips.",
            }[slug]
        return False

    def _handle_tweaks_key(self, ch: int) -> None:
        """System-tweaks roadmap browser keys (j/k + Enter for details)."""
        mods = PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS
        if ch in (curses.KEY_DOWN, ord("j")):
            self.tweak_cur = (self.tweak_cur + 1) % len(mods)
        elif ch in (curses.KEY_UP, ord("k")):
            self.tweak_cur = (self.tweak_cur - 1) % len(mods)
        elif ch in (10, 13, ord("i")):
            m = mods[self.tweak_cur]
            draw_popup_box(self.stdscr, f"Tweak module: {m.slug}", [
                m.display_name, f"Status: {m.status_label()}", "", m.short_description, "",
                "Targets:", *[f"  - {t}" for t in m.target_files_and_tools], "",
                "Safety requirements before any writer lands:", *[f"  - {s}" for s in m.safety_requirements], "",
                f"({m.humour_note})" if m.humour_note else "",
            ])

    def draw(self) -> None:
        self.stdscr.erase()
        h, w = self.stdscr.getmaxyx()
        hdr = f" {APP_NAME} v{APP_VERSION} | {self.cfg.pacman_conf}{' [UNSAVED*]' if self.dirty_conf else ''}{' [DRY-RUN]' if self.runner.dry_run else ''} | x86-64-{detect_x86_64_level()}"
        safe_addstr(self.stdscr, 0, 0, hdr.ljust(w), curses.color_pair(ArchctlCursesColorPalette.HEADER) | curses.A_BOLD)
        if self.screen == "pacman":
            x = 1
            for i, name in enumerate(self.PACMAN_TABS):
                lbl = f" {name} "
                attr = (curses.color_pair(ArchctlCursesColorPalette.TAB_ACT) | curses.A_BOLD) if i == self.tab else curses.color_pair(ArchctlCursesColorPalette.TAB_INACT)
                safe_addstr(self.stdscr, 1, x, lbl, attr)
                x += len(lbl) + 2
        else:
            crumb = {"main-menu": "MAIN MENU", "tweaks": "SYSTEM TWEAKS (PLANNED)", "logs": "LOGS & ABOUT"}[self.screen]
            safe_addstr(self.stdscr, 1, 1, f"{APP_NAME} > {crumb}", curses.A_BOLD | curses.color_pair(ArchctlCursesColorPalette.ACCENT))
        safe_addstr(self.stdscr, 2, 0, "-" * w, curses.color_pair(ArchctlCursesColorPalette.DIM))

        if self.screen == "main-menu":
            self._draw_main_menu_view(3, h - 2, w)
            hints = "[j/k] Move  [Enter] Open  [?] Help  [q] Quit"
        elif self.screen == "tweaks":
            self._draw_tweaks_view(3, h - 2, w)
            hints = "[j/k] Module  [Enter] Details  [Esc] Main menu  [?] Help  [q] Quit"
        elif self.screen == "logs":
            self._draw_logs_view(3, h - 2, w)
            hints = "[j/k] Scroll Log  [r] New Nerd Quip  [Esc] Main menu  [?] Help  [q] Quit"
        else:
            [self._draw_repos_view, self._draw_mirrors_view, self._draw_wiki_view][self.tab](3, h - 2, w)
            hints = [
                "[Space/e] Toggle  [K/J] Move  [m] Mirrorlist Pkg  [r] Rate  [s] Save  [S] Save+Sync  [D] Del  [Esc] Menu  [?] Help  [q] Quit",
                "[h/l] File  [b] Benchmark & Rank  [w] Rewrite Mirrorlist  [Enter] Inspect  [Esc] Menu  [?] Help  [q] Quit",
                "[f] Fetch Wiki  [Space] Select  [I] Safe-Add Selected  [a] All/Unadded  [/] Filter  [Enter] Info  [Esc] Menu  [?] Help",
            ][self.tab]
        safe_addstr(self.stdscr, h - 2, 0, f" {hints}".ljust(w), curses.color_pair(ArchctlCursesColorPalette.DIM))
        safe_addstr(self.stdscr, h - 1, 0, f" {self.status_msg}".ljust(w), curses.color_pair(ArchctlCursesColorPalette.HEADER))
        self.stdscr.refresh()

    # -- Main menu & planned System Tweaks showcase --
    def _draw_main_menu_view(self, ys: int, ye: int, w: int) -> None:
        safe_addstr(self.stdscr, ys, 1, "MAIN MENU -- everything begins with a -Syu", curses.A_BOLD | curses.color_pair(ArchctlCursesColorPalette.ACCENT))
        safe_addstr(self.stdscr, ys + 1, 1, f"Pacman repos: {sum(1 for r in self.conf.repos if r.enabled)}/{len(self.conf.repos)} active | CPU x86-64-{detect_x86_64_level()} | target: {self.cfg.pacman_conf}", curses.color_pair(ArchctlCursesColorPalette.DIM))
        for idx, (slug, label, desc) in enumerate(self.MAIN_MENU_ITEMS):
            attr = curses.color_pair(ArchctlCursesColorPalette.SEL) if idx == self.menu_cur else curses.color_pair(ArchctlCursesColorPalette.OK if slug == "pacman" else ArchctlCursesColorPalette.DEFAULT)
            marker = "▸" if idx == self.menu_cur else " "
            safe_addstr(self.stdscr, ys + 3 + idx, 1, f"{marker} {idx + 1}. {label:<34} {desc}", attr)
        safe_addstr(self.stdscr, ys + 3 + len(self.MAIN_MENU_ITEMS) + 1, 1, "Pacman is fully wired; System Tweaks modules are registered/planned (read-only showcase until each earns a writer + tests).", curses.color_pair(ArchctlCursesColorPalette.DIM))

    def _draw_tweaks_view(self, ys: int, ye: int, w: int) -> None:
        mods = PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS
        self.tweak_cur = max(0, min(self.tweak_cur, len(mods) - 1))
        safe_addstr(self.stdscr, ys, 1, "SYSTEM TWEAKS & PERFORMANCE -- registered roadmap (writes nothing yet)", curses.A_BOLD | curses.color_pair(ArchctlCursesColorPalette.ACCENT))
        safe_addstr(self.stdscr, ys + 1, 1, "Each module lands only with: current-value readout, diff preview, backup, validation and tests. No silent /etc edits around here.", curses.color_pair(ArchctlCursesColorPalette.WARN))
        for row, m in enumerate(mods):
            attr = curses.color_pair(ArchctlCursesColorPalette.SEL) if row == self.tweak_cur else curses.color_pair(ArchctlCursesColorPalette.DEFAULT)
            marker = "▸" if row == self.tweak_cur else " "
            safe_addstr(self.stdscr, ys + 3 + row, 1, f"{marker} [{m.status_label()}] {m.display_name} ({m.slug})", attr)
        m = mods[self.tweak_cur]
        safe_addstr(self.stdscr, ys + 4 + len(mods), 1, m.short_description, curses.color_pair(ArchctlCursesColorPalette.DIM))
        for j, t in enumerate(m.target_files_and_tools[:3]):
            safe_addstr(self.stdscr, ys + 5 + len(mods) + j, 1, f"  - {t}", curses.color_pair(ArchctlCursesColorPalette.DIM))
        if m.humour_note:
            safe_addstr(self.stdscr, ys + 6 + len(mods) + min(3, len(m.target_files_and_tools)), 1, f"({m.humour_note})", curses.color_pair(ArchctlCursesColorPalette.DIM))

    # -- Pacman section, tab 1: pacman.conf Manager --
    def _draw_repos_view(self, ys: int, ye: int, w: int) -> None:
        repos = self.conf.repos
        vh = max(1, ye - ys - 1)
        safe_addstr(self.stdscr, ys, 1, f"{'#':<3} {'STATE':<7} {'REPOSITORY':<24} {'TYPE':<10} {'SOURCE'}", curses.A_BOLD | curses.color_pair(ArchctlCursesColorPalette.ACCENT))
        if not repos:
            safe_addstr(self.stdscr, ys + 2, 2, "No repositories in pacman.conf.")
            return
        self.repo_cur = max(0, min(self.repo_cur, len(repos) - 1))
        self.repo_scroll = min(self.repo_scroll, self.repo_cur) if self.repo_cur < self.repo_scroll else max(self.repo_scroll, self.repo_cur - vh + 1)
        for row in range(vh):
            idx = self.repo_scroll + row
            if idx >= len(repos):
                break
            r = repos[idx]
            st, col = ("[ON]  ", ArchctlCursesColorPalette.OK) if r.enabled else (("[FAIL]", ArchctlCursesColorPalette.ERR) if r.fail_reason else ("[OFF] ", ArchctlCursesColorPalette.WARN))
            kind = "official" if r.name.lower() in OFFICIAL_REPOS else "unofficial"
            src = f"Include: {r.includes()[0]}" if r.includes() else (f"Server: {r.servers()[0]}" if r.servers() else "(none)")
            attr = curses.color_pair(ArchctlCursesColorPalette.SEL) if idx == self.repo_cur else curses.color_pair(col)
            safe_addstr(self.stdscr, ys + 1 + row, 1, f"{idx + 1:<3} {st} {r.name:<24} {kind:<10} {src}"[: w - 2].ljust(w - 2), attr)

    def _handle_repos_key(self, ch: int) -> None:
        repos = self.conf.repos
        if not repos:
            return
        if ch in (curses.KEY_DOWN, ord("j")) and self.repo_cur < len(repos) - 1:
            self.repo_cur += 1
        elif ch in (curses.KEY_UP, ord("k")) and self.repo_cur > 0:
            self.repo_cur -= 1
        elif ch in (ord(" "), ord("e")):
            r = repos[self.repo_cur]
            r.set_enabled(not r.enabled)
            self.dirty_conf = True
            self.status_msg = f"{'Enabled' if r.enabled else 'Disabled'} [{r.name}] (press 's' to save)."
        elif ch in (ord("K"), ord("u"), curses.KEY_SR):
            if (ni := self.conf.move_repo(self.repo_cur, -1)) != self.repo_cur:
                self.repo_cur, self.dirty_conf = ni, True
                self.status_msg = f"Moved [{repos[ni].name}] up."
        elif ch in (ord("J"), ord("d"), curses.KEY_SF):
            if (ni := self.conf.move_repo(self.repo_cur, +1)) != self.repo_cur:
                self.repo_cur, self.dirty_conf = ni, True
                self.status_msg = f"Moved [{repos[ni].name}] down."
        elif ch in (10, 13, ord("i")):
            r = repos[self.repo_cur]
            draw_popup_box(self.stdscr, f"Stanza [{r.name}]", [f"Enabled: {r.enabled}", f"Fail note: {r.fail_reason or 'None'}", "", *r.leading_comments, *r.lines])
        elif ch == ord("m"):
            self._convert_repo_to_mirrorlist(repos[self.repo_cur])
        elif ch == ord("r"):
            incs = repos[self.repo_cur].includes()
            if incs and Path(incs[0]) in self.mirror_files:
                self.mfile_cur = self.mirror_files.index(Path(incs[0]))
            self.tab = 1
        elif ch == ord("D") and select_from_list(self.stdscr, f"Delete [{repos[self.repo_cur].name}]?", ["No", "Yes, delete"]) == 1:
            repos.pop(self.repo_cur)
            self.repo_cur, self.dirty_conf = max(0, self.repo_cur - 1), True
        elif ch == ord("s"):
            self._save_pacman_conf()
        elif ch == ord("S") and self._save_pacman_conf():
            draw_popup_box(self.stdscr, "Pacman Sync", ["Running pacman -Sy ..."], wait_key=False)
            rc, out, err = self.runner.run(["pacman", "-Sy", "--config", self.cfg.pacman_conf], need_root=True, timeout=90)
            draw_popup_box(self.stdscr, f"pacman -Sy (rc={rc})", [f"Exit code: {rc}", ""] + (out + "\n" + err).strip().splitlines())

    def _save_pacman_conf(self) -> bool:
        ok, msg = self.runner.write_system_file(Path(self.cfg.pacman_conf), self.conf.serialize(), backup=self.cfg.auto_backup)
        if ok:
            self.dirty_conf = False
        self.status_msg = msg
        return ok

    def _convert_repo_to_mirrorlist(self, repo: PacmanRepositoryStanza) -> None:
        self.status_msg = f"Searching mirrorlist packages for [{repo.name}]..."
        self.draw()
        cands = search_mirrorlist_packages(repo.name, self.runner, {k: asdict(v) for k, v in self.wiki_cache.repos.items()})
        if not cands:
            draw_popup_box(self.stdscr, "Mirrorlist Finder", [f"No mirrorlist packages or files found for [{repo.name}]."])
            return
        idx = select_from_list(self.stdscr, f"Mirrorlists for [{repo.name}]", [f"[{c['source']}] {c['name']} -> {c['path']} ({c['action']})" for c in cands])
        if idx is None:
            return
        ch, tpath = cands[idx], cands[idx]["path"]
        if ch["action"] == "install-pkg":
            rc, out, err = self.runner.run(["pacman", "-S", "--noconfirm", ch["name"]], need_root=True, timeout=90)
            if rc != 0:
                draw_popup_box(self.stdscr, "Install Failed", [f"rc={rc}", err or out])
                return
            rc2, ql, _ = self.runner.run(["pacman", "-Qlq", ch["name"]], timeout=10)
            if rc2 == 0:
                tpath = next((f.strip() for f in ql.splitlines() if f.startswith("/etc/pacman.d/")), tpath)
        elif ch["action"] == "fetch-url" and "url" in ch:
            data = fetch_url_bytes(github_blob_to_raw(ch["url"]))
            if not data:
                self.status_msg = "Failed to fetch mirrorlist URL."
                return
            ok, msg = self.runner.write_system_file(Path(tpath), data.decode("utf-8", "replace"), backup=False)
            if not ok:
                self.status_msg = msg
                return
        repo.replace_servers_with_include(tpath)
        self.dirty_conf, self.mirror_files = True, discover_mirrorlist_files()
        self.status_msg = f"Switched [{repo.name}] to Include = {tpath} (press 's' to save)."

    # -- Tab 2: Mirrorlist Rater --
    def _draw_mirrors_view(self, ys: int, ye: int, w: int) -> None:
        if not self.mirror_files:
            safe_addstr(self.stdscr, ys + 1, 2, "No mirrorlist files in /etc/pacman.d/.")
            return
        self.mfile_cur = max(0, min(self.mfile_cur, len(self.mirror_files) - 1))
        cf = self.mirror_files[self.mfile_cur]
        safe_addstr(self.stdscr, ys, 1, f" File ({self.mfile_cur + 1}/{len(self.mirror_files)}): < {cf} >  (h/l switch)"[: w - 2], curses.A_BOLD | curses.color_pair(ArchctlCursesColorPalette.ACCENT))
        entries = self.ranked_mirrors.get(str(cf))
        if entries is None:
            try:
                _, entries = parse_mirrorlist(cf.read_text(encoding="utf-8", errors="replace"))
            except OSError as exc:
                safe_addstr(self.stdscr, ys + 2, 2, f"Read error: {exc}")
                return
        safe_addstr(self.stdscr, ys + 1, 1, f"{'RK':<4} {'STATE':<6} {'SPEED':<12} {'LATENCY':<10} {'URL'}", curses.A_BOLD)
        vh = max(1, ye - ys - 2)
        if not entries:
            return
        self.mirror_row_cur = max(0, min(self.mirror_row_cur, len(entries) - 1))
        self.mirror_row_scroll = min(self.mirror_row_scroll, self.mirror_row_cur) if self.mirror_row_cur < self.mirror_row_scroll else max(self.mirror_row_scroll, self.mirror_row_cur - vh + 1)
        for row in range(vh):
            idx = self.mirror_row_scroll + row
            if idx >= len(entries):
                break
            m = entries[idx]
            if m.ok:
                spd, lat, col = (f"{m.kbps/1024:.2f} MiB/s" if m.kbps >= 1024 else f"{m.kbps:.0f} KiB/s"), f"{m.latency_ms:.0f} ms", ArchctlCursesColorPalette.OK
            elif m.error:
                spd, lat, col = "ERR", m.error[:9], ArchctlCursesColorPalette.ERR
            else:
                spd, lat, col = "--", "--", ArchctlCursesColorPalette.DEFAULT
            attr = curses.color_pair(ArchctlCursesColorPalette.SEL) if idx == self.mirror_row_cur else curses.color_pair(col)
            safe_addstr(self.stdscr, ys + 2 + row, 1, f"{idx+1:<4} {'ON' if m.active else 'OFF':<6} {spd:<12} {lat:<10} {m.url}"[: w - 2].ljust(w - 2), attr)

    def _handle_mirrors_key(self, ch: int) -> None:
        if not self.mirror_files:
            return
        cf = self.mirror_files[self.mfile_cur]
        entries = self.ranked_mirrors.get(str(cf))
        if entries is None:
            try:
                _, entries = parse_mirrorlist(cf.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                entries = []
        if ch in (curses.KEY_RIGHT, ord("l")) and self.mfile_cur < len(self.mirror_files) - 1:
            self.mfile_cur += 1; self.mirror_row_cur = self.mirror_row_scroll = 0
        elif ch in (curses.KEY_LEFT, ord("h")) and self.mfile_cur > 0:
            self.mfile_cur -= 1; self.mirror_row_cur = self.mirror_row_scroll = 0
        elif ch in (curses.KEY_DOWN, ord("j")) and self.mirror_row_cur < len(entries) - 1:
            self.mirror_row_cur += 1
        elif ch in (curses.KEY_UP, ord("k")) and self.mirror_row_cur > 0:
            self.mirror_row_cur -= 1
        elif ch == ord("b") and entries:
            h, w = self.stdscr.getmaxyx()
            bw = min(68, w - 6)
            win = curses.newwin(7, bw, max(1, (h - 7) // 2), max(1, (w - bw) // 2))
            def prog(done: int, tot: int, lat: PacmanMirrorlistEntry) -> None:
                win.erase(); win.box()
                safe_addstr(win, 0, 2, f" Benchmarking {cf.name} ", curses.A_BOLD)
                bar_w = max(10, bw - 14)
                fill = int((done / max(tot, 1)) * bar_w)
                safe_addstr(win, 2, 2, f"[{'#'*fill}{'.'*(bar_w-fill)}] {int(done/max(tot,1)*100):3d}%")
                safe_addstr(win, 3, 2, f"{done}/{tot}: {lat.url[:bw-12]}")
                safe_addstr(win, 4, 2, f"{lat.kbps:.0f} KiB/s ({lat.latency_ms:.0f} ms)" if lat.ok else lat.error)
                win.refresh()
            ranked = benchmark_mirrors(entries, cf.name, self.cfg, prog)
            self.ranked_mirrors[str(cf)] = ranked
            ok_cnt = sum(1 for m in ranked if m.ok)
            self.status_msg = f"Ranked {ok_cnt}/{len(ranked)} mirrors. Fastest: {ranked[0].kbps:.0f} KiB/s" if ok_cnt else "0 mirrors reachable."
        elif ch == ord("w"):
            if str(cf) not in self.ranked_mirrors:
                self.status_msg = "Benchmark first ('b') before rewriting!"
                return
            txt = format_ranked_mirrorlist(cf.name, self.ranked_mirrors[str(cf)], self.cfg.mirror_keep_top)
            ok, msg = self.runner.write_system_file(cf, txt, backup=self.cfg.auto_backup)
            if ok:
                self.ranked_mirrors[str(cf)] = parse_mirrorlist(txt)[1]
            self.status_msg = msg
        elif ch in (10, 13) and entries:
            m = entries[self.mirror_row_cur]
            draw_popup_box(self.stdscr, "Mirror Details", [f"URL: {m.url}", f"Active: {m.active}", f"OK: {m.ok}", f"Speed: {m.kbps:.1f} KiB/s", f"Latency: {m.latency_ms:.1f} ms", f"Error: {m.error or 'None'}"])

    # -- Tab 3: Arch Wiki Unofficial Repos --
    def _filtered_wiki(self) -> List[ArchWikiUnofficialRepository]:
        inst = self.conf.repo_names()
        items = list(self.wiki_cache.repos.values())
        if not self.wiki_show_all:
            items = [r for r in items if r.name.lower() not in inst and not any(s.lower() in inst for s in r.stanzas)]
        if self.wiki_filter:
            q = self.wiki_filter.lower()
            items = [r for r in items if q in r.name.lower() or q in r.description.lower() or q in r.maintainer.lower()]
        return items

    def _draw_wiki_view(self, ys: int, ye: int, w: int) -> None:
        items = self._filtered_wiki()
        meta = f" Mode: {'ALL' if self.wiki_show_all else 'UNADDED'} | Cached: {len(self.wiki_cache.repos)} | Selected: {len(self.wiki_selected)} | Filter: '{self.wiki_filter}'"
        safe_addstr(self.stdscr, ys, 1, meta[: w - 2], curses.color_pair(ArchctlCursesColorPalette.ACCENT))
        safe_addstr(self.stdscr, ys + 1, 1, f"{'SEL':<4} {'NAME':<24} {'SIG':<5} {'STATUS':<8} {'DESCRIPTION'}", curses.A_BOLD)
        if not self.wiki_cache.repos:
            safe_addstr(self.stdscr, ys + 3, 2, "Cache empty. Press 'f' to scrape Arch Wiki Unofficial User Repositories!", curses.color_pair(ArchctlCursesColorPalette.WARN))
            return
        vh = max(1, ye - ys - 2)
        if not items:
            safe_addstr(self.stdscr, ys + 3, 2, "No matching unadded repositories.")
            return
        self.wiki_cur = max(0, min(self.wiki_cur, len(items) - 1))
        self.wiki_scroll = min(self.wiki_scroll, self.wiki_cur) if self.wiki_cur < self.wiki_scroll else max(self.wiki_scroll, self.wiki_cur - vh + 1)
        for row in range(vh):
            idx = self.wiki_scroll + row
            if idx >= len(items):
                break
            r = items[idx]
            st = "DEPREC" if r.deprecated else r.sync_status.upper()
            line = f"{'[*]' if r.name in self.wiki_selected else '[ ]':<4} {r.name:<24} {'PGP' if r.signed else 'UNSG':<5} {st:<8} {r.description}"
            if idx == self.wiki_cur:
                attr = curses.color_pair(ArchctlCursesColorPalette.SEL)
            elif r.sync_status == "valid":
                attr = curses.color_pair(ArchctlCursesColorPalette.OK)
            elif r.sync_status == "failed" or r.deprecated:
                attr = curses.color_pair(ArchctlCursesColorPalette.ERR)
            elif not r.signed:
                attr = curses.color_pair(ArchctlCursesColorPalette.WARN)
            else:
                attr = 0
            safe_addstr(self.stdscr, ys + 2 + row, 1, line[: w - 2].ljust(w - 2), attr)

    def _handle_wiki_key(self, ch: int) -> None:
        items = self._filtered_wiki()
        if ch == ord("f"):
            self.status_msg = "Fetching Arch Wiki ?action=raw..."
            self.draw()
            _, self.status_msg = self.wiki_cache.fetch_remote(self.wiki_file)
            self.wiki_cur = self.wiki_scroll = 0
            return
        if ch == ord("a"):
            self.wiki_show_all = not self.wiki_show_all
            self.wiki_cur = self.wiki_scroll = 0
            return
        if ch == ord("/"):
            if (q := prompt_input(self.stdscr, "Filter wiki repos", self.wiki_filter)) is not None:
                self.wiki_filter, self.wiki_cur, self.wiki_scroll = q.strip(), 0, 0
            return
        if not items:
            return
        if ch in (curses.KEY_DOWN, ord("j")) and self.wiki_cur < len(items) - 1:
            self.wiki_cur += 1
        elif ch in (curses.KEY_UP, ord("k")) and self.wiki_cur > 0:
            self.wiki_cur -= 1
        elif ch == ord(" "):
            n = items[self.wiki_cur].name
            self.wiki_selected.symmetric_difference_update({n})
            if self.wiki_cur < len(items) - 1:
                self.wiki_cur += 1
        elif ch in (10, 13, ord("i")):
            r = items[self.wiki_cur]
            draw_popup_box(self.stdscr, f"Wiki: {r.name}", [
                f"Signed: {r.signed} | Maintainer: {r.maintainer}",
                f"Key IDs: {', '.join(r.key_ids) or 'None'} | Keyring pkgs: {', '.join(r.keyring_pkgs) or 'None'}",
                f"Keyfiles: {', '.join(r.keyfiles) or 'None'} | In archlinux-keyring: {r.key_in_archlinux_keyring}",
                f"Mirrorlists: {', '.join(r.mirrorlist_pkgs + r.mirrorlist_urls) or 'None'}",
                f"Sync Status: {r.sync_status} ({r.last_error or 'ok'})", "",
                *textwrap.wrap(r.description or "(none)", 80), "", "Prepared Stanza:", *prepare_stanza_text(r).splitlines(),
            ])
        elif ch in (ord("I"), ord("g")):
            chosen = [self.wiki_cache.repos[n] for n in self.wiki_selected if n in self.wiki_cache.repos] or [items[self.wiki_cur]]
            h, w = self.stdscr.getmaxyx()
            bw, bh = min(84, w - 4), min(20, h - 4)
            win = curses.newwin(bh, bw, max(1, (h - bh) // 2), max(1, (w - bw) // 2))
            logs: List[str] = []
            def ui_log(msg: str) -> None:
                logs.append(msg); win.erase(); win.box()
                safe_addstr(win, 0, 2, " Provisioning & Sync-Testing Repos ", curses.A_BOLD)
                for idx, ln in enumerate(logs[-(bh - 3):]):
                    safe_addstr(win, 1 + idx, 2, ln[: bw - 4])
                win.refresh()
            outcomes = safe_add_unofficial_repos(chosen, self.conf, self.cfg, self.wiki_cache, self.runner, ui_log)
            self.wiki_selected.clear()
            self.mirror_files = discover_mirrorlist_files()
            ok_cnt = sum(1 for ok, _ in outcomes.values() if ok)
            draw_popup_box(self.stdscr, "Provisioning Report", [f"Valid: {ok_cnt}/{len(outcomes)}", ""] + [f"[{'OK' if ok else 'FAIL'}] {k}: {v}" for k, (ok, v) in outcomes.items()])
            self.status_msg = f"Provisioned {ok_cnt}/{len(outcomes)} wiki repos."

    # -- Logs & About screen (top-level, ex-"tab 4") --
    def _draw_logs_view(self, ys: int, ye: int, w: int) -> None:
        info = [
            f" Arch: {detect_host_arch()} | CPU: x86-64-{detect_x86_64_level()} | Priv: {self.runner.priv_tool or 'root'}",
            f" Repos: {sum(1 for r in self.conf.repos if r.enabled)}/{len(self.conf.repos)} active | Wiki cache: {len(self.wiki_cache.repos)} | Backups: {xdg_data_dir() / 'backups'}",
            "-" * (w - 2),
        ]
        for i, ln in enumerate(info):
            safe_addstr(self.stdscr, ys + i, 1, ln[: w - 2], curses.color_pair(ArchctlCursesColorPalette.ACCENT))
        ly, vh, ents = ys + len(info), max(1, ye - ys - len(info)), self.logger.entries
        self.log_scroll = max(0, min(self.log_scroll, max(0, len(ents) - vh)))
        end = len(ents) - self.log_scroll
        for i, ln in enumerate(ents[max(0, end - vh):end]):
            col = ArchctlCursesColorPalette.ERR if "[ERR" in ln else (ArchctlCursesColorPalette.WARN if "[WARN" in ln else (ArchctlCursesColorPalette.OK if "[OK" in ln else ArchctlCursesColorPalette.DEFAULT))
            safe_addstr(self.stdscr, ly + i, 1, ln[: w - 2], curses.color_pair(col))

    def _handle_logs_key(self, ch: int) -> None:
        if ch in (curses.KEY_UP, ord("k")):
            self.log_scroll += 1
        elif ch in (curses.KEY_DOWN, ord("j")) and self.log_scroll > 0:
            self.log_scroll -= 1
        elif ch == ord("r"):
            self.status_msg = random.choice(NERD_QUIPS)

    def _show_help_modal(self) -> None:
        draw_popup_box(self.stdscr, "TUI Keybindings", [
            "Main menu : j/k Move | Enter Open | q Quit (dirty-edit prompt included)",
            "Pacman    : 1-3 / Tab Switch Repos/Mirrors/Wiki | Esc Back to main menu | q Quit",
            "Tweaks    : j/k Module | Enter Details (planned modules, write-free) | Esc Menu",
            "Repos     : Space/e Toggle  | K/J Reorder  | m Mirrorlist | r Rate | s/S Save/Sync",
            "Mirrors   : h/l Switch file | b Benchmark  | w Rewrite ranked top-N",
            "Wiki      : f Fetch live    | Space Select | a All/Unadded | / Filter | I Safe-Add",
            "Logs      : j/k Scroll      | r New nerd quip",
        ])

# Backwards-compatible alias for the pre-refactor monolith name.
ArchCtlTUI = ArchctlInteractiveCursesController

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Curses colour palette and reusable modal widgets (popups, prompts, selectors)."""

import curses
from typing import Any, List, Optional

class ArchctlCursesColorPalette:
    DEFAULT, HEADER, TAB_ACT, TAB_INACT, OK, WARN, ERR, DIM, SEL, ACCENT = range(1, 11)


def init_curses_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    pairs = [
        (ArchctlCursesColorPalette.DEFAULT, -1, -1), (ArchctlCursesColorPalette.HEADER, curses.COLOR_BLACK, curses.COLOR_CYAN),
        (ArchctlCursesColorPalette.TAB_ACT, curses.COLOR_BLACK, curses.COLOR_GREEN), (ArchctlCursesColorPalette.TAB_INACT, curses.COLOR_CYAN, -1),
        (ArchctlCursesColorPalette.OK, curses.COLOR_GREEN, -1), (ArchctlCursesColorPalette.WARN, curses.COLOR_YELLOW, -1),
        (ArchctlCursesColorPalette.ERR, curses.COLOR_RED, -1), (ArchctlCursesColorPalette.DIM, curses.COLOR_WHITE, -1),
        (ArchctlCursesColorPalette.SEL, curses.COLOR_BLACK, curses.COLOR_WHITE), (ArchctlCursesColorPalette.ACCENT, curses.COLOR_MAGENTA, -1),
    ]
    for idx, fg, bg in pairs:
        curses.init_pair(idx, fg, bg)


def safe_addstr(win: Any, y: int, x: int, text: str, attr: int = 0) -> None:
    """Clip-safe curses addnstr preventing boundary crashes."""
    h, w = win.getmaxyx()
    avail = w - x - (1 if y == h - 1 else 0)
    if 0 <= y < h and x < w and avail > 0:
        try:
            win.addnstr(y, x, text, avail, attr)
        except curses.error:
            pass


def draw_popup_box(stdscr: Any, title: str, lines: List[str], wait_key: bool = True) -> None:
    """Scrollable centered modal dialog."""
    h, w = stdscr.getmaxyx()
    bw, bh = min(max(w - 8, 40), 92), min(max(h - 6, 10), len(lines) + 4)
    win = curses.newwin(bh, bw, max(1, (h - bh) // 2), max(1, (w - bw) // 2))
    win.keypad(True)
    sc, ih = 0, bh - 3
    while True:
        win.erase()
        win.box()
        safe_addstr(win, 0, 2, f" {title} ", curses.color_pair(ArchctlCursesColorPalette.ACCENT) | curses.A_BOLD)
        for i in range(ih):
            if sc + i < len(lines):
                safe_addstr(win, 1 + i, 2, lines[sc + i][: bw - 4])
        safe_addstr(win, bh - 1, 2, "[j/k: scroll | Enter/q/Esc: close]"[: bw - 4], curses.color_pair(ArchctlCursesColorPalette.DIM))
        win.refresh()
        if not wait_key:
            return
        ch = win.getch()
        if ch in (10, 13, 27, ord("q"), ord(" ")):
            break
        if ch in (curses.KEY_DOWN, ord("j")) and sc + ih < len(lines):
            sc += 1
        elif ch in (curses.KEY_UP, ord("k")) and sc > 0:
            sc -= 1


def prompt_input(stdscr: Any, prompt: str, initial: str = "") -> Optional[str]:
    """Bottom-bar text input widget (Esc cancels)."""
    h, w = stdscr.getmaxyx()
    curses.echo()
    curses.curs_set(1)
    buf = initial
    while True:
        safe_addstr(stdscr, h - 1, 0, " " * (w - 1), curses.color_pair(ArchctlCursesColorPalette.HEADER))
        safe_addstr(stdscr, h - 1, 1, f"{prompt}: {buf}", curses.color_pair(ArchctlCursesColorPalette.HEADER) | curses.A_BOLD)
        stdscr.refresh()
        ch = stdscr.getch()
        if ch == 27:
            curses.noecho(); curses.curs_set(0)
            return None
        if ch in (10, 13):
            curses.noecho(); curses.curs_set(0)
            return buf
        if ch in (curses.KEY_BACKSPACE, 127, 8):
            buf = buf[:-1]
        elif 32 <= ch <= 126:
            buf += chr(ch)


def select_from_list(stdscr: Any, title: str, items: List[str]) -> Optional[int]:
    """Modal single-item selector menu."""
    if not items:
        return None
    h, w = stdscr.getmaxyx()
    bw, bh = min(max(w - 10, 48), 88), min(max(h - 6, 8), len(items) + 4)
    win = curses.newwin(bh, bw, max(1, (h - bh) // 2), max(1, (w - bw) // 2))
    win.keypad(True)
    cur, sc, ih = 0, 0, bh - 3
    while True:
        win.erase()
        win.box()
        safe_addstr(win, 0, 2, f" {title} ", curses.color_pair(ArchctlCursesColorPalette.ACCENT) | curses.A_BOLD)
        sc = min(sc, cur) if cur < sc else max(sc, cur - ih + 1)
        for i in range(ih):
            if sc + i < len(items):
                attr = curses.color_pair(ArchctlCursesColorPalette.SEL) if (sc + i) == cur else 0
                safe_addstr(win, 1 + i, 2, items[sc + i][: bw - 4].ljust(bw - 4), attr)
        safe_addstr(win, bh - 1, 2, "[Enter: select | q/Esc: cancel]", curses.color_pair(ArchctlCursesColorPalette.DIM))
        win.refresh()
        ch = win.getch()
        if ch in (27, ord("q")):
            return None
        if ch in (10, 13):
            return cur
        if ch in (curses.KEY_DOWN, ord("j")) and cur < len(items) - 1:
            cur += 1
        elif ch in (curses.KEY_UP, ord("k")) and cur > 0:
            cur -= 1

# Backwards-compatible alias for the pre-refactor monolith name.
CursesColors = ArchctlCursesColorPalette

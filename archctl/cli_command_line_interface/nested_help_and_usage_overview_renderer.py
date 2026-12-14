#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Terminal capability detection plus the nested --help / --usage overviews."""

import os
import shutil
import sys
from dataclasses import dataclass

from archctl.core_configuration_logging_and_paths.application_constants import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_PACMAN_CONF,
)
from archctl.core_configuration_logging_and_paths.xdg_config_and_data_directory_paths import (
    xdg_config_dir,
    xdg_data_dir,
)

@dataclass
class ArchctlTerminalCapabilities:
    """struct ArchctlTerminalCapabilities - Detected terminal color and Unicode capabilities."""
    color: bool
    unicode: bool


def detect_term_caps(force_ascii: bool = False, no_color: bool = False) -> ArchctlTerminalCapabilities:
    """
    detect_term_caps() - Probe stdout TTY, TERM, LANG, and NO_COLOR
    @force_ascii: Force ASCII box-drawing characters
    @no_color: Suppress ANSI SGR color sequences

    Gracefully degrades on raw Linux VTs (TERM=linux), dumb terminals, or pipes.
    Return: ArchctlTerminalCapabilities struct.
    """
    term = os.environ.get("TERM", "").lower()
    lang = (os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower()
    tty = sys.stdout.isatty()
    dumb = term in ("", "dumb")
    return ArchctlTerminalCapabilities(
        color=(not no_color and not os.environ.get("NO_COLOR") and tty and not dumb),
        unicode=(not force_ascii and not dumb and term != "linux" and ("utf-8" in lang or "utf8" in lang or tty)),
    )


def ansi(caps: ArchctlTerminalCapabilities, code: str) -> str:
    """Return ANSI SGR sequence if terminal color is enabled."""
    return f"\033[{code}m" if caps.color else ""


def render_nested_help(caps: ArchctlTerminalCapabilities) -> str:
    """
    render_nested_help() - Render colorful nested CLI & TUI usage overview
    @caps: Terminal capability descriptor
    Return: Formatted help string with automatic Unicode -> ASCII fallback.
    """
    r, b, d = ansi(caps, "0"), ansi(caps, "1"), ansi(caps, "2")
    cy, bl, gr, yl, mg = ansi(caps, "1;36"), ansi(caps, "1;34"), ansi(caps, "1;32"), ansi(caps, "1;33"), ansi(caps, "1;35")

    if caps.unicode:
        tl, tr, blc, br, hz, vt = "╭", "╮", "╰", "╯", "─", "│"
        bm, be, ar, bu = "├─", "└─", "▸", "•"
        ico = "󰣇 " if os.environ.get("NERD_FONTS") else "▲ "
    else:
        tl, tr, blc, br, hz, vt = "+", "+", "+", "+", "-", "|"
        bm, be, ar, bu = "|-", "`-", ">", "*"
        ico = "/\\ "

    w = min(max(shutil.get_terminal_size((84, 24)).columns, 68), 94)
    in_w = w - 2
    box = lambda txt, raw: f"{cy}{vt}{r}{txt}{' ' * max(0, in_w - len(raw))}{cy}{vt}{r}"
    t1 = f" {ico}{APP_NAME} v{APP_VERSION} -- Arch Linux System Control & Pacman Repo Suite "
    t2 = ' "Talk is cheap. Show me the /etc/pacman.conf." -- Kernel-style TUI '

    lines = [
        f"{cy}{tl}{hz * in_w}{tr}{r}",
        box(f"{b}{cy}{t1}{r}", t1),
        box(f"{d}{t2}{r}", t2),
        f"{cy}{blc}{hz * in_w}{br}{r}", "",
        f"{b}{yl}USAGE{r}",
        f"  {gr}{APP_NAME}{r} [GLOBAL FLAGS] [COMMAND [SUBARGS]]  {d}(no args = launch TUI){r}", "",
        f"{b}{yl}NESTED COMMAND OVERVIEW{r}",
        f"{cy}{APP_NAME}{r}",
        f" {bm} {b}{gr}tui{r}                        Interactive keyboard curses TUI {d}(default; main menu first){r}",
        f" {bm} {b}{gr}pacman{r}                     Pacman section: repository management lives here",
        f" {vt}   {bm} {bl}pacman repos|mirrors|wiki|keys{d}  Same subcommands as the legacy top-level spellings below{r}",
        f" {bm} {b}{gr}repos{r}                      Manage /etc/pacman.conf stanzas {d}(legacy spelling of `pacman repos`){r}",
        f" {vt}   {bm} {bl}list{r}                 Show priority order, state & Server/Include",
        f" {vt}   {bm} {bl}toggle <repo>{r}        Comment out or uncomment repository block",
        f" {vt}   {bm} {bl}move <repo> <pos>{r}    Reorder priority (<index> | up | down)",
        f" {vt}   {bm} {bl}add <name> …{r}         Add a canonical stanza (--server/--include/--key-id/--trust-key)",
        f" {vt}   {be} {bl}normalize [--check]{r}   Standardise Name/Desc/KeyID headers & 'Key = value' spacing",
        f" {bm} {b}{gr}mirrors{r}                    Discover, speed-rate & convert mirrorlists",
        f" {vt}   {bm} {bl}list{r}                 List /etc/pacman.d/*mirrorlist* files",
        f" {vt}   {bm} {bl}rank <file>{r}          Benchmark mirrors (ms + MiB/s) & rewrite top N",
        f" {vt}   {be} {bl}convert <repo>{r}       Replace Server= with Include= via mirrorlist pkg",
        f" {bm} {b}{gr}wiki{r}                       Arch Wiki Unofficial User Repositories engine",
        f" {vt}   {bm} {bl}fetch{r}                Scrape ?action=raw & update XDG JSON cache",
        f" {vt}   {bm} {bl}list [--all]{r}         List parsed repos missing from pacman.conf",
        f" {vt}   {be} {bl}add <name...>{r}        Import keys/keyrings/mirrors, append & pacman -Sy",
        f" {vt}                             {d}   (auto-comments out any repo that fails sync!){r}",
        f" {bm} {b}{gr}keys{r}                       PGP key trust for third-party repos",
        f" {vt}   {be} {bl}trust <keyid...>{r}     pacman-key --recv-keys + --lsign-key (the ArchZFS dance)",
        f" {bm} {b}{gr}tweaks{r}                    System tweaks: sysctl is live, the rest are roadmap",
        f" {vt}   {bm} {bl}list | show <slug>{r}  sysctl, makepkg.conf, kernel cmdline, modprobe, GPU, GRUB/Limine",
        f" {vt}   {be} {bl}sysctl list|show|set{r} Read persistent vs live, preview diff, validated write",
        f" {be} {b}{gr}logs{r}                      Audit trail on disk (the TUI shows this session)",
        f"     {be} {bl}tail [N] | path{r}      Last N log lines, or the log + rotated archive paths", "",
        f"{b}{yl}GLOBAL FLAGS{r}",
        *[f"  {mg}{k:<22}{r} {v}" for k, v in [
            ("-h, --help", "Show this nested colorful help overview and exit"),
            ("--usage", "Pocket synopsis: usage line, commands & examples (start here, LLM or human)"),
            ("-c, --config <path>", f"Target pacman.conf (default: {DEFAULT_PACMAN_CONF})"),
            ("--wiki-file <path>", "Load raw MediaWiki source from file instead of HTTPS"),
            ("--dry-run", "Simulate privileged writes & pacman calls safely"),
            ("--no-color", "Disable ANSI colors (also respects NO_COLOR env var)"),
            ("--ascii", "Force pure ASCII borders (auto on TERM=linux/dumb)"),
            ("-V, --version", "Print version and Arch Chad CPU feature level"),
        ]], "",
        f"{b}{yl}TUI KEYBINDINGS{r}",
        *[f"  {cy}{ar} {b}{k:<22}{r} {v}" for k, v in [
            ("Main menu", "Enter on: Pacman | System Tweaks | Logs & About | Quit"),
            ("1-3 / Tab", "In Pacman: switch tabs [1] Repos [2] Mirrors [3] Wiki; Esc = main menu"),
            ("j/k or Up/Down", "Navigate lists (vim keys supported everywhere, btw)"),
            ("Space / e", "Toggle repo enable/disable (Repos) or multi-select (Wiki)"),
            ("K/J or u/d", "Move repository priority up / down in pacman.conf"),
            ("N", "Normalise repo stanzas to the standard Name/Desc/KeyID header"),
            ("m / r", "Find mirrorlist pkg -> Include= (m), or jump to Rater (r)"),
            ("f / a / / / I", "Fetch Wiki (f), All/Unadded (a), Filter (/), Safe-Add (I)"),
            ("b / w / s / S", "Benchmark (b), Write mirrors (w), Save (s), Save+Sync (S)"),
            ("Tweaks > sysctl", "j/k parameter, e edit (diff preview), a all/live, r refresh"),
            ("? / q", "Inline help popup (?) or quit (q)"),
        ]], "",
        f"{b}{yl}XDG PERSISTENT DATA{r}",
        f"  {bu} Config: {d}{xdg_config_dir() / 'config.json'}{r}   {bu} Cache: {d}{xdg_data_dir() / 'unofficial_repos.json'}{r}",
        f"{d}Disclaimer: Unofficial repos are not vetted by Arch devs. 'If it breaks, you keep both pieces.'{r}",
    ]
    return "\n".join(lines)


def render_usage_overview(caps: ArchctlTerminalCapabilities) -> str:
    """
    render_usage_overview() - Pocket-sized synopsis shown by --usage.

    Deliberately plainer than render_nested_help(): one terminal screen, no
    box-drawing gymnastics, safe to pipe into a file, a README, or an LLM's
    context window. Everything here is also in --help, just with more confetti.
    """
    r, b, d = ansi(caps, "0"), ansi(caps, "1"), ansi(caps, "2")
    gr, cy = ansi(caps, "1;32"), ansi(caps, "1;36")
    lines = [
        f"{b}{cy}{APP_NAME} v{APP_VERSION}{r} -- Arch Linux system control, repo & tweak TUI suite",
        ' "Talk is cheap. Show me the /etc/pacman.conf."',
        "",
        f"{b}USAGE{r}",
        f"  {gr}{APP_NAME}{r} [GLOBAL FLAGS] [COMMAND [SUBARGS]]",
        f"  {gr}{APP_NAME}{r} --help | -h        Full nested help (this is --usage's louder sibling)",
        f"  {gr}{APP_NAME}{r} --usage            This synopsis",
        f"  {gr}{APP_NAME}{r} -V | --version     Version + detected x86-64-vN CPU level",
        f"  (no arguments)        Launch the interactive TUI: main menu first, Pacman inside it",
        "",
        f"{b}COMMANDS{r}  (global flags go BEFORE the command, e.g. `archctl --dry-run repos list`)",
        f"  {gr}tui{r}                       Interactive TUI (default)",
        f"  {gr}pacman repos{r}             list | toggle <repo> | move <repo> <pos|up|down> | add <name> … | normalize [--check|--yes]",
        f"  {gr}pacman mirrors{r}           list | rank <file> | convert <repo>",
        f"  {gr}pacman wiki{r}              fetch | list [--all] | add <name...>  (safe, 1-by-1 sync-tested)",
        f"  {gr}pacman keys{r}              trust <keyid...>  (receive from keyservers + locally sign)",
        f"  {gr}repos|mirrors|wiki|keys{r}  Legacy top-level spellings of the pacman commands (still work)",
        f"  {gr}tweaks{r}                    list | show <slug> | sysctl list|show <key>|set <key> <value>",
        f"  {gr}logs{r}                      tail [N] | path  (audit trail incl. rotated archives)",
        "",
        f"{b}GLOBAL FLAGS{r}",
        "  -c, --config <path>   pacman.conf to edit (default: /etc/pacman.conf)",
        "  --wiki-file <path>    Parse Arch Wiki raw markup from a local file instead of HTTPS",
        "  --dry-run             Simulate privileged writes/pacman calls; touch nothing",
        "  --no-color | --ascii  Plain output for pipes, logs, and dramatic terminals alike",
        "",
        f"{b}EXAMPLES{r}",
        f"  {APP_NAME} repos list",
        f"  {APP_NAME} pacman repos toggle extra-testing",
        f"  {APP_NAME} pacman repos normalize --check",
        f"  {APP_NAME} --dry-run pacman wiki add chaotic-aur",
        f"  {APP_NAME} tweaks list",
        f"  {APP_NAME} tweaks sysctl list --drift",
        "",
        f"{b}FOR DEVELOPERS (HUMAN OR LLM){r}",
        "  Docs: README.md links into docs/ (architecture, CLI reference, testing, roadmap).",
        "  Run tests: python3 -m unittest discover -s tests -v",
        "  Golden rules: verbose names, backup before write, --dry-run always works,",
        "  and a 'planned' tweak module writes nothing until it has tests. See",
        "  docs/developer-guide-for-humans-and-llms.md and TODO.md before hacking.",
        "",
        f"{d}State lives in XDG dirs. Unofficial repos are not vetted by Arch devs.{r}",
    ]
    return "\n".join(lines)

# Backwards-compatible alias for the pre-refactor monolith name.
TermCaps = ArchctlTerminalCapabilities

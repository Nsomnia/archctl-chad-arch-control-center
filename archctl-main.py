#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
#
# archctl - Arch Linux System Control & Pacman Repository TUI Suite
#
# "Talk is cheap. Show me the PKGBUILD." -- Linus Torvalds (if he ran btwOS)
#
# Monolithic starting module for archctl (ready to split into a package):
#   1. Configuration, XDG paths & audit logging
#   2. Terminal capability detection & colorful nested Unicode/ASCII help
#   3. Privilege escalation, CPU microarch probe & atomic system writer
#   4. /etc/pacman.conf parser, mutator (reorder/toggle/Include) & serializer
#   5. Mirrorlist discovery, concurrent HTTP speed rater & ranked rewriter
#   6. Dynamic Arch Wiki Unofficial User Repositories scraper & XDG cache
#   7. PGP key / -keyring / -mirrorlist provisioner & safe 1-by-1 syncer
#   8. Curses TUI primitives & 4-tab keyboard-navigable controller
#   9. CLI subcommand dispatcher & entrypoint

from __future__ import annotations

import argparse
import concurrent.futures
import curses
import datetime
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple


# /* =========================================================================
#  * SECTION 1: CORE CONFIGURATION, XDG PATHS, CONSTANTS & AUDIT LOGGING
#  * ========================================================================= */

APP_NAME = "archctl"
APP_VERSION = "0.1.0-btw"
WIKI_RAW_URL = "https://wiki.archlinux.org/title/Unofficial_user_repositories?action=raw"
DEFAULT_PACMAN_CONF = Path("/etc/pacman.conf")
DEFAULT_PACMAN_DIR = Path("/etc/pacman.d")
DEFAULT_KEYSERVERS = [
    "hkps://keyserver.ubuntu.com",
    "hkps://keys.openpgp.org",
    "hkps://pgp.mit.edu",
]
OFFICIAL_REPOS = {
    "core", "core-testing", "extra", "extra-testing",
    "multilib", "multilib-testing", "gnome-unstable", "kde-unstable",
}
NERD_QUIPS = [
    "I use Arch, btw. (Your /etc/pacman.conf is silently judging you.)",
    "Linus Torvalds: 'Don't break userspace.' Pacman: 'Hold my -Syu.'",
    "Virgin PPA enjoyer vs. Chad unofficial binary repo connoisseur.",
    "LTT Segway: Just like this mirrorlist, our sponsor never drops packets!",
    "With great AUR power comes great partial-upgrade responsibility.",
    "Kernel panic? Relax, it's probably just an untrusted PGP key.",
    "Dropping slow mirrors like Linus Sebastian drops prototype Xeons.",
    "RTFM? We scraped the Arch Wiki dynamically so you don't have to.",
]


def xdg_config_dir() -> Path:
    """
    xdg_config_dir() - Resolve $XDG_CONFIG_HOME/archctl directory
    Return: Created Path for persistent user settings.
    """
    p = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def xdg_data_dir() -> Path:
    """
    xdg_data_dir() - Resolve $XDG_DATA_HOME/archctl directory
    Return: Created Path for wiki cache, logs, and config backups.
    """
    p = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME
    (p / "backups").mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class AppConfig:
    """
    struct AppConfig - Persistent user settings stored in XDG config
    @pacman_conf: Target pacman.conf path
    @mirror_timeout_sec: Per-mirror HTTP probe timeout
    @mirror_sample_kb: Payload cap in KiB during throughput probes
    @mirror_threads: Concurrent worker threads for mirror benchmarking
    @mirror_keep_top: Top N reachable mirrors uncommented on rewrite
    @https_only_mirrors: Skip insecure plain-HTTP mirrors during ranking
    @auto_backup: Snapshot /etc/pacman* files before overwriting
    @keyservers: Ordered HKPS keyservers for pacman-key --recv-keys
    """
    pacman_conf: str = str(DEFAULT_PACMAN_CONF)
    mirror_timeout_sec: float = 5.0
    mirror_sample_kb: int = 1024
    mirror_threads: int = 8
    mirror_keep_top: int = 10
    https_only_mirrors: bool = True
    auto_backup: bool = True
    keyservers: List[str] = field(default_factory=lambda: list(DEFAULT_KEYSERVERS))

    @classmethod
    def load(cls) -> "AppConfig":
        """Load JSON config from XDG config dir, writing defaults if missing."""
        f = xdg_config_dir() / "config.json"
        if not f.exists():
            cfg = cls()
            cfg.save()
            return cfg
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        except Exception:
            return cls()

    def save(self) -> None:
        """Persist settings to $XDG_CONFIG_HOME/archctl/config.json."""
        (xdg_config_dir() / "config.json").write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


class ActionLogger:
    """
    class ActionLogger - In-memory ring buffer + disk audit trail
    """

    def __init__(self) -> None:
        self.log_path = xdg_data_dir() / "archctl.log"
        self.entries: List[str] = []

    def log(self, level: str, msg: str) -> None:
        """Append timestamped log record to buffer and XDG log file."""
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] [{level:<4}] {msg}"
        self.entries = (self.entries + [line])[-500:]
        try:
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {line}\n")
        except OSError:
            pass


# /* =========================================================================
#  * SECTION 2: TERMINAL CAPABILITIES & COLORFUL NESTED CLI HELP OVERVIEW
#  * ========================================================================= */

@dataclass
class TermCaps:
    """struct TermCaps - Detected terminal color and Unicode capabilities."""
    color: bool
    unicode: bool


def detect_term_caps(force_ascii: bool = False, no_color: bool = False) -> TermCaps:
    """
    detect_term_caps() - Probe stdout TTY, TERM, LANG, and NO_COLOR
    @force_ascii: Force ASCII box-drawing characters
    @no_color: Suppress ANSI SGR color sequences

    Gracefully degrades on raw Linux VTs (TERM=linux), dumb terminals, or pipes.
    Return: TermCaps struct.
    """
    term = os.environ.get("TERM", "").lower()
    lang = (os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower()
    tty = sys.stdout.isatty()
    dumb = term in ("", "dumb")
    return TermCaps(
        color=(not no_color and not os.environ.get("NO_COLOR") and tty and not dumb),
        unicode=(not force_ascii and not dumb and term != "linux" and ("utf-8" in lang or "utf8" in lang or tty)),
    )


def ansi(caps: TermCaps, code: str) -> str:
    """Return ANSI SGR sequence if terminal color is enabled."""
    return f"\033[{code}m" if caps.color else ""


def render_nested_help(caps: TermCaps) -> str:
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
        f" {bm} {b}{gr}tui{r}                        Interactive keyboard curses TUI {d}(default){r}",
        f" {bm} {b}{gr}repos{r}                      Manage /etc/pacman.conf stanzas",
        f" {vt}   {bm} {bl}list{r}                 Show priority order, state & Server/Include",
        f" {vt}   {bm} {bl}toggle <repo>{r}        Comment out or uncomment repository block",
        f" {vt}   {be} {bl}move <repo> <pos>{r}    Reorder priority (<index> | up | down)",
        f" {bm} {b}{gr}mirrors{r}                    Discover, speed-rate & convert mirrorlists",
        f" {vt}   {bm} {bl}list{r}                 List /etc/pacman.d/*mirrorlist* files",
        f" {vt}   {bm} {bl}rank <file>{r}          Benchmark mirrors (ms + MiB/s) & rewrite top N",
        f" {vt}   {be} {bl}convert <repo>{r}       Replace Server= with Include= via mirrorlist pkg",
        f" {be} {b}{gr}wiki{r}                       Arch Wiki Unofficial User Repositories engine",
        f"     {bm} {bl}fetch{r}                Scrape ?action=raw & update XDG JSON cache",
        f"     {bm} {bl}list [--all]{r}         List parsed repos missing from pacman.conf",
        f"     {be} {bl}add <name...>{r}        Import keys/keyrings/mirrors, append & pacman -Sy",
        f"                          {d}   (auto-comments out any repo that fails sync!){r}", "",
        f"{b}{yl}GLOBAL FLAGS{r}",
        *[f"  {mg}{k:<22}{r} {v}" for k, v in [
            ("-h, --help", "Show this nested colorful help overview and exit"),
            ("-c, --config <path>", f"Target pacman.conf (default: {DEFAULT_PACMAN_CONF})"),
            ("--wiki-file <path>", "Load raw MediaWiki source from file instead of HTTPS"),
            ("--dry-run", "Simulate privileged writes & pacman calls safely"),
            ("--no-color", "Disable ANSI colors (also respects NO_COLOR env var)"),
            ("--ascii", "Force pure ASCII borders (auto on TERM=linux/dumb)"),
            ("-V, --version", "Print version and Arch Chad CPU feature level"),
        ]], "",
        f"{b}{yl}TUI KEYBINDINGS{r}",
        *[f"  {cy}{ar} {b}{k:<22}{r} {v}" for k, v in [
            ("1-4 / Tab", "Switch tabs: [1] Repos [2] Mirrors [3] Wiki [4] Sysctl/Log"),
            ("j/k or Up/Down", "Navigate lists (vim keys supported everywhere, btw)"),
            ("Space / e", "Toggle repo enable/disable (Repos) or multi-select (Wiki)"),
            ("K/J or u/d", "Move repository priority up / down in pacman.conf"),
            ("m / r", "Find mirrorlist pkg -> Include= (m), or jump to Rater (r)"),
            ("f / a / / / I", "Fetch Wiki (f), All/Unadded (a), Filter (/), Safe-Add (I)"),
            ("b / w / s / S", "Benchmark (b), Write mirrors (w), Save (s), Save+Sync (S)"),
            ("? / q", "Inline help popup (?) or quit (q)"),
        ]], "",
        f"{b}{yl}XDG PERSISTENT DATA{r}",
        f"  {bu} Config: {d}{xdg_config_dir() / 'config.json'}{r}   {bu} Cache: {d}{xdg_data_dir() / 'unofficial_repos.json'}{r}",
        f"{d}Disclaimer: Unofficial repos are not vetted by Arch devs. 'If it breaks, you keep both pieces.'{r}",
    ]
    return "\n".join(lines)


# /* =========================================================================
#  * SECTION 3: SYSTEM PROBES, PRIVILEGE ESCALATION & ATOMIC FILE WRITER
#  * ========================================================================= */

def detect_x86_64_level() -> str:
    """
    detect_x86_64_level() - Probe /proc/cpuinfo flags for x86-64-vN level
    Return: 'v4', 'v3', 'v2', or 'v1'.
    """
    flags = set()
    try:
        for ln in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.startswith("flags"):
                flags.update(ln.split(":", 1)[1].split())
                break
    except OSError:
        return "v3"
    v2 = {"cx16", "lahf_lm", "popcnt", "sse4_1", "sse4_2", "ssse3"}
    v3 = v2 | {"avx", "avx2", "bmi1", "bmi2", "f16c", "fma", "abm", "movbe", "xsave"}
    v4 = v3 | {"avx512f", "avx512bw", "avx512cd", "avx512dq", "avx512vl"}
    return "v4" if v4 <= flags else ("v3" if v3 <= flags else ("v2" if v2 <= flags else "v1"))


def detect_host_arch() -> str:
    """Return host machine architecture for pacman $arch substitution."""
    return os.uname().machine


def find_priv_esc() -> Optional[str]:
    """Locate sudo/doas/pkexec when not running as UID 0."""
    if os.geteuid() == 0:
        return None
    return next((t for t in ("sudo", "doas", "pkexec") if shutil.which(t)), None)


class SysRunner:
    """
    class SysRunner - Safe subprocess executor & atomic privileged writer
    """

    def __init__(self, logger: ActionLogger, dry_run: bool = False) -> None:
        self.logger = logger
        self.dry_run = dry_run
        self.priv_tool = find_priv_esc()

    def run(
        self,
        cmd: List[str],
        need_root: bool = False,
        stdin_bytes: Optional[bytes] = None,
        timeout: int = 120,
    ) -> Tuple[int, str, str]:
        """
        SysRunner.run() - Execute command with privilege escalation if needed
        @cmd: Argument vector
        @need_root: Prepend sudo/doas/pkexec if euid != 0
        @stdin_bytes: Optional bytes fed to stdin
        @timeout: Timeout in seconds
        Return: (exit_code, stdout, stderr).
        """
        full = ([self.priv_tool] + cmd) if (need_root and os.geteuid() != 0 and self.priv_tool) else cmd
        if self.dry_run and need_root:
            self.logger.log("INFO", f"[DRY-RUN] {' '.join(full)}")
            return 0, f"[dry-run] {' '.join(full)}", ""
        try:
            p = subprocess.run(full, input=stdin_bytes, capture_output=True, timeout=timeout)
            out, err = p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
            self.logger.log("OK" if p.returncode == 0 else "WARN", f"rc={p.returncode}: {' '.join(full)}")
            return p.returncode, out, err
        except subprocess.TimeoutExpired:
            self.logger.log("ERR", f"timeout({timeout}s): {' '.join(full)}")
            return 124, "", f"Timed out after {timeout}s"
        except OSError as exc:
            self.logger.log("ERR", f"exec error ({exc}): {' '.join(full)}")
            return 127, "", str(exc)

    def write_system_file(self, target: Path, content: str, backup: bool = True) -> Tuple[bool, str]:
        """
        SysRunner.write_system_file() - Backup & atomically write system config
        @target: Destination file path
        @content: Complete file payload
        @backup: Copy prior file to $XDG_DATA_HOME/archctl/backups first
        Return: (success, message).
        """
        if backup and target.exists():
            ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            bkp = xdg_data_dir() / "backups" / f"{target.name}.{ts}.bak"
            try:
                shutil.copy2(target, bkp)
                self.logger.log("INFO", f"Backup: {target} -> {bkp}")
            except OSError as exc:
                self.logger.log("WARN", f"Backup failed: {exc}")

        if self.dry_run:
            return True, f"[dry-run] Saved {target}"

        if os.access(target if target.exists() else target.parent, os.W_OK):
            try:
                tmp = target.with_suffix(target.suffix + ".archctl.tmp")
                tmp.write_text(content, encoding="utf-8")
                os.replace(tmp, target)
                self.logger.log("OK", f"Wrote {target}")
                return True, f"Saved {target}"
            except OSError as exc:
                return False, f"Write failed: {exc}"

        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as tf:
            tf.write(content)
            tmp_path = tf.name
        try:
            rc, _, err = self.run(["install", "-Dm644", tmp_path, str(target)], need_root=True, timeout=30)
            return (True, f"Saved {target} (privileged)") if rc == 0 else (False, f"Write failed (rc={rc}): {err.strip()}")
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


# /* =========================================================================
#  * SECTION 4: /etc/pacman.conf PARSER, MUTATOR & SERIALIZER
#  * ========================================================================= */

@dataclass
class RepoStanza:
    """
    struct RepoStanza - Repository block inside /etc/pacman.conf
    @name: Section name (without brackets)
    @enabled: True for [repo], False for commented #[repo]
    @lines: Raw stanza lines
    @leading_comments: Comments/blanks preserved immediately above stanza
    @fail_reason: Optional auto-disable diagnostic string
    """
    name: str
    enabled: bool
    lines: List[str] = field(default_factory=list)
    leading_comments: List[str] = field(default_factory=list)
    fail_reason: Optional[str] = None

    def directives(self) -> List[str]:
        """Extract directive lines without leading comment prefixes."""
        out = []
        for ln in self.lines[1:]:
            s = ln.lstrip("#").strip() if not self.enabled else ln.strip()
            if s and not s.startswith("#"):
                out.append(s)
        return out

    def servers(self) -> List[str]:
        """Return Server = values in this stanza."""
        return [d.split("=", 1)[1].strip() for d in self.directives() if re.match(r"^Server\s*=", d, re.I)]

    def includes(self) -> List[str]:
        """Return Include = mirrorlist paths in this stanza."""
        return [d.split("=", 1)[1].strip() for d in self.directives() if re.match(r"^Include\s*=", d, re.I)]

    def set_enabled(self, state: bool, reason: Optional[str] = None) -> None:
        """
        RepoStanza.set_enabled() - Comment out or uncomment repository stanza
        @state: Desired active state
        @reason: Recorded as '# [archctl] Auto-disabled: <reason>' when disabling
        """
        new_lines = []
        for ln in self.lines:
            if state:
                new_lines.append(ln[2:] if ln.startswith("# ") else (ln[1:] if ln.startswith("#") else ln))
            else:
                new_lines.append(ln if ln.lstrip().startswith("#") else "#" + ln)
        self.lines = new_lines
        self.enabled = state
        self.leading_comments = [c for c in self.leading_comments if "[archctl] Auto-disabled:" not in c]
        if state:
            self.fail_reason = None
        elif reason:
            self.fail_reason = reason
            self.leading_comments.append(f"# [archctl] Auto-disabled: {reason}")

    def replace_servers_with_include(self, include_path: str) -> bool:
        """
        RepoStanza.replace_servers_with_include() - Swap Server= for Include=
        @include_path: Path to mirrorlist file under /etc/pacman.d/
        Return: True if stanza updated.
        """
        pfx = "" if self.enabled else "#"
        out, replaced, has_inc = [self.lines[0]], False, False
        for ln in self.lines[1:]:
            raw = ln.lstrip("#").strip() if not self.enabled else ln.strip()
            if re.match(r"^Server\s*=", raw, re.I):
                if not replaced:
                    out.append(f"{pfx}Include = {include_path}")
                    replaced = True
                continue
            if re.match(r"^Include\s*=", raw, re.I) and raw.split("=", 1)[1].strip() == include_path:
                has_inc = True
            out.append(ln)
        if not replaced and not has_inc:
            out.append(f"{pfx}Include = {include_path}")
            replaced = True
        self.lines = out
        return replaced or has_inc


@dataclass
class PacmanConf:
    """struct PacmanConf - Structured in-memory pacman.conf representation."""
    options_lines: List[str] = field(default_factory=list)
    repos: List[RepoStanza] = field(default_factory=list)
    trailing_comments: List[str] = field(default_factory=list)

    def repo_names(self) -> set[str]:
        return {r.name.lower() for r in self.repos}

    def get_repo(self, name: str) -> Optional[RepoStanza]:
        t = name.lower()
        return next((r for r in self.repos if r.name.lower() == t), None)

    def move_repo(self, index: int, delta: int) -> int:
        """Shift repository priority up (-1) or down (+1)."""
        ni = index + delta
        if 0 <= index < len(self.repos) and 0 <= ni < len(self.repos):
            self.repos[index], self.repos[ni] = self.repos[ni], self.repos[index]
            return ni
        return index

    def add_stanza_block(self, stanza_text: str) -> List[RepoStanza]:
        """Parse INI stanza snippet and append any repos not yet present."""
        added = []
        for st in parse_pacman_conf(stanza_text).repos:
            if not st.leading_comments:
                st.leading_comments = [""]
            if self.get_repo(st.name) is None:
                self.repos.append(st)
                added.append(st)
        return added

    def serialize(self) -> str:
        """Render PacmanConf back to valid INI file text."""
        out = list(self.options_lines)
        for r in self.repos:
            out.extend(r.leading_comments)
            out.extend(r.lines)
        out.extend(self.trailing_comments)
        return "\n".join(out).rstrip("\n") + "\n"


# Stock /etc/pacman.conf ships this commented documentation example:
#   # Repository entries are of the format:
#   #       [repo-name]
#   #       Server = ServerName
#   #       Include = IncludePath
# It is prose illustrating the stanza format, not a repository. A commented
# header is therefore only treated as a disabled repo when its name is not a
# documentation placeholder and at least one following Server=/Include=
# directive carries a plausible URL/path value (e.g. /etc/pacman.d/mirrorlist
# or file:///home/custompkgs), rather than ServerName/IncludePath.
PLACEHOLDER_REPO_NAMES = frozenset({"repo-name", "reponame", "repo_name", "repository-name"})
PLACEHOLDER_DIRECTIVE_VALUES = frozenset({"servername", "includepath"})


def parse_pacman_conf(raw_text: str) -> PacmanConf:
    """
    parse_pacman_conf() - Parse pacman.conf preserving comments & #[repo] blocks
    @raw_text: Raw contents of /etc/pacman.conf
    Return: Populated PacmanConf instance. The stock "[repo-name]" documentation
    example is kept as a comment, never as a RepoStanza.
    """
    lines = raw_text.splitlines()
    opts, repos, pending = [], [], []
    in_opts, cur = False, None
    re_act = re.compile(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$")
    re_com = re.compile(r"^\s*#\s*\[([A-Za-z0-9._+-]+)\]\s*$")
    re_dir = re.compile(r"^\s*#\s*(?:Server|Include|SigLevel|Usage|CacheServer)\s*=", re.I)
    re_srv_inc = re.compile(r"^\s*#\s*(Server|Include)\s*=\s*(\S+)", re.I)

    for i, ln in enumerate(lines):
        st = ln.strip()
        ma, mc = re_act.match(ln), re_com.match(ln)
        is_com_repo = False
        if mc and mc.group(1).strip().lower() not in PLACEHOLDER_REPO_NAMES:
            # Scan this commented block's directives (stopping at the first
            # non-directive line) for a real Server/Include. SigLevel/Usage
            # may precede it, as in "#[custom]" followed by "#Server = ...".
            for k in range(i + 1, len(lines)):
                if not lines[k].strip():
                    continue
                if not re_dir.match(lines[k]):
                    break
                dm = re_srv_inc.match(lines[k])
                if dm and dm.group(2).lower() not in PLACEHOLDER_DIRECTIVE_VALUES and any(c in dm.group(2) for c in "/.:$"):
                    is_com_repo = True
                    break

        if ma:
            sec = ma.group(1).strip()
            if cur is not None:
                repos.append(cur)
                cur = None
            if sec == "options":
                in_opts, opts, pending = True, pending + [ln], []
            else:
                in_opts = False
                cur = RepoStanza(sec, True, [ln], pending)
                pending = []
        elif is_com_repo and mc:
            in_opts = False
            if cur is not None:
                repos.append(cur)
            reason = next((c.split("Auto-disabled:", 1)[1].strip() for c in pending if "[archctl] Auto-disabled:" in c), None)
            cur = RepoStanza(mc.group(1).strip(), False, [ln], pending, reason)
            pending = []
        elif in_opts:
            if st == "" or st.startswith("#"):
                pending.append(ln)
            else:
                opts.extend(pending + [ln])
                pending = []
        elif cur is not None:
            if cur.enabled:
                if st == "" or st.startswith("#"):
                    pending.append(ln)
                else:
                    cur.lines.extend(pending + [ln])
                    pending = []
            elif re_dir.match(ln):
                cur.lines.append(ln)
            else:
                repos.append(cur)
                cur = None
                pending.append(ln)
        else:
            pending.append(ln)

    if cur is not None:
        repos.append(cur)
    return PacmanConf(opts, repos, pending)


# /* =========================================================================
#  * SECTION 5: MIRRORLIST DISCOVERY, CONCURRENT SPEED RATER & REWRITER
#  * ========================================================================= */

@dataclass
class MirrorEntry:
    """struct MirrorEntry - Mirror URL and HTTP latency/throughput metrics."""
    url: str
    active: bool
    comment: str = ""
    latency_ms: float = 99999.0
    kbps: float = 0.0
    ok: bool = False
    error: str = ""


def discover_mirrorlist_files(pacman_dir: Path = DEFAULT_PACMAN_DIR) -> List[Path]:
    """Enumerate mirrorlist files in /etc/pacman.d/."""
    if not pacman_dir.exists():
        return []
    return [
        p for p in sorted(pacman_dir.iterdir())
        if p.is_file() and not p.name.endswith((".pacnew", ".pacsave", ".bak"))
        and ("mirrorlist" in p.name.lower() or p.name.endswith("-mirrors"))
    ]


def search_mirrorlist_packages(
    repo_name: str,
    runner: SysRunner,
    wiki_cache: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    """
    search_mirrorlist_packages() - Find local, sync-DB, or wiki mirrorlist pkgs
    @repo_name: Target repository stanza name
    @runner: SysRunner for pacman -Qq/-Qlq/-Ssq queries
    @wiki_cache: Optional serialized WikiRepo catalog
    Return: Ranked candidate list of dicts {source, name, path, action}.
    """
    cands, seen = [], set()
    rlow = repo_name.lower()

    for mf in discover_mirrorlist_files():
        if rlow in mf.name.lower() or mf.name == "mirrorlist":
            cands.append({"source": "local-file", "name": mf.name, "path": str(mf), "action": "include"})
            seen.add(str(mf))

    rc, out, _ = runner.run(["pacman", "-Qq"], timeout=10)
    if rc == 0:
        for pkg in out.splitlines():
            if "mirrorlist" in pkg.lower():
                rc2, ql, _ = runner.run(["pacman", "-Qlq", pkg], timeout=10)
                if rc2 == 0:
                    for fp in ql.splitlines():
                        if fp.startswith("/etc/pacman.d/") and fp not in seen:
                            cands.append({"source": "installed-pkg", "name": pkg, "path": fp, "action": "include"})
                            seen.add(fp)

    rc, out, _ = runner.run(["pacman", "-Ssq", "mirrorlist"], timeout=15)
    if rc == 0:
        for pkg in (s.strip() for s in out.splitlines() if s.strip()):
            if not any(c["name"] == pkg for c in cands):
                cands.append({"source": "sync-db", "name": pkg, "path": f"/etc/pacman.d/{pkg}", "action": "install-pkg"})

    if wiki_cache:
        for w in wiki_cache.values():
            if w.get("name", "").lower() == rlow or rlow in [s.lower() for s in w.get("stanzas", [])]:
                for mp in w.get("mirrorlist_pkgs", []):
                    if not any(c["name"] == mp for c in cands):
                        paths = w.get("mirrorlist_paths") or [f"/etc/pacman.d/{rlow}-mirrorlist"]
                        cands.append({"source": "wiki-pkg", "name": mp, "path": paths[0], "action": "install-pkg"})
                for mu in w.get("mirrorlist_urls", []):
                    cands.append({"source": "wiki-url", "name": f"{rlow}-mirrorlist", "path": f"/etc/pacman.d/{rlow}-mirrorlist", "url": mu, "action": "fetch-url"})

    cands.sort(key=lambda c: (0 if rlow in c["name"].lower() else 1, c["source"]))
    return cands


def parse_mirrorlist(raw_text: str) -> Tuple[List[str], List[MirrorEntry]]:
    """Parse pacman mirrorlist into header lines and MirrorEntry list."""
    header, entries, seen = [], [], False
    re_srv = re.compile(r"^\s*(#?)\s*Server\s*=\s*(\S+)(.*)$", re.I)
    for ln in raw_text.splitlines():
        m = re_srv.match(ln)
        if m:
            seen = True
            entries.append(MirrorEntry(url=m.group(2).strip(), active=(m.group(1) == ""), comment=m.group(3).strip()))
        elif not seen:
            header.append(ln)
    return header, entries


def resolve_probe_url(template_url: str, mirrorlist_name: str) -> str:
    """Substitute $repo and $arch to build a small .db probe URL."""
    low = mirrorlist_name.lower()
    if low == "mirrorlist":
        repo = "core"
    elif low.endswith("-mirrorlist"):
        repo = low[:-11]
    elif "archlinuxcn" in low:
        repo = "archlinuxcn"
    elif "alhp" in low:
        repo = f"core-x86-64-{detect_x86_64_level()}"
    else:
        repo = "core"
    return f"{template_url.replace('$repo', repo).replace('$arch', detect_host_arch()).rstrip('/')}/{repo}.db"


def benchmark_single_mirror(entry: MirrorEntry, mirrorlist_name: str, timeout_sec: float = 5.0, max_bytes: int = 1048576) -> MirrorEntry:
    """
    benchmark_single_mirror() - Measure TTFB latency & throughput of one mirror
    @entry: MirrorEntry to probe
    @mirrorlist_name: Filename for $repo resolution
    @timeout_sec: Network timeout
    @max_bytes: Sample byte cap
    Return: Updated MirrorEntry.
    """
    req = urllib.request.Request(resolve_probe_url(entry.url, mirrorlist_name), headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            if getattr(resp, "status", 200) >= 400:
                entry.ok, entry.error = False, f"HTTP {resp.status}"
                return entry
            chunk0 = resp.read(4096)
            entry.latency_ms = round((time.monotonic() - t0) * 1000.0, 1)
            total = len(chunk0)
            while total < max_bytes and (time.monotonic() - t0) <= timeout_sec:
                c = resp.read(65536)
                if not c:
                    break
                total += len(c)
            entry.kbps = round((total / 1024.0) / max(time.monotonic() - t0, 0.001), 1)
            entry.ok = total > 0
            if not entry.ok:
                entry.error = "Empty payload"
    except urllib.error.HTTPError as exc:
        entry.ok, entry.error = False, f"HTTP {exc.code}"
    except Exception as exc:
        entry.ok, entry.error = False, str(exc)[:48]
    return entry


def benchmark_mirrors(
    entries: List[MirrorEntry],
    mirrorlist_name: str,
    cfg: AppConfig,
    progress_cb: Optional[Callable[[int, int, MirrorEntry], None]] = None,
) -> List[MirrorEntry]:
    """Concurrently benchmark & rank mirrors fastest-first."""
    targets = [e for e in entries if not cfg.https_only_mirrors or e.url.lower().startswith("https://")]
    skipped = [e for e in entries if e not in targets]
    for s in skipped:
        s.ok, s.error = False, "Skipped (non-HTTPS)"

    results, done = [], 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=cfg.mirror_threads) as pool:
        futs = [pool.submit(benchmark_single_mirror, e, mirrorlist_name, cfg.mirror_timeout_sec, cfg.mirror_sample_kb * 1024) for e in targets]
        for fut in concurrent.futures.as_completed(futs):
            res = fut.result()
            results.append(res)
            done += 1
            if progress_cb:
                progress_cb(done, len(targets), res)

    results.sort(key=lambda m: (0 if m.ok else 1, -m.kbps, m.latency_ms))
    return results + skipped


def format_ranked_mirrorlist(mirrorlist_name: str, ranked: List[MirrorEntry], keep_top: int = 10) -> str:
    """Serialize ranked mirrors with top N enabled and metrics annotated."""
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "################################################################################",
        f"## {mirrorlist_name} -- Ranked by {APP_NAME} v{APP_VERSION} on {ts}",
        f"## Top {keep_top} fastest reachable mirrors enabled; slower/dead preserved.",
        "################################################################################", "",
    ]
    on = 0
    for m in ranked:
        if m.ok:
            spd = f"{m.kbps / 1024.0:.2f} MiB/s" if m.kbps >= 1024 else f"{m.kbps:.0f} KiB/s"
            pfx = "Server" if on < keep_top else "#Server"
            if on < keep_top:
                on += 1
            lines.append(f"{pfx} = {m.url}  # {spd} | {m.latency_ms:.0f} ms")
        else:
            lines.append(f"#Server = {m.url}  # [UNREACHABLE: {m.error}]")
    return "\n".join(lines) + "\n"


# /* =========================================================================
#  * SECTION 6: ARCH WIKI SCRAPER, MEDIAWIKI PARSER & XDG REPO CACHE
#  * ========================================================================= */

@dataclass
class WikiRepo:
    """struct WikiRepo - Parsed Arch Wiki unofficial repository entry."""
    name: str
    signed: bool
    maintainer: str = ""
    description: str = ""
    upstream_urls: List[str] = field(default_factory=list)
    key_ids: List[str] = field(default_factory=list)
    keyfiles: List[str] = field(default_factory=list)
    keyring_pkgs: List[str] = field(default_factory=list)
    keyring_urls: List[str] = field(default_factory=list)
    key_in_archlinux_keyring: bool = False
    mirrorlist_pkgs: List[str] = field(default_factory=list)
    mirrorlist_urls: List[str] = field(default_factory=list)
    mirrorlist_paths: List[str] = field(default_factory=list)
    conf_block: str = ""
    stanzas: List[str] = field(default_factory=list)
    deprecated: bool = False
    warnings: List[str] = field(default_factory=list)
    sync_status: str = "unadded"
    last_checked: str = ""
    last_error: str = ""


def strip_wiki_markup(s: str) -> str:
    """Convert MediaWiki templates/links into clean readable text."""
    s = re.sub(r"\{\{ic\|(?:1=)?(.*?)\}\}", r"`\1`", s)
    s = re.sub(r"\{\{AUR\|(.*?)\}\}", r"\1 (AUR)", s)
    s = re.sub(r"\{\{Pkg\|(.*?)\}\}", r"\1", s)
    s = re.sub(r"\{\{man\|[^|]+\|([^}]+)\}\}", r"\1", s)
    s = re.sub(r"\{\{Dead link\|[^}]*\}\}", "[dead link]", s)
    s = re.sub(r"\[(https?://\S+)\s+([^\]]+)\]", r"\2", s)
    s = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", s)
    return " ".join(re.sub(r"<[^>]+>|'{2,5}", "", s).split())


def extract_urls(s: str) -> List[str]:
    return re.findall(r"https?://[^\s\]\}|<>\"']+", s)


def github_blob_to_raw(url: str) -> str:
    m = re.match(r"^https?://github\.com/([^/]+)/([^/]+)/blob/(.+)$", url)
    return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}" if m else url


def parse_wiki_raw(raw_text: str) -> List[WikiRepo]:
    """
    parse_wiki_raw() - Parse Arch Wiki Unofficial_user_repositories?action=raw
    @raw_text: Raw MediaWiki markup

    Extracts Signed/Unsigned sections, {{bc|<nowiki>}} and indented stanzas,
    PGP key IDs/keyfiles/keyring packages, and mirrorlist packages/URLs.
    Return: List of WikiRepo structs.
    """
    repos: List[WikiRepo] = []
    sections = re.split(r"^==\s*(Signed|Unsigned)\s*==\s*$", raw_text, flags=re.M)
    for idx in range(1, len(sections), 2):
        signed = sections[idx].strip().lower() == "signed"
        entries = re.split(r"^===\s*(.+?)\s*===\s*$", sections[idx + 1], flags=re.M)
        for j in range(1, len(entries), 2):
            name, body = entries[j].strip(), entries[j + 1]
            r = WikiRepo(name=name, signed=signed)
            bcs = [m.strip() for m in re.findall(r"\{\{bc\|<nowiki>(.*?)</nowiki>\}\}", body, flags=re.S) if m.strip()]
            if bcs:
                r.conf_block = "\n\n".join(bcs)
            else:
                blks = re.findall(r"(?:^ [^\n]*\n?)+", body, flags=re.M)
                r.conf_block = "\n".join(
                    ln[1:] if ln.startswith(" ") else ln
                    for b in blks if "[" in b and ("Server" in b or "Include" in b)
                    for ln in b.splitlines()
                ).strip()
            r.stanzas = re.findall(r"^\s*\[([^\]]+)\]\s*$", r.conf_block, flags=re.M)

            for ls in (ln.strip() for ln in body.splitlines()):
                if re.search(r"'''Maintainer", ls, re.I):
                    r.maintainer = strip_wiki_markup(re.sub(r"^\*\s*'''Maintainers?:?'''\s*:?\s*", "", ls))
                elif re.search(r"'''Description", ls, re.I):
                    r.description = strip_wiki_markup(re.sub(r"^\*\s*'''Description:?'''\s*:?\s*", "", ls))
                elif re.search(r"'''(?:Upstream|Git|Website|Package)", ls, re.I):
                    r.upstream_urls.extend(extract_urls(ls))
                elif re.search(r"'''Key-ID", ls, re.I):
                    val = re.sub(r"^\*\s*'''Key-ID:?'''\s*:?\s*", "", ls)
                    if re.search(r"not\s+(?:needed|required)|archlinux[- ]keyring", val, re.I):
                        r.key_in_archlinux_keyring = True
                    for u in extract_urls(val):
                        if any(e in u.lower() for e in (".asc", ".gpg", ".key", "openpgpkey", "gpg.")) and not any(k in u for k in ("keyserver", "pgp.mit", "openpgp.org", "pgp.net")):
                            r.keyfiles.append(u)
                    fps = re.findall(r"(?:0x)?([0-9A-Fa-f]{40})\b", val)
                    cands = fps or (
                        re.findall(r"(?:search=|q=)(?:0x)?([0-9A-Fa-f]{8,40})", val)
                        + re.findall(r"(?:0x)?([0-9A-Fa-f]{8,40})\b", re.sub(r"https?://\S+", "", val))
                    )
                    for h in cands:
                        if len(h) in (8, 16, 40) and h.upper() not in r.key_ids:
                            r.key_ids.append(h.upper())
                    for kr in re.findall(r"([a-z0-9._-]+-keyring)\b", val, re.I):
                        if kr != "archlinux-keyring" and kr not in r.keyring_pkgs:
                            r.keyring_pkgs.append(kr)
                elif re.search(r"'''Keyfile", ls, re.I) and "Dead link" not in ls:
                    r.keyfiles.extend(extract_urls(ls))
                elif re.search(r"'''Keyring", ls, re.I):
                    r.keyring_pkgs.extend(re.findall(r"\{\{AUR\|([^}]+)\}\}", ls))
                    r.keyring_urls.extend(extract_urls(ls))
                elif re.search(r"'''Mirrors?", ls, re.I):
                    r.mirrorlist_pkgs.extend(re.findall(r"\{\{AUR\|([^}]+)\}\}", ls))
                    for mp in re.findall(r"''([a-z0-9._-]+-mirrorlist[a-z0-9._-]*)''", ls, re.I):
                        if mp not in r.mirrorlist_pkgs:
                            r.mirrorlist_pkgs.append(mp)
                    r.mirrorlist_paths.extend(re.findall(r"(/etc/pacman\.d/[a-zA-Z0-9._-]+)", ls))
                    r.mirrorlist_urls.extend(extract_urls(ls))

            r.deprecated = bool(re.search(r"Deprecated|will be deleted", body, re.I))
            r.warnings = [strip_wiki_markup(n) for n in re.findall(r"\{\{(?:Note|Warning)\|(.*?)\}\}", body, flags=re.S)]
            repos.append(r)
    return repos


class WikiRepoCache:
    """class WikiRepoCache - XDG-backed cache & sync history for wiki repos."""

    def __init__(self) -> None:
        self.cache_file = xdg_data_dir() / "unofficial_repos.json"
        self.repos: Dict[str, WikiRepo] = {}
        self.last_fetched = ""
        self.load()

    def load(self) -> None:
        if not self.cache_file.exists():
            return
        try:
            p = json.loads(self.cache_file.read_text(encoding="utf-8"))
            self.last_fetched = p.get("last_fetched", "")
            for it in p.get("repos", []):
                wr = WikiRepo(**{k: v for k, v in it.items() if k in WikiRepo.__dataclass_fields__})
                self.repos[wr.name] = wr
        except Exception:
            pass

    def save(self) -> None:
        self.cache_file.write_text(
            json.dumps({"last_fetched": self.last_fetched, "repos": [asdict(r) for r in self.repos.values()]}, indent=2),
            encoding="utf-8",
        )

    def refresh_from_text(self, raw_text: str) -> int:
        merged: Dict[str, WikiRepo] = {}
        for wr in parse_wiki_raw(raw_text):
            if prev := self.repos.get(wr.name):
                wr.sync_status, wr.last_checked, wr.last_error = prev.sync_status, prev.last_checked, prev.last_error
            merged[wr.name] = wr
        self.repos = merged
        self.last_fetched = datetime.datetime.now().isoformat(timespec="seconds")
        self.save()
        return len(self.repos)

    def fetch_remote(self, wiki_file: Optional[Path] = None) -> Tuple[bool, str]:
        try:
            if wiki_file is not None:
                raw = wiki_file.read_text(encoding="utf-8")
            else:
                req = urllib.request.Request(WIKI_RAW_URL, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    raw = resp.read().decode("utf-8", "replace")
            return True, f"Parsed {self.refresh_from_text(raw)} unofficial repositories from Arch Wiki."
        except Exception as exc:
            return False, f"Wiki fetch failed: {exc}"


# /* =========================================================================
#  * SECTION 7: PGP KEY / KEYRING / MIRRORLIST PROVISIONER & SAFE SYNCER
#  * ========================================================================= */

def prepare_stanza_text(repo: WikiRepo) -> str:
    """Expand CPU x86-64-vN placeholders and inject SigLevel for unsigned repos."""
    text = repo.conf_block.strip()
    marker = "'''''N'''''"
    if marker in text:
        lvl = detect_x86_64_level()
        text = text.replace(f"v{marker}", "v2" if lvl == "v1" else lvl)
    if not repo.signed and not re.search(r"^\s*SigLevel\s*=", text, re.I | re.M):
        lines = []
        for ln in text.splitlines():
            lines.append(ln)
            if re.match(r"^\s*\[[^\]]+\]\s*$", ln):
                lines.append("SigLevel = PackageOptional")
        text = "\n".join(lines)
    return text


def fetch_url_bytes(url: str, timeout: int = 15) -> Optional[bytes]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception:
        return None


def extract_gpg_fingerprints(key_bytes: bytes) -> List[str]:
    if not shutil.which("gpg"):
        return []
    try:
        p = subprocess.run(["gpg", "--show-keys", "--with-colons"], input=key_bytes, capture_output=True, timeout=10)
        return [
            ln.split(":")[9].upper()
            for ln in p.stdout.decode("utf-8", "replace").splitlines()
            if ln.startswith("fpr:") and len(ln.split(":")) > 9 and ln.split(":")[9]
        ]
    except Exception:
        return []


def provision_repo_keys(repo: WikiRepo, cfg: AppConfig, runner: SysRunner, log_cb: Callable[[str], None]) -> Tuple[bool, str]:
    """
    provision_repo_keys() - Handle all Arch Wiki PGP key & keyring methods
    @repo: Parsed WikiRepo
    @cfg: AppConfig with HKPS keyservers
    @runner: SysRunner for pacman-key / pacman -U
    @log_cb: Live status callback
    Return: (success, summary).
    """
    if not repo.signed:
        log_cb("Unsigned repo -> SigLevel = PackageOptional applied.")
        return True, "Unsigned"
    if repo.key_in_archlinux_keyring:
        log_cb("Maintainer key already trusted in archlinux-keyring.")
        return True, "In archlinux-keyring"

    for kurl in (u for u in repo.keyring_urls if ".pkg.tar" in u):
        log_cb(f"Downloading keyring pkg: {kurl}")
        if data := fetch_url_bytes(kurl):
            with tempfile.NamedTemporaryFile(suffix=".pkg.tar.zst", delete=False) as tf:
                tf.write(data)
                tmp = tf.name
            try:
                rc, _, err = runner.run(["pacman", "-U", "--noconfirm", tmp], need_root=True, timeout=60)
                if rc == 0:
                    return True, "Keyring URL installed"
                log_cb(f"pacman -U keyring failed: {err.strip()}")
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    kf_cands = list(repo.keyfiles)
    if not kf_cands and "download.opensuse.org" in repo.conf_block:
        if m := re.search(r"Server\s*=\s*(https://download\.opensuse\.org/\S+)", repo.conf_block):
            base = m.group(1).replace("$arch", detect_host_arch()).rstrip("/")
            kf_cands.extend([f"{base}/repodata/repomd.xml.key", f"{base}/Release.key"])

    for kf in kf_cands:
        log_cb(f"Fetching keyfile: {kf}")
        if kb := fetch_url_bytes(github_blob_to_raw(kf)):
            rc, _, err = runner.run(["pacman-key", "--add", "-"], need_root=True, stdin_bytes=kb, timeout=30)
            if rc == 0:
                fps = extract_gpg_fingerprints(kb) or repo.key_ids
                for fp in fps[:2]:
                    runner.run(["pacman-key", "--lsign-key", fp], need_root=True, timeout=30)
                return True, "Keyfile imported & signed"
            log_cb(f"pacman-key --add failed: {err.strip()}")

    if repo.key_ids:
        for kid in repo.key_ids:
            for ks in cfg.keyservers:
                log_cb(f"Receiving {kid} from {ks}...")
                rc, _, _ = runner.run(["pacman-key", "--recv-keys", kid, "--keyserver", ks], need_root=True, timeout=30)
                if rc == 0:
                    rc2, _, err2 = runner.run(["pacman-key", "--lsign-key", kid], need_root=True, timeout=30)
                    return (True, f"Key {kid} signed") if rc2 == 0 else (False, f"lsign failed: {err2.strip()}")
        return False, f"Keyserver fetch failed for {','.join(repo.key_ids)}"

    if repo.keyring_pkgs:
        log_cb(f"Deferred keyring pkg(s): {', '.join(repo.keyring_pkgs)}")
        return True, f"Deferred keyring: {', '.join(repo.keyring_pkgs)}"
    return True, "No key metadata"


def provision_wiki_mirrorlist(repo: WikiRepo, stanza_text: str, runner: SysRunner, log_cb: Callable[[str], None]) -> str:
    """Download wiki-linked mirrorlist & rewrite Server= to Include=."""
    for murl in repo.mirrorlist_urls:
        data = fetch_url_bytes(github_blob_to_raw(murl))
        if data and b"Server" in data:
            slug = re.sub(r"[^a-zA-Z0-9._-]", "-", repo.name.lower())
            target = DEFAULT_PACMAN_DIR / f"{slug}-mirrorlist"
            ok, msg = runner.write_system_file(target, data.decode("utf-8", "replace"), backup=False)
            if ok:
                log_cb(f"Installed mirrorlist -> {target}")
                out, rep = [], False
                for ln in stanza_text.splitlines():
                    if re.match(r"^\s*Server\s*=", ln, re.I):
                        if not rep:
                            out.append(f"Include = {target}")
                            rep = True
                        continue
                    out.append(ln)
                return "\n".join(out)
            log_cb(f"Mirrorlist skipped: {msg}")
    return stanza_text


def safe_add_unofficial_repos(
    selected: List[WikiRepo],
    conf: PacmanConf,
    cfg: AppConfig,
    wiki_cache: WikiRepoCache,
    runner: SysRunner,
    log_cb: Callable[[str], None],
) -> Dict[str, Tuple[bool, str]]:
    """
    safe_add_unofficial_repos() - Add & pacman -Sy validate repos sequentially
    @selected: Chosen WikiRepo objects
    @conf: PacmanConf model (mutated and persisted per repo)
    @cfg: AppConfig
    @wiki_cache: WikiRepoCache for valid/failed state persistence
    @runner: SysRunner
    @log_cb: Live progress callback

    On sync failure, automatically comments out the offending stanza(s) with an
    explanation comment and proceeds to the next repository.
    Return: Dict of repo.name -> (ok, detail).
    """
    outcomes: Dict[str, Tuple[bool, str]] = {}
    target = Path(cfg.pacman_conf)

    for idx, repo in enumerate(selected, 1):
        log_cb(f"=== [{idx}/{len(selected)}] Provisioning '{repo.name}' ===")
        now = datetime.datetime.now().isoformat(timespec="seconds")

        k_ok, k_msg = provision_repo_keys(repo, cfg, runner, log_cb)
        if not k_ok:
            repo.sync_status, repo.last_checked, repo.last_error = "failed", now, k_msg
            wiki_cache.save()
            outcomes[repo.name] = (False, k_msg)
            continue

        stanza_txt = prepare_stanza_text(repo)
        if not stanza_txt:
            msg = "No pacman.conf stanza found on wiki"
            repo.sync_status, repo.last_checked, repo.last_error = "failed", now, msg
            wiki_cache.save()
            outcomes[repo.name] = (False, msg)
            continue

        stanza_txt = provision_wiki_mirrorlist(repo, stanza_txt, runner, log_cb)
        added = conf.add_stanza_block(stanza_txt)
        if not added:
            outcomes[repo.name] = (True, "Already present in pacman.conf")
            continue

        ok_w, msg_w = runner.write_system_file(target, conf.serialize(), backup=cfg.auto_backup)
        if not ok_w:
            for st in added:
                st.set_enabled(False, reason=msg_w)
            repo.sync_status, repo.last_checked, repo.last_error = "failed", now, msg_w
            wiki_cache.save()
            outcomes[repo.name] = (False, msg_w)
            continue

        if repo.keyring_pkgs and not repo.key_ids and not repo.keyfiles:
            for kr_pkg in repo.keyring_pkgs:
                log_cb(f"Installing keyring pkg: pacman -Sy --noconfirm {kr_pkg}")
                krc, _, _ = runner.run(["pacman", "-Sy", "--noconfirm", "--config", str(target), kr_pkg], need_root=True, timeout=90)
                if krc != 0 and os.geteuid() != 0:
                    for helper in ("paru", "yay"):
                        if shutil.which(helper):
                            log_cb(f"AUR fallback: {helper} -S --noconfirm {kr_pkg}")
                            runner.run([helper, "-S", "--noconfirm", kr_pkg], timeout=180)
                            break

        log_cb(f"Syncing pacman DB to verify '{repo.name}'...")
        rc, out, err = runner.run(["pacman", "-Sy", "--noconfirm", "--config", str(target)], need_root=True, timeout=90)
        if rc == 0:
            log_cb(f"VALIDATED: '{repo.name}' synced cleanly.")
            repo.sync_status, repo.last_checked, repo.last_error = "valid", now, ""
            wiki_cache.save()
            outcomes[repo.name] = (True, "Synced & validated")
        else:
            tail = (err or out or f"exit {rc}").strip().splitlines()[-1][:72]
            reason = f"failed to sync on {datetime.date.today()} (rc={rc}: {tail})"
            log_cb(f"FAILED: '{repo.name}' -> commenting out ({reason})")
            for st in added:
                st.set_enabled(False, reason=reason)
            runner.write_system_file(target, conf.serialize(), backup=False)
            repo.sync_status, repo.last_checked, repo.last_error = "failed", now, reason
            wiki_cache.save()
            outcomes[repo.name] = (False, reason)

    return outcomes


# /* =========================================================================
#  * SECTION 8: CURSES TUI PRIMITIVES & MODAL WIDGETS
#  * ========================================================================= */

class CursesColors:
    DEFAULT, HEADER, TAB_ACT, TAB_INACT, OK, WARN, ERR, DIM, SEL, ACCENT = range(1, 11)


def init_curses_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    pairs = [
        (CursesColors.DEFAULT, -1, -1), (CursesColors.HEADER, curses.COLOR_BLACK, curses.COLOR_CYAN),
        (CursesColors.TAB_ACT, curses.COLOR_BLACK, curses.COLOR_GREEN), (CursesColors.TAB_INACT, curses.COLOR_CYAN, -1),
        (CursesColors.OK, curses.COLOR_GREEN, -1), (CursesColors.WARN, curses.COLOR_YELLOW, -1),
        (CursesColors.ERR, curses.COLOR_RED, -1), (CursesColors.DIM, curses.COLOR_WHITE, -1),
        (CursesColors.SEL, curses.COLOR_BLACK, curses.COLOR_WHITE), (CursesColors.ACCENT, curses.COLOR_MAGENTA, -1),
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
        safe_addstr(win, 0, 2, f" {title} ", curses.color_pair(CursesColors.ACCENT) | curses.A_BOLD)
        for i in range(ih):
            if sc + i < len(lines):
                safe_addstr(win, 1 + i, 2, lines[sc + i][: bw - 4])
        safe_addstr(win, bh - 1, 2, "[j/k: scroll | Enter/q/Esc: close]"[: bw - 4], curses.color_pair(CursesColors.DIM))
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
        safe_addstr(stdscr, h - 1, 0, " " * (w - 1), curses.color_pair(CursesColors.HEADER))
        safe_addstr(stdscr, h - 1, 1, f"{prompt}: {buf}", curses.color_pair(CursesColors.HEADER) | curses.A_BOLD)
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
        safe_addstr(win, 0, 2, f" {title} ", curses.color_pair(CursesColors.ACCENT) | curses.A_BOLD)
        sc = min(sc, cur) if cur < sc else max(sc, cur - ih + 1)
        for i in range(ih):
            if sc + i < len(items):
                attr = curses.color_pair(CursesColors.SEL) if (sc + i) == cur else 0
                safe_addstr(win, 1 + i, 2, items[sc + i][: bw - 4].ljust(bw - 4), attr)
        safe_addstr(win, bh - 1, 2, "[Enter: select | q/Esc: cancel]", curses.color_pair(CursesColors.DIM))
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


# /* =========================================================================
#  * SECTION 9: KEYBOARD-NAVIGABLE TUI CONTROLLER (4 DOMAIN VIEWS)
#  * ========================================================================= */

class ArchCtlTUI:
    """class ArchCtlTUI - Main curses application controller."""

    TABS = ["1:Repos (pacman.conf)", "2:Mirrorlist Rater", "3:Arch Wiki Repos", "4:Sysctl & Logs"]

    def __init__(self, stdscr: Any, cfg: AppConfig, conf: PacmanConf, wiki_cache: WikiRepoCache, runner: SysRunner, logger: ActionLogger, wiki_file: Optional[Path] = None) -> None:
        self.stdscr, self.cfg, self.conf, self.wiki_cache, self.runner, self.logger, self.wiki_file = (
            stdscr, cfg, conf, wiki_cache, runner, logger, wiki_file
        )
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
            ch = self.stdscr.getch()
            if ch in (ord("q"), ord("Q")):
                if self.dirty_conf:
                    ans = select_from_list(self.stdscr, "Unsaved pacman.conf edits!", ["Save & quit", "Discard & quit", "Cancel"])
                    if ans == 0:
                        self._save_pacman_conf(); break
                    if ans == 1:
                        break
                    continue
                break
            elif ch == 9:
                self.tab = (self.tab + 1) % 4
            elif ch in (ord("1"), ord("2"), ord("3"), ord("4")):
                self.tab = ch - ord("1")
            elif ch == ord("?"):
                self._show_help_modal()
            elif self.tab == 0:
                self._handle_repos_key(ch)
            elif self.tab == 1:
                self._handle_mirrors_key(ch)
            elif self.tab == 2:
                self._handle_wiki_key(ch)
            else:
                self._handle_logs_key(ch)

    def draw(self) -> None:
        self.stdscr.erase()
        h, w = self.stdscr.getmaxyx()
        hdr = f" {APP_NAME} v{APP_VERSION} | {self.cfg.pacman_conf}{' [UNSAVED*]' if self.dirty_conf else ''}{' [DRY-RUN]' if self.runner.dry_run else ''} | x86-64-{detect_x86_64_level()}"
        safe_addstr(self.stdscr, 0, 0, hdr.ljust(w), curses.color_pair(CursesColors.HEADER) | curses.A_BOLD)
        x = 1
        for i, name in enumerate(self.TABS):
            lbl = f" {name} "
            attr = (curses.color_pair(CursesColors.TAB_ACT) | curses.A_BOLD) if i == self.tab else curses.color_pair(CursesColors.TAB_INACT)
            safe_addstr(self.stdscr, 1, x, lbl, attr)
            x += len(lbl) + 2
        safe_addstr(self.stdscr, 2, 0, "-" * w, curses.color_pair(CursesColors.DIM))

        [self._draw_repos_view, self._draw_mirrors_view, self._draw_wiki_view, self._draw_logs_view][self.tab](3, h - 2, w)

        hints = [
            "[Space/e] Toggle  [K/J] Move  [m] Mirrorlist Pkg  [r] Rate  [s] Save  [S] Save+Sync  [D] Del  [?] Help  [q] Quit",
            "[h/l] File  [b] Benchmark & Rank  [w] Rewrite Mirrorlist  [Enter] Inspect  [?] Help  [q] Quit",
            "[f] Fetch Wiki  [Space] Select  [I] Safe-Add Selected  [a] All/Unadded  [/] Filter  [Enter] Info  [?] Help",
            "[j/k] Scroll Log  [r] New Nerd Quip  [?] Help  [q] Quit",
        ][self.tab]
        safe_addstr(self.stdscr, h - 2, 0, f" {hints}".ljust(w), curses.color_pair(CursesColors.DIM))
        safe_addstr(self.stdscr, h - 1, 0, f" {self.status_msg}".ljust(w), curses.color_pair(CursesColors.HEADER))
        self.stdscr.refresh()

    # -- Tab 1: pacman.conf Manager --
    def _draw_repos_view(self, ys: int, ye: int, w: int) -> None:
        repos = self.conf.repos
        vh = max(1, ye - ys - 1)
        safe_addstr(self.stdscr, ys, 1, f"{'#':<3} {'STATE':<7} {'REPOSITORY':<24} {'TYPE':<10} {'SOURCE'}", curses.A_BOLD | curses.color_pair(CursesColors.ACCENT))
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
            st, col = ("[ON]  ", CursesColors.OK) if r.enabled else (("[FAIL]", CursesColors.ERR) if r.fail_reason else ("[OFF] ", CursesColors.WARN))
            kind = "official" if r.name.lower() in OFFICIAL_REPOS else "unofficial"
            src = f"Include: {r.includes()[0]}" if r.includes() else (f"Server: {r.servers()[0]}" if r.servers() else "(none)")
            attr = curses.color_pair(CursesColors.SEL) if idx == self.repo_cur else curses.color_pair(col)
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

    def _convert_repo_to_mirrorlist(self, repo: RepoStanza) -> None:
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
        safe_addstr(self.stdscr, ys, 1, f" File ({self.mfile_cur + 1}/{len(self.mirror_files)}): < {cf} >  (h/l switch)"[: w - 2], curses.A_BOLD | curses.color_pair(CursesColors.ACCENT))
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
                spd, lat, col = (f"{m.kbps/1024:.2f} MiB/s" if m.kbps >= 1024 else f"{m.kbps:.0f} KiB/s"), f"{m.latency_ms:.0f} ms", CursesColors.OK
            elif m.error:
                spd, lat, col = "ERR", m.error[:9], CursesColors.ERR
            else:
                spd, lat, col = "--", "--", CursesColors.DEFAULT
            attr = curses.color_pair(CursesColors.SEL) if idx == self.mirror_row_cur else curses.color_pair(col)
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
            def prog(done: int, tot: int, lat: MirrorEntry) -> None:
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
    def _filtered_wiki(self) -> List[WikiRepo]:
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
        safe_addstr(self.stdscr, ys, 1, meta[: w - 2], curses.color_pair(CursesColors.ACCENT))
        safe_addstr(self.stdscr, ys + 1, 1, f"{'SEL':<4} {'NAME':<24} {'SIG':<5} {'STATUS':<8} {'DESCRIPTION'}", curses.A_BOLD)
        if not self.wiki_cache.repos:
            safe_addstr(self.stdscr, ys + 3, 2, "Cache empty. Press 'f' to scrape Arch Wiki Unofficial User Repositories!", curses.color_pair(CursesColors.WARN))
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
                attr = curses.color_pair(CursesColors.SEL)
            elif r.sync_status == "valid":
                attr = curses.color_pair(CursesColors.OK)
            elif r.sync_status == "failed" or r.deprecated:
                attr = curses.color_pair(CursesColors.ERR)
            elif not r.signed:
                attr = curses.color_pair(CursesColors.WARN)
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

    # -- Tab 4: Sysctl & Audit Logs --
    def _draw_logs_view(self, ys: int, ye: int, w: int) -> None:
        info = [
            f" Arch: {detect_host_arch()} | CPU: x86-64-{detect_x86_64_level()} | Priv: {self.runner.priv_tool or 'root'}",
            f" Repos: {sum(1 for r in self.conf.repos if r.enabled)}/{len(self.conf.repos)} active | Wiki cache: {len(self.wiki_cache.repos)} | Backups: {xdg_data_dir() / 'backups'}",
            "-" * (w - 2),
        ]
        for i, ln in enumerate(info):
            safe_addstr(self.stdscr, ys + i, 1, ln[: w - 2], curses.color_pair(CursesColors.ACCENT))
        ly, vh, ents = ys + len(info), max(1, ye - ys - len(info)), self.logger.entries
        self.log_scroll = max(0, min(self.log_scroll, max(0, len(ents) - vh)))
        end = len(ents) - self.log_scroll
        for i, ln in enumerate(ents[max(0, end - vh):end]):
            col = CursesColors.ERR if "[ERR" in ln else (CursesColors.WARN if "[WARN" in ln else (CursesColors.OK if "[OK" in ln else CursesColors.DEFAULT))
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
            "1-4 / Tab : Switch views    | j/k, Up/Down : Navigate    | q : Quit",
            "Repos     : Space/e Toggle  | K/J Reorder  | m Mirrorlist | r Rate | s/S Save/Sync",
            "Mirrors   : h/l Switch file | b Benchmark  | w Rewrite ranked top-N",
            "Wiki      : f Fetch live    | Space Select | a All/Unadded | / Filter | I Safe-Add",
        ])


# /* =========================================================================
#  * SECTION 10: CLI ARGUMENT PARSER & MAIN ENTRYPOINT
#  * ========================================================================= */

def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False, prog=APP_NAME)
    p.add_argument("-h", "--help", action="store_true")
    p.add_argument("-V", "--version", action="store_true")
    p.add_argument("-c", "--config", type=Path)
    p.add_argument("--wiki-file", type=Path)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-color", action="store_true")
    p.add_argument("--ascii", action="store_true")
    p.add_argument("command", nargs="?")
    p.add_argument("subargs", nargs=argparse.REMAINDER)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    """
    main() - CLI & curses TUI entrypoint
    @argv: Optional CLI argument list
    Return: POSIX exit status.
    """
    args = build_arg_parser().parse_args(argv)
    caps = detect_term_caps(force_ascii=args.ascii, no_color=args.no_color)
    if args.help:
        print(render_nested_help(caps))
        return 0
    if args.version:
        print(f"{APP_NAME} {APP_VERSION} (x86-64-{detect_x86_64_level()}, Arch btw)")
        return 0

    cfg = AppConfig.load()
    if args.config:
        cfg.pacman_conf = str(args.config)
    logger = ActionLogger()
    runner = SysRunner(logger, dry_run=args.dry_run)
    wiki_cache = WikiRepoCache()
    conf_path = Path(cfg.pacman_conf)
    conf = parse_pacman_conf(conf_path.read_text(encoding="utf-8", errors="replace")) if conf_path.exists() else PacmanConf()

    cmd, sub = (args.command or "tui").lower(), args.subargs

    if cmd == "repos":
        act = sub[0].lower() if sub else "list"
        if act == "list":
            for i, r in enumerate(conf.repos):
                print(f"{i:2d}. [{'ON ' if r.enabled else 'OFF'}] [{r.name}] -> {', '.join(r.includes() or r.servers())}")
            return 0
        if act == "toggle" and len(sub) >= 2:
            if not (r := conf.get_repo(sub[1])):
                return 1
            r.set_enabled(not r.enabled)
            ok, msg = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1
        if act == "move" and len(sub) >= 3:
            if not (r := conf.get_repo(sub[1])):
                return 1
            idx, d = conf.repos.index(r), sub[2].lower()
            if d == "up":
                conf.move_repo(idx, -1)
            elif d == "down":
                conf.move_repo(idx, +1)
            else:
                conf.repos.insert(max(0, min(int(d), len(conf.repos) - 1)), conf.repos.pop(idx))
            ok, msg = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1

    elif cmd == "mirrors":
        act = sub[0].lower() if sub else "list"
        if act == "list":
            for mf in discover_mirrorlist_files():
                print(mf)
            return 0
        if act == "rank" and len(sub) >= 2:
            mf = Path(sub[1])
            ranked = benchmark_mirrors(parse_mirrorlist(mf.read_text(encoding="utf-8", errors="replace"))[1], mf.name, cfg)
            ok, msg = runner.write_system_file(mf, format_ranked_mirrorlist(mf.name, ranked, cfg.mirror_keep_top), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1
        if act == "convert" and len(sub) >= 2:
            if not (r := conf.get_repo(sub[1])):
                return 1
            cands = search_mirrorlist_packages(r.name, runner, {k: asdict(v) for k, v in wiki_cache.repos.items()})
            if not cands:
                return 1
            r.replace_servers_with_include(cands[0]["path"])
            ok, msg = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1

    elif cmd == "wiki":
        act = sub[0].lower() if sub else "list"
        if act == "fetch":
            ok, msg = wiki_cache.fetch_remote(args.wiki_file)
            print(msg); return 0 if ok else 1
        if act == "list":
            inst = conf.repo_names()
            for r in wiki_cache.repos.values():
                if "--all" in sub or (r.name.lower() not in inst and not any(s.lower() in inst for s in r.stanzas)):
                    print(f"[{'SIGNED  ' if r.signed else 'UNSIGNED'}] {r.name:<24} stanzas={','.join(r.stanzas)} | {r.description[:60]}")
            return 0
        if act == "add" and len(sub) >= 2:
            chosen = [wiki_cache.repos[n] for n in sub[1:] if n in wiki_cache.repos]
            if not chosen:
                return 1
            outcomes = safe_add_unofficial_repos(chosen, conf, cfg, wiki_cache, runner, print)
            return 0 if all(ok for ok, _ in outcomes.values()) else 2

    elif cmd != "tui":
        print(f"Unknown command '{cmd}'. Run '{APP_NAME} --help'.", file=sys.stderr)
        return 2

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Error: TUI requires an interactive TTY. Use `--help` for CLI usage.", file=sys.stderr)
        return 1

    curses.wrapper(lambda s: ArchCtlTUI(s, cfg, conf, wiki_cache, runner, logger, args.wiki_file).run())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

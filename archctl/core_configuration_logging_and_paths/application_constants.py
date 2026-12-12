#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Application-wide constants. Boring, load-bearing, and proud of it."""

from pathlib import Path

APP_NAME = "archctl"
APP_VERSION = "0.2.0-btw"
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

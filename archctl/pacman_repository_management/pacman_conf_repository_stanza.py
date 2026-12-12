#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""A single [repo] stanza from pacman.conf: directives, toggling, conversion."""

import re
from dataclasses import dataclass, field
from typing import List, Optional

@dataclass
class PacmanRepositoryStanza:
    """
    struct PacmanRepositoryStanza - Repository block inside /etc/pacman.conf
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
        PacmanRepositoryStanza.set_enabled() - Comment out or uncomment repository stanza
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
        PacmanRepositoryStanza.replace_servers_with_include() - Swap Server= for Include=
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

# Backwards-compatible alias for the pre-refactor monolith name.
RepoStanza = PacmanRepositoryStanza

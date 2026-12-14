#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""A single [repo] stanza from pacman.conf: directives, toggling, conversion."""

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

# Canonical metadata comment block above a repository header, as doodled in
# TODO.md by the maintainer:
#   #  Name: ArchZFS
#   #  Desc: zfs support
# # KeyID: 3A99...BE9
# The colon is vertically aligned by right-padding the key to five columns
# ("Name"/"Desc" get a leading space, "KeyID" does not). Machine-readable
# enough for tools, human-readable enough not to need one.
REPOSITORY_METADATA_COMMENT_KEYS: Tuple[str, ...] = ("Name", "Desc", "KeyID")
_REPOSITORY_METADATA_COMMENT = re.compile(r"^\s*#\s*(Name|Desc|KeyID)\s*:\s*(.*?)\s*$", re.I)
_REPOSITORY_DIRECTIVE = re.compile(r"^([A-Za-z][A-Za-z0-9_.-]*)\s*=\s*(.*)$")


def canonical_repository_metadata_comment_lines(
    name: str,
    description: str = "",
    key_ids: Iterable[str] | str = (),
) -> List[str]:
    """
    canonical_repository_metadata_comment_lines() - Render the standard block
    @name: Repository name (the [stanza] header, without brackets)
    @description: One-line description, ideally from the Arch Wiki cache
    @key_ids: PGP key ID/fingerprint string or iterable of them
    Return: Aligned '#  Name:' / '#  Desc:' / '# KeyID:' comment lines.
    """
    key_text = key_ids if isinstance(key_ids, str) else " ".join(k for k in key_ids if k)
    values = {"Name": name, "Desc": description, "KeyID": key_text.strip()}
    return [f"# {key:>5}: {values[key]}" for key in REPOSITORY_METADATA_COMMENT_KEYS if values[key]]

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
        """Extract directive lines without leading comment prefixes.

        Exactly one comment marker is peeled off a disabled stanza's line:
        a deliberately double-commented line ("## prose") stays a comment
        instead of being promoted to a bogus directive named "prose".
        """
        out = []
        for ln in self.lines[1:]:
            s = ln.strip()
            if not self.enabled and s.startswith("#"):
                s = s[1:].lstrip()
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

    # -- Standard metadata header (Name / Desc / KeyID) ----------------------
    def metadata(self) -> Dict[str, str]:
        """Return the parsed '#  Name:' style metadata block as a dict."""
        out: Dict[str, str] = {}
        for ln in self.leading_comments:
            m = _REPOSITORY_METADATA_COMMENT.match(ln)
            if m:
                key = next(k for k in REPOSITORY_METADATA_COMMENT_KEYS if k.lower() == m.group(1).lower())
                out[key] = m.group(2).strip()
        return out

    def metadata_comment_lines(self) -> List[str]:
        """Return only the leading comment lines that are metadata fields."""
        return [ln for ln in self.leading_comments if _REPOSITORY_METADATA_COMMENT.match(ln)]

    def set_metadata(
        self,
        name: Optional[str] = None,
        description: Optional[str] = None,
        key_ids: Optional[Iterable[str] | str] = None,
    ) -> None:
        """
        set_metadata() - Insert/replace the canonical Name/Desc/KeyID block.

        Unspecified fields keep their current value (Name defaults to the
        stanza name). The block is placed immediately above the [header], after
        any prose comments, so it stays easy to find programmatically.
        """
        current = self.metadata()
        wanted_name = current.get("Name", self.name) if name is None else name
        wanted_desc = current.get("Desc", "") if description is None else description
        if key_ids is None:
            wanted_keys: Iterable[str] | str = current.get("KeyID", "")
        else:
            wanted_keys = key_ids
        new_block = canonical_repository_metadata_comment_lines(wanted_name, wanted_desc, wanted_keys)

        first_meta = next((i for i, ln in enumerate(self.leading_comments) if _REPOSITORY_METADATA_COMMENT.match(ln)), None)
        kept = [ln for ln in self.leading_comments if not _REPOSITORY_METADATA_COMMENT.match(ln)]
        insert_at = len(kept) if first_meta is None else min(first_meta, len(kept))
        self.leading_comments = kept[:insert_at] + new_block + kept[insert_at:]

    def normalize_directive_spacing(self) -> None:
        """Rewrite 'Key=value' / 'Key   =  value  ' to the canonical 'Key = value'.

        Only directive lines are touched (one comment marker is preserved for
        disabled stanzas); prose comments and the [header] line are sacred.
        """
        normalized: List[str] = []
        for idx, ln in enumerate(self.lines):
            if idx == 0 or not ln.strip():
                normalized.append(ln)
                continue
            stripped = ln.lstrip()
            commented = stripped.startswith("#")
            body = stripped[1:].lstrip() if commented else stripped
            m = _REPOSITORY_DIRECTIVE.match(body)
            if m:
                normalized.append(f"{'#' if commented else ''}{m.group(1)} = {m.group(2).rstrip()}")
            else:
                normalized.append(ln)
        self.lines = normalized

    def formatting_problems(
        self,
        expected_description: Optional[str] = None,
        expected_key_ids: Optional[Iterable[str] | str] = None,
    ) -> List[str]:
        """Return human-readable reasons this stanza is not canonically formatted."""
        problems: List[str] = []
        meta = self.metadata()
        if not meta:
            problems.append("missing Name/Desc/KeyID metadata header")
        elif meta.get("Name") != self.name:
            problems.append(f"Name metadata is {meta.get('Name')!r}, expected {self.name!r}")
        if expected_description and meta.get("Desc") != expected_description:
            problems.append("Desc metadata missing or differs from the Arch Wiki description")
        if expected_key_ids:
            wanted = expected_key_ids if isinstance(expected_key_ids, str) else " ".join(expected_key_ids)
            if set(meta.get("KeyID", "").split()) != set(wanted.split()):
                problems.append("KeyID metadata missing or differs from the known key fingerprint(s)")
        canonical: List[str] = []
        for idx, ln in enumerate(self.lines):
            if idx == 0 or not ln.strip():
                canonical.append(ln)
                continue
            stripped = ln.lstrip()
            commented = stripped.startswith("#")
            body = stripped[1:].lstrip() if commented else stripped
            m = _REPOSITORY_DIRECTIVE.match(body)
            canonical.append(f"{'#' if commented else ''}{m.group(1)} = {m.group(2).rstrip()}" if m else ln)
        if canonical != self.lines:
            problems.append("directive spacing is not canonical ('Key = value')")
        return problems

    def render_normalized(
        self,
        description: Optional[str] = None,
        key_ids: Optional[Iterable[str] | str] = None,
    ) -> Tuple[List[str], List[str]]:
        """Return (leading_comments, lines) for a canonically formatted copy."""
        clone = PacmanRepositoryStanza(
            self.name, self.enabled, list(self.lines), list(self.leading_comments), self.fail_reason
        )
        # The [header] is the source of truth: a stale '#  Name: old-name'
        # must be corrected, not preserved just because it exists.
        clone.set_metadata(name=self.name, description=description, key_ids=key_ids)
        clone.normalize_directive_spacing()
        return clone.leading_comments, clone.lines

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

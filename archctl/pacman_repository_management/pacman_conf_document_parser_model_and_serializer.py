#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Whole-file pacman.conf model: parser (comment-preserving), serializer, moves."""

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from archctl.pacman_repository_management.pacman_conf_repository_stanza import PacmanRepositoryStanza


@dataclass
class PacmanRepositoryFormattingProposal:
    """One repository whose metadata header/directive spacing would change."""

    repository_name: str
    problems: List[str] = field(default_factory=list)
    original_block: str = ""
    proposed_block: str = ""
    proposed_leading_comments: List[str] = field(default_factory=list)
    proposed_lines: List[str] = field(default_factory=list)


@dataclass
class PacmanConfigurationDocument:
    """struct PacmanConfigurationDocument - Structured in-memory pacman.conf representation."""
    options_lines: List[str] = field(default_factory=list)
    repos: List[PacmanRepositoryStanza] = field(default_factory=list)
    trailing_comments: List[str] = field(default_factory=list)

    def repo_names(self) -> set[str]:
        return {r.name.lower() for r in self.repos}

    def get_repo(self, name: str) -> Optional[PacmanRepositoryStanza]:
        t = name.lower()
        return next((r for r in self.repos if r.name.lower() == t), None)

    def move_repo(self, index: int, delta: int) -> int:
        """Shift repository priority up (-1) or down (+1)."""
        ni = index + delta
        if 0 <= index < len(self.repos) and 0 <= ni < len(self.repos):
            self.repos[index], self.repos[ni] = self.repos[ni], self.repos[index]
            return ni
        return index

    def scan_repository_formatting_drift(
        self,
        known_descriptions: Optional[Dict[str, str]] = None,
        known_key_ids: Optional[Dict[str, Iterable[str] | str]] = None,
    ) -> List[PacmanRepositoryFormattingProposal]:
        """
        scan_repository_formatting_drift() - Find stanzas missing the standard
        '#  Name:' / '#  Desc:' / '# KeyID:' header or with wonky spacing.
        @known_descriptions: Optional lowercase repo name -> Arch Wiki description
        @known_key_ids: Optional lowercase repo name -> key fingerprint(s)
        Return: Proposals; apply with apply_repository_formatting_proposals().
        """
        descriptions = known_descriptions or {}
        key_ids = known_key_ids or {}
        proposals: List[PacmanRepositoryFormattingProposal] = []
        for repo in self.repos:
            low = repo.name.lower()
            desc = descriptions.get(low, "")
            keys = key_ids.get(low, "")
            problems = repo.formatting_problems(
                expected_description=desc or None,
                expected_key_ids=keys or None,
            )
            if not problems:
                continue
            lead, lines = repo.render_normalized(description=desc or None, key_ids=keys or None)
            proposals.append(PacmanRepositoryFormattingProposal(
                repository_name=repo.name,
                problems=problems,
                original_block="\n".join(repo.leading_comments + repo.lines),
                proposed_block="\n".join(lead + lines),
                proposed_leading_comments=lead,
                proposed_lines=lines,
            ))
        return proposals

    def apply_repository_formatting_proposals(self, proposals: List[PacmanRepositoryFormattingProposal]) -> int:
        """Apply proposals from scan_repository_formatting_drift(); return count."""
        applied = 0
        for proposal in proposals:
            repo = self.get_repo(proposal.repository_name)
            if repo is None:
                continue
            repo.leading_comments = list(proposal.proposed_leading_comments)
            repo.lines = list(proposal.proposed_lines)
            applied += 1
        return applied

    def add_stanza_block(self, stanza_text: str) -> List[PacmanRepositoryStanza]:
        """Parse INI stanza snippet and append any repos not yet present.

        Inserts exactly one blank separator line when the document already
        has content (the parsed stanza itself never needs to know whether it
        landed at the top of an empty file or under someone's 40-repo pile),
        and keeps a final newline so the file stays POSIX-polite.
        """
        added: List[PacmanRepositoryStanza] = []
        for st in parse_pacman_conf(stanza_text).repos:
            if self.get_repo(st.name) is not None:
                continue
            previous_lines = self.repos[-1].lines if self.repos else self.options_lines
            if previous_lines and previous_lines[-1].strip() and not st.leading_comments[:1] == [""]:
                st.leading_comments = [""] + st.leading_comments
            self.repos.append(st)
            added.append(st)
        if added:
            # Trailing prose is emitted after every repo, so keep it visually
            # detached from the stanza we just appended...
            if self.trailing_comments and self.trailing_comments[0].strip():
                self.trailing_comments.insert(0, "")
            # ...and keep the file ending in exactly one newline's worth of
            # courtesy (more if the user already had trailing blank lines).
            if not self.trailing_comments or self.trailing_comments[-1] != "":
                self.trailing_comments.append("")
        return added

    def serialize(self) -> str:
        """Render PacmanConfigurationDocument back to valid INI file text.

        Byte-for-byte faithful: lines are stored exactly as they were read
        (split on '\\n', never splitlines()) so trailing blank lines, CRLF
        remnants and a missing final newline all survive round-trip. Losing
        a user's trailing comments is how a "harmless rewrite" becomes a
        support ticket.
        """
        out = list(self.options_lines)
        for r in self.repos:
            out.extend(r.leading_comments)
            out.extend(r.lines)
        out.extend(self.trailing_comments)
        return "\n".join(out)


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


def parse_pacman_conf(raw_text: str) -> PacmanConfigurationDocument:
    """
    parse_pacman_conf() - Parse pacman.conf preserving comments & #[repo] blocks
    @raw_text: Raw contents of /etc/pacman.conf
    Return: Populated PacmanConfigurationDocument instance. The stock "[repo-name]" documentation
    example is kept as a comment, never as a PacmanRepositoryStanza.
    """
    # split("\n") rather than splitlines(): we must remember whether the file
    # ended with a newline and how many blank lines it had, so serialize() can
    # hand the exact same bytes back. splitlines() eats that evidence.
    lines = raw_text.split("\n")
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
                cur = PacmanRepositoryStanza(sec, True, [ln], pending)
                pending = []
        elif is_com_repo and mc:
            in_opts = False
            if cur is not None:
                repos.append(cur)
            reason = next((c.split("Auto-disabled:", 1)[1].strip() for c in pending if "[archctl] Auto-disabled:" in c), None)
            cur = PacmanRepositoryStanza(mc.group(1).strip(), False, [ln], pending, reason)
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
    return PacmanConfigurationDocument(opts, repos, pending)

# Backwards-compatible alias for the pre-refactor monolith name.
PacmanConf = PacmanConfigurationDocument

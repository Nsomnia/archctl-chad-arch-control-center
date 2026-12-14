#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Arch Wiki 'Unofficial user repositories' scraper, parser and XDG cache."""

import datetime
import json
import os
import re
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from archctl.core_configuration_logging_and_paths.application_constants import APP_NAME, APP_VERSION, WIKI_RAW_URL
from archctl.core_configuration_logging_and_paths.xdg_config_and_data_directory_paths import xdg_data_dir

@dataclass
class ArchWikiUnofficialRepository:
    """struct ArchWikiUnofficialRepository - Parsed Arch Wiki unofficial repository entry."""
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


def parse_wiki_raw(raw_text: str) -> List[ArchWikiUnofficialRepository]:
    """
    parse_wiki_raw() - Parse Arch Wiki Unofficial_user_repositories?action=raw
    @raw_text: Raw MediaWiki markup

    Extracts Signed/Unsigned sections, {{bc|<nowiki>}} and indented stanzas,
    PGP key IDs/keyfiles/keyring packages, and mirrorlist packages/URLs.
    Return: List of ArchWikiUnofficialRepository structs.
    """
    repos: List[ArchWikiUnofficialRepository] = []
    sections = re.split(r"^==\s*(Signed|Unsigned)\s*==\s*$", raw_text, flags=re.M)
    for idx in range(1, len(sections), 2):
        signed = sections[idx].strip().lower() == "signed"
        entries = re.split(r"^===\s*(.+?)\s*===\s*$", sections[idx + 1], flags=re.M)
        for j in range(1, len(entries), 2):
            name, body = entries[j].strip(), entries[j + 1]
            r = ArchWikiUnofficialRepository(name=name, signed=signed)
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


class ArchWikiUnofficialRepositoryCache:
    """class ArchWikiUnofficialRepositoryCache - XDG-backed cache & sync history for wiki repos."""

    def __init__(self) -> None:
        self.cache_file = xdg_data_dir() / "unofficial_repos.json"
        self.repos: Dict[str, ArchWikiUnofficialRepository] = {}
        self.last_fetched = ""
        self.load()

    def load(self) -> None:
        if not self.cache_file.exists():
            return
        try:
            p = json.loads(self.cache_file.read_text(encoding="utf-8"))
            self.last_fetched = p.get("last_fetched", "")
            for it in p.get("repos", []):
                wr = ArchWikiUnofficialRepository(**{k: v for k, v in it.items() if k in ArchWikiUnofficialRepository.__dataclass_fields__})
                self.repos[wr.name] = wr
        except Exception:
            pass

    def save(self) -> None:
        """Atomically persist the cache: a half-written JSON file is a sad cache."""
        payload = json.dumps(
            {"last_fetched": self.last_fetched, "repos": [asdict(r) for r in self.repos.values()]}, indent=2
        )
        tmp = self.cache_file.with_name(self.cache_file.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, self.cache_file)

    def refresh_from_text(self, raw_text: str) -> int:
        merged: Dict[str, ArchWikiUnofficialRepository] = {}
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

# Backwards-compatible aliases for the pre-refactor monolith names.
WikiRepo = ArchWikiUnofficialRepository
WikiRepoCache = ArchWikiUnofficialRepositoryCache

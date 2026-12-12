#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""PGP key/keyring provisioning, mirrorlist download, and 1-by-1 safe sync."""

import datetime
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from archctl.core_configuration_logging_and_paths.application_constants import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_PACMAN_DIR,
)
from archctl.core_configuration_logging_and_paths.persistent_application_configuration import (
    ArchctlPersistentApplicationConfiguration,
)
from archctl.pacman_repository_management.arch_wiki_unofficial_repository_scraper_and_cache import (
    ArchWikiUnofficialRepository,
    ArchWikiUnofficialRepositoryCache,
    github_blob_to_raw,
)
from archctl.pacman_repository_management.pacman_conf_document_parser_model_and_serializer import (
    PacmanConfigurationDocument,
)
from archctl.system_probes_and_privileged_execution.cpu_microarchitecture_and_host_architecture_probes import (
    detect_host_arch,
    detect_x86_64_level,
)
from archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer import (
    ArchctlPrivilegedCommandRunner,
)

def prepare_stanza_text(repo: ArchWikiUnofficialRepository) -> str:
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


def provision_repo_keys(repo: ArchWikiUnofficialRepository, cfg: ArchctlPersistentApplicationConfiguration, runner: ArchctlPrivilegedCommandRunner, log_cb: Callable[[str], None]) -> Tuple[bool, str]:
    """
    provision_repo_keys() - Handle all Arch Wiki PGP key & keyring methods
    @repo: Parsed ArchWikiUnofficialRepository
    @cfg: ArchctlPersistentApplicationConfiguration with HKPS keyservers
    @runner: ArchctlPrivilegedCommandRunner for pacman-key / pacman -U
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


def provision_wiki_mirrorlist(repo: ArchWikiUnofficialRepository, stanza_text: str, runner: ArchctlPrivilegedCommandRunner, log_cb: Callable[[str], None]) -> str:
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
    selected: List[ArchWikiUnofficialRepository],
    conf: PacmanConfigurationDocument,
    cfg: ArchctlPersistentApplicationConfiguration,
    wiki_cache: ArchWikiUnofficialRepositoryCache,
    runner: ArchctlPrivilegedCommandRunner,
    log_cb: Callable[[str], None],
) -> Dict[str, Tuple[bool, str]]:
    """
    safe_add_unofficial_repos() - Add & pacman -Sy validate repos sequentially
    @selected: Chosen ArchWikiUnofficialRepository objects
    @conf: PacmanConfigurationDocument model (mutated and persisted per repo)
    @cfg: ArchctlPersistentApplicationConfiguration
    @wiki_cache: ArchWikiUnofficialRepositoryCache for valid/failed state persistence
    @runner: ArchctlPrivilegedCommandRunner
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

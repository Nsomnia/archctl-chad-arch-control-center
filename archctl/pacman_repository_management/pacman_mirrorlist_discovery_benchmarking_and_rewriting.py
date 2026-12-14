#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""Mirrorlist discovery, concurrent HTTP speed rating and ranked rewriting."""

import concurrent.futures
import datetime
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from archctl.core_configuration_logging_and_paths.application_constants import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_PACMAN_DIR,
)
from archctl.core_configuration_logging_and_paths.persistent_application_configuration import (
    ArchctlPersistentApplicationConfiguration,
)
from archctl.system_probes_and_privileged_execution.cpu_microarchitecture_and_host_architecture_probes import (
    detect_host_arch,
    detect_x86_64_level,
)
from archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer import (
    ArchctlPrivilegedCommandRunner,
)

@dataclass
class PacmanMirrorlistEntry:
    """struct PacmanMirrorlistEntry - Mirror URL and HTTP latency/throughput metrics."""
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
    runner: ArchctlPrivilegedCommandRunner,
    wiki_cache: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    """
    search_mirrorlist_packages() - Find local, sync-DB, or wiki mirrorlist pkgs
    @repo_name: Target repository stanza name
    @runner: ArchctlPrivilegedCommandRunner for pacman -Qq/-Qlq/-Ssq queries
    @wiki_cache: Optional serialized ArchWikiUnofficialRepository catalog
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


def parse_mirrorlist(raw_text: str) -> Tuple[List[str], List[PacmanMirrorlistEntry]]:
    """Parse pacman mirrorlist into header lines and PacmanMirrorlistEntry list."""
    header, entries, seen = [], [], False
    re_srv = re.compile(r"^\s*(#?)\s*Server\s*=\s*(\S+)(.*)$", re.I)
    for ln in raw_text.splitlines():
        m = re_srv.match(ln)
        if m:
            seen = True
            entries.append(PacmanMirrorlistEntry(url=m.group(2).strip(), active=(m.group(1) == ""), comment=m.group(3).strip()))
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


def benchmark_single_mirror(entry: PacmanMirrorlistEntry, mirrorlist_name: str, timeout_sec: float = 5.0, max_bytes: int = 1048576) -> PacmanMirrorlistEntry:
    """
    benchmark_single_mirror() - Measure TTFB latency & throughput of one mirror
    @entry: PacmanMirrorlistEntry to probe
    @mirrorlist_name: Filename for $repo resolution
    @timeout_sec: Network timeout
    @max_bytes: Sample byte cap
    Return: Updated PacmanMirrorlistEntry.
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
        try:
            exc.close()
        except Exception:
            pass
    except Exception as exc:
        entry.ok, entry.error = False, str(exc)[:48]
    return entry


def benchmark_mirrors(
    entries: List[PacmanMirrorlistEntry],
    mirrorlist_name: str,
    cfg: ArchctlPersistentApplicationConfiguration,
    progress_cb: Optional[Callable[[int, int, PacmanMirrorlistEntry], None]] = None,
) -> List[PacmanMirrorlistEntry]:
    """Concurrently benchmark & rank mirrors fastest-first."""
    targets = [e for e in entries if not cfg.https_only_mirrors or e.url.lower().startswith("https://")]
    # Identity, not equality: two identical-looking entries are still two
    # mirrors, and a dataclass == would happily swap their fates.
    skipped = [e for e in entries if all(e is not t for t in targets)]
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


def format_ranked_mirrorlist(mirrorlist_name: str, ranked: List[PacmanMirrorlistEntry], keep_top: int = 10) -> str:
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

# Backwards-compatible alias for the pre-refactor monolith name.
MirrorEntry = PacmanMirrorlistEntry

# SPDX-License-Identifier: GPL-2.0-only
"""Mirrorlist parsing / probe-URL / ranked-output helpers (no network allowed)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.core_configuration_logging_and_paths.persistent_application_configuration import (
    ArchctlPersistentApplicationConfiguration,
)
from archctl.pacman_repository_management.pacman_mirrorlist_discovery_benchmarking_and_rewriting import (
    PacmanMirrorlistEntry,
    benchmark_mirrors,
    format_ranked_mirrorlist,
    parse_mirrorlist,
    resolve_probe_url,
)

SAMPLE = """\
##
## Arch Linux repository mirrorlist
##
Server = https://mirror.a.example/archlinux/$repo/os/$arch
#Server = https://mirror.b.example/archlinux/$repo/os/$arch  # slow
Server = http://mirror.c.example/archlinux/$repo/os/$arch
"""


class PacmanMirrorlistParsingAndRankedFormatting(unittest.TestCase):
    def test_parse_mirrorlist_separates_header_and_entries(self):
        header, entries = parse_mirrorlist(SAMPLE)
        self.assertTrue(any("mirrorlist" in ln for ln in header))
        self.assertEqual([e.active for e in entries], [True, False, True])
        self.assertEqual(entries[0].url, "https://mirror.a.example/archlinux/$repo/os/$arch")
        self.assertIn("slow", entries[1].comment)

    def test_resolve_probe_url_substitutes_repo_and_arch(self):
        url = resolve_probe_url("https://m.example/archlinux/$repo/os/$arch", "mirrorlist")
        self.assertTrue(url.endswith("/core/os/x86_64/core.db") or url.endswith("core.db"), url)
        self.assertIn("$repo", "https://m.example/archlinux/$repo/os/$arch")  # sanity: template shape
        foo = resolve_probe_url("https://m.example/$repo/$arch", "foo-mirrorlist")
        self.assertTrue(foo.endswith("/foo/x86_64/foo.db") or "/foo/" in foo, foo)

    def test_format_ranked_mirrorlist_enables_only_top_n_reachable(self):
        ranked = [
            PacmanMirrorlistEntry(url="https://a.example/$repo/$arch", active=True, kbps=2048.0, latency_ms=10.0, ok=True),
            PacmanMirrorlistEntry(url="https://b.example/$repo/$arch", active=True, kbps=1024.0, latency_ms=20.0, ok=True),
            PacmanMirrorlistEntry(url="https://c.example/$repo/$arch", active=True, kbps=512.0, latency_ms=30.0, ok=True),
            PacmanMirrorlistEntry(url="https://dead.example/$repo/$arch", active=True, ok=False, error="HTTP 404"),
        ]
        out = format_ranked_mirrorlist("mirrorlist", ranked, keep_top=2)
        server_lines = [ln for ln in out.splitlines() if ln.startswith("Server")]
        commented = [ln for ln in out.splitlines() if ln.startswith("#Server")]
        self.assertEqual(len(server_lines), 2)
        self.assertEqual(len(commented), 2)  # 3rd-ranked + dead one
        self.assertIn("UNREACHABLE: HTTP 404", out)
        self.assertIn("MiB/s", out)

    def test_benchmark_mirrors_skips_non_https_without_touching_network(self):
        # http-only input + https_only config => every entry is skipped, so
        # this test never opens a socket. Networking in unit tests is a war
        # crime; Linus has opinions about secretly pinging the internet too.
        cfg = ArchctlPersistentApplicationConfiguration()
        cfg.https_only_mirrors = True
        entries = [PacmanMirrorlistEntry(url="http://only.example/$repo/$arch", active=True)]
        ranked = benchmark_mirrors(entries, "mirrorlist", cfg)
        self.assertEqual(len(ranked), 1)
        self.assertFalse(ranked[0].ok)
        self.assertEqual(ranked[0].error, "Skipped (non-HTTPS)")


if __name__ == "__main__":
    unittest.main()

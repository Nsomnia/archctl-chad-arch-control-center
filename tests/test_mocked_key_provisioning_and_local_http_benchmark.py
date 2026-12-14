# SPDX-License-Identifier: GPL-2.0-only
"""Offline coverage for the two scary paths: PGP provisioning and mirror probes.

Keys and HTTP are mocked with local fakes -- a loopback HTTP server and a
scripted runner -- because a unit test that needs the internet is just a
network outage with extra steps.
"""

import functools
import http.server
import io
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archctl.core_configuration_logging_and_paths.persistent_application_configuration import (
    ArchctlPersistentApplicationConfiguration,
)
from archctl.pacman_repository_management.arch_wiki_unofficial_repository_scraper_and_cache import (
    ArchWikiUnofficialRepository,
    ArchWikiUnofficialRepositoryCache,
)
from archctl.pacman_repository_management.pacman_conf_document_parser_model_and_serializer import (
    parse_pacman_conf,
)
from archctl.pacman_repository_management.pacman_mirrorlist_discovery_benchmarking_and_rewriting import (
    PacmanMirrorlistEntry,
    benchmark_mirrors,
)
from archctl.pacman_repository_management.unofficial_repository_key_mirrorlist_provisioning_and_safe_syncer import (
    fetch_url_bytes,
    provision_repo_keys,
    receive_and_locally_sign_keys,
    safe_add_unofficial_repos,
)


class ScriptedRunner:
    """Runner double: matches command prefixes to exit codes, records calls."""

    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []
        self.writes = []
        self.dry_run = False

    def run(self, cmd, need_root=False, stdin_bytes=None, timeout=120):
        self.calls.append(cmd)
        for prefix, rc in self.responses.items():
            if tuple(cmd[: len(prefix)]) == tuple(prefix):
                return rc, "", "scripted failure" if rc else ""
        return 0, "", ""

    def write_system_file(self, target, content, backup=True):
        self.writes.append((Path(target), content, backup))
        return True, f"[dry-run] Saved {target}" if self.dry_run else f"Saved {target}"


class MockedKeyProvisioning(unittest.TestCase):
    def setUp(self):
        self.cfg = ArchctlPersistentApplicationConfiguration()
        self.logs = []

    def log(self, msg):
        self.logs.append(msg)

    def test_fetch_url_bytes_returns_payload_and_none_on_error(self):
        with mock.patch(
            "archctl.pacman_repository_management.unofficial_repository_key_mirrorlist_provisioning_and_safe_syncer.urllib.request.urlopen",
            return_value=io.BytesIO(b"key-bytes"),
        ):
            self.assertEqual(fetch_url_bytes("https://example/key.asc"), b"key-bytes")
        with mock.patch(
            "archctl.pacman_repository_management.unofficial_repository_key_mirrorlist_provisioning_and_safe_syncer.urllib.request.urlopen",
            side_effect=OSError("no network"),
        ):
            self.assertIsNone(fetch_url_bytes("https://example/key.asc"))

    def test_unsigned_repo_needs_no_keys(self):
        repo = ArchWikiUnofficialRepository(name="u", signed=False)
        ok, detail = provision_repo_keys(repo, self.cfg, ScriptedRunner(), self.log)
        self.assertTrue(ok)
        self.assertEqual(detail, "Unsigned")

    def test_key_already_in_archlinux_keyring_short_circuits(self):
        repo = ArchWikiUnofficialRepository(name="k", signed=True, key_in_archlinux_keyring=True)
        runner = ScriptedRunner()
        ok, detail = provision_repo_keys(repo, self.cfg, runner, self.log)
        self.assertTrue(ok)
        self.assertEqual(detail, "In archlinux-keyring")
        self.assertEqual(runner.calls, [])

    def test_key_ids_are_received_then_locally_signed(self):
        repo = ArchWikiUnofficialRepository(name="k", signed=True, key_ids=["DEADBEEF"])
        runner = ScriptedRunner()
        ok, detail = provision_repo_keys(repo, self.cfg, runner, self.log)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "Trusted 1 key(s)")
        self.assertEqual(runner.calls[0][:4], ["pacman-key", "--recv-keys", "DEADBEEF", "--keyserver"])
        self.assertEqual(runner.calls[1], ["pacman-key", "--lsign-key", "DEADBEEF"])

    def test_keyserver_failure_without_fallback_is_reported(self):
        repo = ArchWikiUnofficialRepository(name="k", signed=True, key_ids=["DEADBEEF"])
        runner = ScriptedRunner({("pacman-key", "--recv-keys"): 1})
        ok, detail = provision_repo_keys(repo, self.cfg, runner, self.log)
        self.assertFalse(ok)
        self.assertIn("Keyserver fetch failed", detail)

    def test_keyserver_failure_falls_back_to_deferred_keyring_package(self):
        repo = ArchWikiUnofficialRepository(name="k", signed=True, key_ids=["DEADBEEF"], keyring_pkgs=["k-keyring"])
        runner = ScriptedRunner({("pacman-key", "--recv-keys"): 1})
        ok, detail = provision_repo_keys(repo, self.cfg, runner, self.log)
        self.assertTrue(ok)
        self.assertIn("Deferred keyring", detail)

    def test_keyfile_is_imported_and_signed(self):
        repo = ArchWikiUnofficialRepository(name="k", signed=True, keyfiles=["https://example/key.asc"])
        runner = ScriptedRunner()
        with mock.patch(
            "archctl.pacman_repository_management.unofficial_repository_key_mirrorlist_provisioning_and_safe_syncer.fetch_url_bytes",
            return_value=b"key-bytes",
        ), mock.patch(
            "archctl.pacman_repository_management.unofficial_repository_key_mirrorlist_provisioning_and_safe_syncer.extract_gpg_fingerprints",
            return_value=["AAAA"],
        ):
            ok, detail = provision_repo_keys(repo, self.cfg, runner, self.log)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "Keyfile imported & signed")
        self.assertIn(["pacman-key", "--lsign-key", "AAAA"], runner.calls)

    def test_keyring_package_url_is_installed(self):
        repo = ArchWikiUnofficialRepository(name="k", signed=True, keyring_urls=["https://example/k.pkg.tar.zst"])
        runner = ScriptedRunner()
        with mock.patch(
            "archctl.pacman_repository_management.unofficial_repository_key_mirrorlist_provisioning_and_safe_syncer.fetch_url_bytes",
            return_value=b"pkg-bytes",
        ):
            ok, detail = provision_repo_keys(repo, self.cfg, runner, self.log)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "Keyring URL installed")
        self.assertEqual(runner.calls[0][:3], ["pacman", "-U", "--noconfirm"])

    def test_safe_add_dry_run_persists_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(Path(tmp) / "config"),
            "XDG_DATA_HOME": str(Path(tmp) / "data"),
        }):
            cache = ArchWikiUnofficialRepositoryCache()
            repo = ArchWikiUnofficialRepository(
                name="dryrepo", signed=False,
                conf_block="[dryrepo]\nServer = https://example.invalid/$arch",
            )
            cache.repos[repo.name] = repo
            cache.save()
            conf_path = Path(tmp) / "pacman.conf"
            conf_path.write_text("[options]\nColor\n", encoding="utf-8")
            conf = parse_pacman_conf(conf_path.read_text(encoding="utf-8"))
            runner = ScriptedRunner()
            runner.dry_run = True
            cfg = ArchctlPersistentApplicationConfiguration()
            cfg.pacman_conf = str(conf_path)

            outcomes = safe_add_unofficial_repos([repo], conf, cfg, cache, runner, lambda _: None)

            self.assertTrue(outcomes["dryrepo"][0])
            self.assertIn("dry-run", outcomes["dryrepo"][1])
            self.assertEqual(conf_path.read_text(encoding="utf-8"), "[options]\nColor\n")
            self.assertEqual(ArchWikiUnofficialRepositoryCache().repos["dryrepo"].sync_status, "unadded")

    def test_receive_helper_reports_lsign_failure(self):
        runner = ScriptedRunner({("pacman-key", "--lsign-key"): 1})
        ok, detail = receive_and_locally_sign_keys(["AAAA"], self.cfg, runner, self.log)
        self.assertFalse(ok)
        self.assertIn("lsign failed", detail)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class LocalHttpMirrorBenchmark(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.root = Path(self._tmpdir.name)
        (self.root / "repo").mkdir()
        (self.root / "repo" / "core.db").write_bytes(b"x" * 4096)
        (self.root / "empty").mkdir()
        handler = functools.partial(QuietHandler, directory=str(self.root))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def test_benchmark_ranks_loopback_mirror_and_marks_404(self):
        cfg = ArchctlPersistentApplicationConfiguration()
        cfg.https_only_mirrors = False
        cfg.mirror_threads = 2
        cfg.mirror_timeout_sec = 5.0
        cfg.mirror_sample_kb = 64
        good = PacmanMirrorlistEntry(url=f"{self.base}/repo", active=True)
        bad = PacmanMirrorlistEntry(url=f"{self.base}/empty", active=True)
        ranked = benchmark_mirrors([good, bad], "mirrorlist", cfg)
        by_url = {entry.url: entry for entry in ranked}
        self.assertTrue(by_url[f"{self.base}/repo"].ok)
        self.assertGreater(by_url[f"{self.base}/repo"].kbps, 0)
        self.assertFalse(by_url[f"{self.base}/empty"].ok)
        self.assertIn("404", by_url[f"{self.base}/empty"].error)
        self.assertEqual(ranked[0].url, f"{self.base}/repo")  # reachable sorts first


if __name__ == "__main__":
    unittest.main()

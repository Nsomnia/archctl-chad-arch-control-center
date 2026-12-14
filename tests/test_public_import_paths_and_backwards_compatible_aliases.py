# SPDX-License-Identifier: GPL-2.0-only
"""Package import surface: canonical verbose names plus monolith-era aliases.

The 0.2.0 split renamed the classes properly but kept short aliases
(AppConfig, SysRunner, PacmanConf, ...) so anything importing the old
monolith names keeps working. If this test fails, somebody broke a promise.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import archctl
from archctl.core_configuration_logging_and_paths.audit_action_logger import (
    ActionLogger,
    ArchctlAuditActionLogger,
)
from archctl.core_configuration_logging_and_paths.persistent_application_configuration import (
    AppConfig,
    ArchctlPersistentApplicationConfiguration,
)
from archctl.pacman_repository_management.arch_wiki_unofficial_repository_scraper_and_cache import (
    WikiRepo,
    WikiRepoCache,
    ArchWikiUnofficialRepository,
    ArchWikiUnofficialRepositoryCache,
)
from archctl.pacman_repository_management.pacman_conf_document_parser_model_and_serializer import (
    PacmanConf,
    PacmanConfigurationDocument,
)
from archctl.pacman_repository_management.pacman_conf_repository_stanza import (
    PacmanRepositoryStanza,
    RepoStanza,
)
from archctl.pacman_repository_management.pacman_mirrorlist_discovery_benchmarking_and_rewriting import (
    MirrorEntry,
    PacmanMirrorlistEntry,
)
from archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer import (
    ArchctlPrivilegedCommandRunner,
    SysRunner,
)


class PublicImportPathsAndBackwardsCompatibleAliases(unittest.TestCase):
    def test_package_version_exports(self):
        self.assertEqual(archctl.APP_NAME, "archctl")
        self.assertEqual(archctl.APP_VERSION, "0.3.0-btw")

    def test_version_stays_in_lockstep_across_pyproject_and_pkgbuild(self):
        root = Path(__file__).resolve().parent.parent
        base_version = archctl.APP_VERSION.split("-")[0]
        self.assertIn(f'version = "{base_version}"', (root / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertIn(f"pkgver={base_version}", (root / "PKGBUILD").read_text(encoding="utf-8"))

    def test_old_names_are_aliases_not_copies(self):
        self.assertIs(AppConfig, ArchctlPersistentApplicationConfiguration)
        self.assertIs(ActionLogger, ArchctlAuditActionLogger)
        self.assertIs(SysRunner, ArchctlPrivilegedCommandRunner)
        self.assertIs(RepoStanza, PacmanRepositoryStanza)
        self.assertIs(PacmanConf, PacmanConfigurationDocument)
        self.assertIs(MirrorEntry, PacmanMirrorlistEntry)
        self.assertIs(WikiRepo, ArchWikiUnofficialRepository)
        self.assertIs(WikiRepoCache, ArchWikiUnofficialRepositoryCache)


if __name__ == "__main__":
    unittest.main()

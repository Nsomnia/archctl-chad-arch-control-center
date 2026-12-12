# Changelog

All notable changes to archctl are recorded here, newest first, in the
spirit of [Keep a Changelog](https://keepachangelog.com/) — a format
chosen because "git log" alone makes reviewers read commit messages
written at 3am, and nobody deserves that. Release dates use the actual
commit dates. Linus Torvalds has opinions about changelogs; these are
at least better than "misc fixes".

## [Unreleased]

### Planned
- System tweak modules (sysctl first) behind the registry described in
  [docs/system-tweaks-and-performance-roadmap.md](docs/system-tweaks-and-performance-roadmap.md).
  See [TODO.md](TODO.md) for the full hit-list. Nothing in Unreleased
  writes to the system until it has diff preview + backup + tests.

## [0.2.0] - 2026-12-12

The Great Megalith-Slaying: the single-file monolith became a package,
the TUI grew a main menu, and the project grew a test suite and docs.

### Added
- **Main menu TUI hierarchy.** The interactive controller now opens on a
  main menu: **Pacman** (repos/mirrors/wiki tabs, `Esc` returns),
  **System Tweaks & Performance** (planned-module showcase),
  **Logs & About**, and Quit. Key dispatch was split into
  `_dispatch_key_press()` so screen routing is unit-testable.
- **`--usage` flag.** A pocket synopsis (usage line, commands, examples,
  dev pointers) alongside the existing `-h`/`--help` nested overview.
  `--help` wins if both are given — opera beats pamphlet.
- **`pacman` CLI grouping.** `archctl pacman repos|mirrors|wiki …` is the
  canonical spelling, mirroring the TUI menu. The legacy top-level
  `repos|mirrors|wiki` commands keep working unchanged.
- **`tweaks` CLI command (read-only).** `archctl tweaks list|show <slug>`
  prints the registered system-tweak roadmap: sysctl, makepkg.conf,
  kernel command-line, modprobe/modprobe-db, GPU, and GRUB/Limine
  bootloader modules. All are honestly labelled
  `planned-not-yet-implemented`; none writes anything.
- **System-tweak module registry** under
  `archctl/system_tweaks_and_performance_optimization/` — one immutable
  `SystemTweakModuleDefinition` per planned area, built by one small
  builder module per area, assembled in `system_tweak_module_registry.py`.
- **Test suite** in `tests/` (stdlib `unittest`, 62 tests, no network, no
  root): pacman.conf parsing incl. the factory-example regression,
  round-trip/toggle/move/convert, mirrorlist parsing & ranked formatting,
  Arch Wiki markup parsing, CPU vN ladder, CLI help/usage/grouping,
  TUI main-menu routing with a fake curses window, the tweak registry,
  and backwards-compatible import aliases.
- **Documentation tree** in `docs/` (index, architecture & module map,
  CLI reference, Pacman deep-dive, tweak roadmap, developer guide for
  humans and LLMs, testing, troubleshooting & safety), all cross-linked
  to and from the README.
- **`pyproject.toml`** with an `archctl` console script
  (`pip install .` optional; running from the repo works with zero installs).
- Pure helper `x86_64_level_from_cpu_flag_set()` split out of the CPU
  probe so the v2/v3/v4 ladder is testable without donating a processor.

### Changed
- **Megalith split into a package.** `archctl-main.py` is now a thin shim
  delegating to `archctl.cli_command_line_interface…:main`. Implementation
  moved into verbose subpackages: `cli_command_line_interface/`,
  `core_configuration_logging_and_paths/`,
  `pacman_repository_management/`, `system_probes_and_privileged_execution/`,
  `curses_terminal_user_interface/`,
  `system_tweaks_and_performance_optimization/`.
- **Verbose class renames** (old monolith names kept as aliases):
  `AppConfig` → `ArchctlPersistentApplicationConfiguration`,
  `ActionLogger` → `ArchctlAuditActionLogger`,
  `SysRunner` → `ArchctlPrivilegedCommandRunner`,
  `RepoStanza` → `PacmanRepositoryStanza`,
  `PacmanConf` → `PacmanConfigurationDocument`,
  `MirrorEntry` → `PacmanMirrorlistEntry`,
  `WikiRepo`/`WikiRepoCache` → `ArchWikiUnofficialRepository` /
  `ArchWikiUnofficialRepositoryCache`,
  `CursesColors` → `ArchctlCursesColorPalette`,
  `ArchCtlTUI` → `ArchctlInteractiveCursesController`.
- Version bumped to `0.2.0-btw`. Unknown-command and non-TTY errors now
  point at `--usage`.

### Fixed
- **Stock `/etc/pacman.conf` factory example no longer parsed as a
  repository** (the fix that kicked off this release cycle): the
  commented `# [repo-name]` / `Server = ServerName` /
  `Include = IncludePath` documentation block is kept as prose comments
  on round-trip instead of appearing as `0. [OFF] [repo-name]`.
  Placeholder names and non-URL/non-path directive values are rejected;
  real disabled repos (`#[extra-testing]`, SigLevel-first `#[custom]`,
  …) still list and toggle normally. (Commit `71d6b21`.)
- Two lost imports from the split (`datetime` in the mirrorlist module;
  `fetch_url_bytes`/`github_blob_to_raw`/`urllib` in TUI/provisioner
  paths), caught by the new tests + an undefined-global audit. The
  functions were only ever reachable on rare paths — which is precisely
  how import bugs celebrate their birthdays.

## [0.1.0-btw] - 2026-12-11

### Added
- Initial monolithic `archctl-main.py`: pacman.conf parser/mutator,
  mirrorlist discovery & concurrent speed-rater, Arch Wiki unofficial
  repository scraper with XDG cache, PGP key/keyring/mirrorlist
  provisioner with one-by-one `pacman -Sy` validation and auto-disable
  on failure, 4-tab curses TUI, nested colour CLI help, XDG config and
  audit logging, atomic privileged file writer with backups.

> "Talk is cheap. Show me the PKGBUILD." — changelog motto since 0.1.0-btw, because it remains true at every version.

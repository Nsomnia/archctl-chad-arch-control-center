# Changelog

All notable changes to archctl are recorded here, newest first, in the
spirit of [Keep a Changelog](https://keepachangelog.com/) — a format
chosen because "git log" alone makes reviewers read commit messages
written at 3am, and nobody deserves that. Release dates use the actual
commit dates. Linus Torvalds has opinions about changelogs; these are
at least better than "misc fixes".

## [Unreleased]

Nothing yet. The next tweak modules are listed in [TODO.md](TODO.md).

## [0.3.0] - 2026-12-14

"Production ready" is a journey, not a sticker -- but this release is the one
where the tweaks section stopped being a museum exhibit and started writing
kernel parameters with a seatbelt on.

### Added
- **Standard repository metadata header.** Stanzas can carry the aligned
  `#  Name:` / `#  Desc:` / `# KeyID:` block (colon alignment included),
  parsed and rendered by `PacmanRepositoryStanza.metadata()/set_metadata()`.
- **`archctl pacman repos normalize [--check|--yes]`** scans every stanza for
  missing/mismatched metadata and non-canonical `Key = value` spacing, shows a
  unified diff per repo and writes only when confirmed (`--yes` for scripts,
  `--check` as a CI gate). The TUI got the same power on `N`.
- **`archctl pacman repos add <name> …`** appends a canonical stanza with
  `--server`/`--include`/`--siglevel`/`--desc`/`--key-id`, optional
  `--trust-key` and `--sync`.
- **`archctl pacman keys trust <keyid…>`** (and the provisioning fallback):
  `pacman-key --recv-keys` followed by `--lsign-key`, because half of that
  dance leaves a repo that fails to sync for mysterious reasons. This is the
  ArchZFS recipe as one reviewed command.
- **Sysctl module, implemented end to end** (`tweaks sysctl`): comment- and
  ignore-errors-aware parser, systemd-style file precedence, live
  `/proc/sys` overlay with drift detection, deterministic drop-in rendering,
  unified-diff preview, backup + atomic write via the one writer,
  `sysctl -p` validation with automatic rollback, plus a TUI parameter
  browser (`e` edit, `a` all/live, `r` refresh).
- **Audit-log rotation.** `ArchctlAuditActionLogger` rotates an oversized log
  into numbered archives at startup (`audit_log_max_kib`,
  `audit_log_keep_archives` in config), so XDG state stays bounded instead of
  growing until the heat death of the SSD. The logger is lock-protected for
  the threaded TUI path.
- **`archctl logs tail [N]` / `logs path`** reads the persistent audit trail
  (and lists rotated archives) from the CLI, not just the current TUI session.
- **Single-window TUI provisioning.** The wiki safe-add run now happens in a
  worker thread behind one modal window: live, scrollable log while running;
  the same window becomes the report afterwards. No stacked popups, no
  unreadable layer cake.
- **`AGENTS.md`** -- the autonomy charter and house rules for the LLM agents
  that develop this project.
- **Packaging/docs:** `PKGBUILD` (AUR-ready template) and `man/archctl.1`
  generated from the CLI reference.
- **Test suite grew to 128 tests**, including the previously-missing mocked
  PGP provisioning paths and a loopback-only HTTP mirror benchmark fixture.

### Changed
- **Licence reconciled: `GPL-2.0-only`.** The `LICENSE` file said MIT while
  every source header and `pyproject.toml` said GPL-2.0-only; the file now
  matches the code (and includes the full GPL-2 text).
- After a wiki provisioning run the TUI switches the Wiki tab to `ALL`, so
  freshly added repos stay visible with their status instead of vanishing
  from the "unadded" filter without explanation.
- `write_system_file()` preserves the target's permissions, creates missing
  parent directories, cleans up its temp file on every failure path, and
  reports a missing sudo/doas/pkexec instead of a cryptic `install` failure.
- Version bumped to `0.3.0-btw` (`pyproject.toml` 0.3.0).

### Fixed
- **`pacman.conf` round-trip now preserves the file exactly**: trailing blank
  lines, CRLF remnants and a missing final newline included. `serialize()`
  used to `rstrip("\n")` and append one newline, quietly rewriting the tail of
  every file it touched. Found by the live-`/etc/pacman.conf` round-trip test.
- Double-commented lines (`## prose`) in a disabled stanza are no longer
  promoted to bogus directives.
- Unknown `repos`/`mirrors`/`wiki` subcommands now exit `2` with usage instead
  of falling through and launching the TUI (or dying on a non-TTY).
- `search_mirrorlist_packages()` annotations referenced an unimported `Any`;
  the TUI referenced `PacmanMirrorlistEntry` without importing it.
- `benchmark_mirrors()` classifies skipped entries by identity, not dataclass
  equality (two identical mirrors are still two mirrors).
- `HTTPError` responses are closed after a failed probe (no more
  `ResourceWarning` confetti).
- `--dry-run` no longer persists wiki sync status: a simulated provisioning run
  leaves the XDG cache exactly as it found it.
- A corrupt `config.json` is quarantined as `config.json.corrupt-<stamp>` and
  recreated instead of being silently reset forever; config and wiki-cache
  saves are atomic (temp file + `os.replace`).

### Security
- A requested backup that fails now **aborts the write** (fail closed) instead
  of logging a warning and overwriting anyway.
- `--dry-run` no longer creates backup files: it truly touches nothing.
- Privileged writes keep the destination mode instead of forcing `0644`.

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

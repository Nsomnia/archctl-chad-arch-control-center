# Architecture & module map

[← Documentation index](README.md) · [↑ Main README](../README.md)

## Design in one breath

A stdlib-only Python package (`archctl/`) with a thin executable shim at
the repo root. Dependencies point one way: constants/config at the
bottom, domain logic in the middle, TUI and CLI at the top. The Pacman
section is fully implemented; in the tweak section `sysctl` is
implemented (read → diff preview → backup → validated write → rollback)
and the rest stay registered metadata until each earns the safety
requirements in [the roadmap](system-tweaks-and-performance-roadmap.md).

Think of it as a kernel tree where the scheduler already works and the
GPU driver is still a strongly worded comment. Honest comments only.

## Tree

```
archctl-main.py                     Thin shim -> archctl package entrypoint (compat)
pyproject.toml                      `archctl` console script; zero runtime dependencies
AGENTS.md                           autonomy charter + house rules for LLM agents
PKGBUILD                            Arch package recipe (AUR-ready template)
man/archctl.1                       man page (keep in sync with docs/cli-reference.md)
archctl/
├── __init__.py                     APP_NAME / APP_VERSION re-exports only (light on purpose)
├── __main__.py                     `python3 -m archctl`
├── cli_command_line_interface/
│   ├── nested_help_and_usage_overview_renderer.py
│   │                                   Terminal caps detection, --help & --usage renderers
│   └── command_line_argument_parser_and_program_entrypoint.py
│                                       argparse wiring + main() dispatch (pacman grouping!)
├── core_configuration_logging_and_paths/
│   ├── application_constants.py        APP_NAME/VERSION, default paths, quips, official repos
│   ├── xdg_config_and_data_directory_paths.py   $XDG_CONFIG_HOME/$XDG_DATA_HOME resolution
│   ├── persistent_application_configuration.py  ArchctlPersistentApplicationConfiguration (JSON config)
│   └── audit_action_logger.py          ArchctlAuditActionLogger (ring buffer + rotated XDG log)
├── system_probes_and_privileged_execution/
│   ├── cpu_microarchitecture_and_host_architecture_probes.py
│   │                                   /proc/cpuinfo -> x86-64-vN (pure helper + probe), uname arch
│   └── privileged_command_runner_and_atomic_system_file_writer.py
│                                       sudo/doas/pkexec lookup, subprocess runner, backup+atomic writes
├── pacman_repository_management/
│   ├── pacman_conf_repository_stanza.py            PacmanRepositoryStanza (one [repo])
│   ├── pacman_conf_document_parser_model_and_serializer.py
│   │                                   PacmanConfigurationDocument, parse_pacman_conf
│   ├── pacman_mirrorlist_discovery_benchmarking_and_rewriting.py
│   ├── arch_wiki_unofficial_repository_scraper_and_cache.py
│   └── unofficial_repository_key_mirrorlist_provisioning_and_safe_syncer.py
├── curses_terminal_user_interface/
│   ├── curses_color_palette_and_modal_widget_primitives.py
│   └── interactive_tui_main_menu_and_tab_controller.py
│                                       Main menu -> Pacman / Tweaks / Logs screens + key dispatch
└── system_tweaks_and_performance_optimization/
    ├── system_tweak_module_definition.py     Immutable metadata record + status constants
    ├── sysctl_kernel_parameter_tweak_module.py          (implemented: parser, drift,
    │                                       drop-in plan, validated writer, rollback)
    ├── makepkg_conf_compilation_tuning_module.py        (planned)
    ├── kernel_command_line_boot_parameter_tweak_module.py (planned)
    ├── modprobe_and_modprobe_db_module_parameter_module.py (planned)
    ├── gpu_driver_clock_and_power_configuration_module.py (planned, per-vendor forever)
    ├── bootloader_grub_and_limine_configuration_module.py (planned; GRUB + Limine)
    └── system_tweak_module_registry.py        Ordered registry + lookup + human formatting
tests/  stdlib unittest suite — see testing.md
docs/   you are here
```

## Dependency rules (enforced by eyelid-fluttering at code review)

1. `application_constants` imports nothing from the package. Everything may import it.
2. Config/logging/paths (`core_…`) import constants + each other only. Never TUI/CLI.
3. Probes import constants/config types only.
4. Pacman domain modules import core + probes. The stanza/document modules import nothing from TUI/CLI.
5. Metadata-only tweak builders import only `system_tweak_module_definition`;
   an *implemented* tweak module (currently `sysctl`) may also import core
   constants/config types and the privileged runner, but never TUI/CLI.
   The registry imports the builders. No builder imports the registry
   (circular-import awareness is a virtue, not a personality disorder).
6. TUI and CLI sit on top and may import everything — but domain modules
   must never import them. If pacman logic needs a screen, the screen
   calls the logic, not vice versa.
7. Type annotations use `from __future__ import annotations` in every module.

## Naming house rules

- **Verbose beats clever.** Directories, files and classes say what they
  do: `PacmanConfigurationDocument`, not `Conf`. Future-you at 3am is
  the customer.
- Monolith-era short names (`AppConfig`, `SysRunner`, `PacmanConf`, …)
  survive as aliases (`AppConfig = ArchctlPersistentApplicationConfiguration`)
  so old imports keep working; new code uses the verbose names.
  Alias tests live in
  [tests/test_public_import_paths_and_backwards_compatible_aliases.py](../tests/test_public_import_paths_and_backwards_compatible_aliases.py).
- One public class per module is the aspiration; helper functions live
  next to the class that needs them.

## Where does new code go?

| I want to… | Put it in |
|---|---|
| Add a global flag or CLI subcommand | `cli_command_line_interface/…entrypoint.py` (+ help renderers + [cli-reference.md](cli-reference.md) + tests) |
| Add a tweak area | New builder module in `system_tweaks_and_performance_optimization/` + one registry line + roadmap/TODO updates |
| Change pacman.conf parsing | `pacman_repository_management/pacman_conf_document_parser_model_and_serializer.py` (+ round-trip tests!) |
| Add a TUI screen | `curses_terminal_user_interface/interactive_tui_main_menu_and_tab_controller.py` (screen constant + draw + dispatch + routing test) |
| Probe the host (CPU/GPU/bootloader) | `system_probes_and_privileged_execution/` (pure helpers where possible) |
| Write to a system file | Only via `ArchctlPrivilegedCommandRunner.write_system_file` (backup + atomic) — see [troubleshooting & safety](troubleshooting-and-safety.md) |

## Runtime state

All mutable state is XDG: JSON config, wiki cache, audit log (rotated at a
configurable size into numbered archives), and file backups. The sysctl
module additionally owns exactly one system file, its numbered drop-in
(`/etc/sysctl.d/99-archctl.conf` by default), because a kernel parameter that
forgets itself at reboot is just a rumour. Nothing else is written to disk by
the read paths. Details: [troubleshooting-and-safety.md](troubleshooting-and-safety.md).

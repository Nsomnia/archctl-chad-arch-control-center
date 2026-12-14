# Testing

[← Documentation index](README.md) · [↑ Main README](../README.md)

Run the whole suite (stdlib only — no `pip install`, no root, no network):

```bash
python3 -m unittest discover -s tests -v
# Ran 128 tests … OK
```

If you have pytest lying around it can also discover the suite
(`pytest tests/`), but nothing here *needs* it. Tests that need the
network, root, or your actual `/etc` are bugs wearing a trench coat.
"Network" means the outside world: the mirror benchmark test spins up a
loopback-only HTTP server on port 0, which is a fixture, not a dependency.
The one test that reads the real `/etc/pacman.conf` skips when it is absent.

## What's covered

| File | Covers |
|---|---|
| `test_pacman_conf_factory_documentation_example.py` | Regression: stock `[repo-name]` prose is not a repo; round-trip; EOF/end-of-section placements; toggling doesn't uncomment prose; `add_stanza_block`; live `/etc/pacman.conf` if present |
| `test_pacman_conf_round_trip_toggling_and_reordering.py` | Parse order/states, byte-for-byte serialize (trailing blanks, CRLF, missing final newline), server/include extraction, toggle, move, Server→Include conversion, stanza append separators, blank-line-closes-disabled decision |
| `test_pacman_mirrorlist_parsing_and_ranked_formatting.py` | Mirrorlist parse (header/active/comments), probe-URL substitution, ranked formatting top-N semantics, HTTPS-only skip (network-free) |
| `test_arch_wiki_raw_markup_parsing_and_stanza_preparation.py` | Signed/unsigned sections, stanza + fingerprint extraction, unsigned `SigLevel` injection, markup stripping — all offline fixtures |
| `test_command_line_entrypoint_usage_help_and_pacman_grouping.py` | `--usage`, `-h`/`--help`, `-V`, parser shape, `pacman …` grouping + legacy aliases, factory exclusion via CLI, `tweaks list/show/errors`, unknown-command handling (temp XDG dirs) |
| `test_repository_formatting_and_key_trust_cli.py` | `repos normalize --check/--yes`, dry-run, idempotence, `repos add` canonical metadata + duplicate/usage errors, key-trust dry-run, unknown subcommands → exit 2, clean mirror/wiki errors |
| `test_interactive_tui_main_menu_screen_routing.py` | Fake-window routing: main menu → Pacman tabs → tweaks → sysctl browser → logs, `Esc` one-level-back, quit/save/discard/cancel prompts, planned-module details popup |
| `test_cpu_microarchitecture_level_from_flag_sets.py` | Pure x86-64 v1–v4 ladder + host probe sanity |
| `test_system_tweak_module_registry.py` | All six slugs present/unique; sysctl honestly IMPLEMENTED, the rest honestly PLANNED; safety requirements declared, bootloader covers GRUB+Limine, lookup + listing |
| `test_sysctl_kernel_parameter_module.py` | Parser (comments, `-` ignore-errors, slash keys), directory precedence, persistent merge, live reads + whitespace, drift, deterministic drop-in, plan diff, validated apply, rollback (existing + brand-new file), dry-run touches nothing |
| `test_audit_log_rotation_and_writer_safety.py` | Audit-log rotation/archive shifting/small-log no-op; writer backup + mode preservation + parent creation + dry-run no-op + fail-closed backup + missing privilege tool |
| `test_mocked_key_provisioning_and_local_http_benchmark.py` | Mocked PGP paths (keyfile, keyring pkg, keyserver, lsign failure, keyring fallback) and a loopback HTTP fixture proving benchmark ranking + 404 handling without the internet |
| `test_public_import_paths_and_backwards_compatible_aliases.py` | Verbose class names are canonical; monolith aliases (`AppConfig`, `PacmanConf`, …) still resolve to the same classes |

## Rules for new tests

- **Temp XDG everywhere** (`XDG_CONFIG_HOME`/`XDG_DATA_HOME` → tempdir)
  whenever a path touches `main()`, config loads, caches or loggers —
  see the CLI/TUI suites for the pattern. Real user state is not a fixture.
- **No network.** Mock the runner/transport or pick inputs that skip
  probing (e.g. HTTP-only entries under `https_only_mirrors`).
- **Round-trip first.** Any parser change gets a
  `serialize(parse(text)) == text` assertion. Comments are sacred.
- **Regression-named.** If a bug had a nameable trigger (factory
  example, lost import), the test file/method says so. Future archaeologists
  deserve strata labels.
- **Fakes over fixtures-over-disk where possible.** The TUI suite's
  fake curses window is the template: stub the seam (`curses` module,
  `select_from_list`, `draw_popup_box`), assert routing/state.

## Manual smoke checklist (before a release-ish commit)

```bash
./archctl-main.py --usage
./archctl-main.py -h | head -20
./archctl-main.py -V
./archctl-main.py pacman repos list
./archctl-main.py --dry-run -c /tmp/copy-of-pacman.conf pacman repos toggle core-testing
./archctl-main.py -c /tmp/copy-of-pacman.conf pacman repos normalize --check
./archctl-main.py tweaks list
./archctl-main.py tweaks sysctl list --drift
./archctl-main.py --dry-run tweaks sysctl set vm.swappiness 10
python3 -m unittest discover -s tests -v
```

Yes, `--dry-run` goes before the command; yes, we know; the CLI
reference explains why with diagrams-adjacent confidence:
[cli-reference.md](cli-reference.md).

> A test suite that needs root is just a production incident with
> extra steps. Ours needs neither, and actually suits up in 0.02s.
> Even Linus's `make test` would nod, grudgingly.

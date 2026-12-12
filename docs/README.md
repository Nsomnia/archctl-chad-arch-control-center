# Documentation index

[← Back to the main README](../README.md)

Welcome to the part of the repo where we write things down *before*
future-us breaks them at 3am. Everything here is kept in sync with the
code by the simple expedient of being wrong being embarrassing.

## Start here

| Page | What's in it |
|---|---|
| [Architecture & module map](architecture-and-module-map.md) | Package layout, dependency rules, where new code goes |
| [CLI reference](cli-reference.md) | Every flag and command, including `--usage`, `-h`/`--help`, the `pacman` grouping and `tweaks` |
| [Pacman repository management](pacman-repository-management.md) | `pacman.conf`, mirrorlists and Arch Wiki repos — workflows, the factory-example bug, safety model |
| [System tweaks & performance roadmap](system-tweaks-and-performance-roadmap.md) | sysctl, `makepkg.conf`, kernel cmdline, modprobe, GPU, GRUB/Limine: status, targets, safety constitution |
| [Developer guide (humans & LLMs)](developer-guide-for-humans-and-llms.md) | House rules, naming, humour policy, how to land a change without a revert-shaped monument |
| [Testing](testing.md) | How to run the suite, what it covers, how to add a test that would have caught today's bug |
| [Troubleshooting & safety](troubleshooting-and-safety.md) | Non-TTY errors, XDG state locations, backups, and what to do when a repo sync fails |

## Elsewhere in the repo

- [../README.md](../README.md) — project overview & quick start
- [../CHANGELOG.md](../CHANGELOG.md) — release-by-release archaeology
- [../TODO.md](../TODO.md) — the living hit-list, including per-module checklists
- [../tests/](../tests/) — the executable documentation (62 tests and counting)

## The one-paragraph version

`archctl` is a stdlib-only Python TUI/CLI for Arch Linux. Its Pacman
section manages `pacman.conf` repositories, speed-ranks mirrorlists,
and safe-adds Arch Wiki unofficial repositories one by one with
auto-disable on sync failure. Its System Tweaks section is currently a
registered, documented roadmap (sysctl, `makepkg.conf`, kernel
cmdline, modprobe, GPU, GRUB/Limine) that writes nothing until each
module earns diff previews, backups and tests.

> "Talk is cheap. Show me the PKGBUILD." — documentation edition: talk
> is cheap, show me the test.

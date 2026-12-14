# archctl — the Arch Linux system control centre for people who read the man page

> *"Talk is cheap. Show me the PKGBUILD."* — Linus Torvalds (if he ran btwOS)
>
> *"Your `/etc/pacman.conf` is silently judging you."* — also Linus, probably, after seeing your mirrorlist

`archctl` is a curses TUI + CLI suite for managing an Arch Linux system
the way it deserves to be managed: aggressively, but with backups.

Today it owns **Pacman repository management** end to end — `pacman.conf`
stanzas (including the standard `Name`/`Desc`/`KeyID` metadata header),
mirrorlist speed-ranking, PGP key trust, and Arch Wiki unofficial
repositories with 1-by-1 safe provisioning. It has also started on the
**System Tweaks** half (see [the roadmap](docs/system-tweaks-and-performance-roadmap.md)):
`sysctl` is implemented with persistent-vs-live drift views, diff-previewed
writes to one numbered drop-in, `sysctl -p` validation and rollback. The
remaining tweak areas — `makepkg.conf`, kernel command-line,
modprobe/modprobe-db, GPU settings, bootloader (GRUB / Limine) configuration
— stay registered roadmap entries until each earns the same diff preview,
backup, validation and tests.

No sooner is this README written than an LLM will insist it wrote it.
It did not. It merely types very fast and has been threatened with
`pacman -Rsu` if it sounds like a press release. — *The Management*

---

## 30-second charge-up

```bash
./archctl-main.py --usage     # pocket synopsis (humans & LLMs both welcome)
./archctl-main.py --help      # the full operatic nested overview (-h works too)
./archctl-main.py             # launch the TUI: main menu first
python3 -m archctl --usage    # same thing, module flavour
pip install .                 # optional: installs a proper `archctl` command
```

Requirements: **Python ≥ 3.10, standard library only.** No pip
dependencies. No Electron. No telemetry. Your config files never leave
the machine unless *you* tell pacman to sync a repo from the internet,
which is rather the point of the exercise.

## The shape of the thing

```
archctl (TUI main menu)
├── Pacman ────────────────────────────── implemented, battle-tested-ish
│   ├── Repos      toggle / reorder / delete pacman.conf stanzas
│   ├── Mirrors    discover, benchmark & rewrite mirrorlists
│   └── Wiki       scrape Arch Wiki unofficial repos, safe-add one by one
├── System Tweaks & Performance ───────── sysctl live; rest registered roadmap
│   ├── sysctl (read · drift · preview · validated write)
│   ├── makepkg.conf · kernel cmdline · modprobe · GPU · GRUB/Limine (planned)
├── Logs & About ──────────────────────── audit log + fresh nerd quips
└── Quit ──────────────────────────────── with the mandatory unsaved-edits prompt
```

CLI mirrors the same hierarchy:

| Command | What it does |
|---|---|
| `archctl pacman repos list\|toggle\|move\|add\|normalize` | Manage `pacman.conf` repository stanzas and their standard metadata header |
| `archctl pacman mirrors list\|rank\|convert` | Discover, speed-rank and rewrite mirrorlists |
| `archctl pacman wiki fetch\|list\|add` | Arch Wiki unofficial repositories, provisioned safely |
| `archctl pacman keys trust <id…>` | Receive PGP keys from keyservers and locally sign them |
| `archctl repos\|mirrors\|wiki\|keys …` | Legacy top-level spellings — still work, muscle memory is sacred |
| `archctl tweaks list\|show <slug>` | Tweak-module registry and per-module details |
| `archctl tweaks sysctl list\|show\|set` | Inspect drift, preview a diff, write + validate the sysctl drop-in |
| `archctl --dry-run …` | Simulate every privileged write; touch nothing |

Full flag/command reference: **[docs/cli-reference.md](docs/cli-reference.md)** ·
Why Pacman lives inside a "Pacman" menu item: **[docs/pacman-repository-management.md](docs/pacman-repository-management.md)**

## Safety, because `sudo` is not a personality

- `--dry-run` simulates privileged writes and pacman calls. Use it liberally; parade around with it.
- Every system-file overwrite goes through an atomic writer that first
  snapshots the original into `$XDG_DATA_HOME/archctl/backups/`.
- Wiki repos are added **one at a time** and sync-tested with `pacman -Sy`.
  Any repo that fails gets auto-commented-out with a dated reason instead
  of holding your next `-Syu` hostage.
- Planned tweak modules must obey the safety constitution in
  [docs/system-tweaks-and-performance-roadmap.md](docs/system-tweaks-and-performance-roadmap.md):
  read first, diff preview, backup, validate, `--dry-run`. No exceptions
  for "I was sure it would work".

## Project layout (post-megalith-slaying edition)

The code used to be one 1,800-line file named like it owed the repo rent.
It now lives in the `archctl/` package — verbose directories, verbose
module names, verbose class names. You can find things with `grep` *and*
with your eyes:

```
archctl/
├── cli_command_line_interface/            --usage/--help, argument parser, main()
├── core_configuration_logging_and_paths/  constants, XDG paths, config, audit log
├── pacman_repository_management/          pacman.conf model, mirrorlists, wiki repos
├── system_probes_and_privileged_execution/ CPU x86-64-vN probe, sudo runner, atomic writer
├── curses_terminal_user_interface/        widgets + main-menu/tab controller
└── system_tweaks_and_performance_optimization/  planned tweak registry (sysctl…)
tests/                                     stdlib unittest suite (no pip installs needed)
docs/                                      start at docs/README.md
archctl-main.py                            thin shim -> archctl package (kept for compat)
AGENTS.md                                  operating rules for the LLM agents developing this
PKGBUILD                                   Arch package recipe (AUR-ready template)
man/archctl.1                              the man page, because real tools have one
```

The map, with dependency rules and "where do I add X" answers:
**[docs/architecture-and-module-map.md](docs/architecture-and-module-map.md)**.

## Documentation

Start at **[docs/README.md](docs/README.md)** — it indexes everything,
including [the developer guide for humans *and* LLMs](docs/developer-guide-for-humans-and-llms.md),
[testing](docs/testing.md), and [troubleshooting & safety](docs/troubleshooting-and-safety.md).

Development essentials:

```bash
python3 -m unittest discover -s tests -v   # 128 tests, zero external network, zero root
./archctl-main.py --dry-run pacman repos list
```

See [CHANGELOG.md](CHANGELOG.md) for what landed when, and [TODO.md](TODO.md)
for what is coming for the various subsystems (also kept up to date for
future dev sessions — human, LLM, or disguised toaster).

## Disclaimer & licence housekeeping

Unofficial repositories are **not** vetted by Arch developers. If it
breaks, you keep both pieces — preferably the piece with a git backup.

Every source file carries `SPDX-License-Identifier: GPL-2.0-only`, and
`LICENSE` (plus `pyproject.toml`) now says the same thing: **GPL-2.0-only**,
version 2, no "or later" asterisk. The old MIT file was an inherited
mismatch; it has been reconciled in favour of the license the code was
always shipped under. Read `LICENSE` if you enjoy capital letters, or the
short version if you don't: share and share alike, no warranty, btw.

> *"I use Arch, btw."* — every user of this software, within 40 seconds of installing it

# System tweaks & performance roadmap

[← Documentation index](README.md) · [↑ Main README](../README.md)

Status today: **`sysctl` is implemented; the rest are registered,
documented and writing absolutely nothing.** The TUI main menu has a
System Tweaks section (with a real sysctl parameter browser), the CLI
has `archctl tweaks list|show <slug>` plus `archctl tweaks sysctl
list|show|set`, and `archctl/system_tweaks_and_performance_optimization/`
holds one honest metadata builder per planned area. Each module earns
its writer only by satisfying the safety constitution below — in that
order — with tests. `sysctl` is the proof it can be done without turning
`/etc` into a science experiment.

This is the part of the project where "chad tier" means *restraint
with a backup*, not `chmod -R`ing your problems away.

## The safety constitution (non-negotiable, applies to every module)

1. **Read first.** Display current values (live and, where different,
   persistent) before offering to change anything.
2. **Diff preview.** Show exactly what would be written, unified-diff
   style, before writing. No surprises after `Enter`.
3. **Back up.** Every overwritten system file is snapshotted via
   `ArchctlPrivilegedCommandRunner.write_system_file` into
   `$XDG_DATA_HOME/archctl/backups/` first.
4. **Validate with the owning tool.** `sysctl -p`, `depmod`,
   `grub-mkconfig`, a throwaway `makepkg` build — the tool that owns
   the format gets the final word.
5. **Never hand-edit generated files.** `grub.cfg` is generated; the
   source of truth is `/etc/default/grub`. Same spirit everywhere.
6. **`--dry-run` always works.** Simulates and prints; touches nothing.
7. **Honest status.** Until a writer + tests land in the same commit,
   `implementation_status` stays
   `planned-not-yet-implemented` and
   [tests/test_system_tweak_module_registry.py](../tests/test_system_tweak_module_registry.py)
   keeps everyone honest.

## Modules

### `sysctl` — kernel parameters · IMPLEMENTED
- **Owns:** exactly one numbered drop-in (`/etc/sysctl.d/99-archctl.conf`
  by default, configurable), plus read-only views of every other
  `sysctl.d` file and live `/proc/sys` values.
- **Landed:** comment/ignore-errors-aware parser → effective-file
  discovery with systemd precedence → persistent-vs-live drift reports →
  deterministic drop-in rendering → unified-diff preview →
  `write_system_file` backup/atomic write → `sysctl -p` validation with
  automatic rollback on rejection → CLI (`tweaks sysctl list|show|set`) →
  TUI parameter browser (`e` previews and applies, `a` toggles live-only
  keys). Tests cover parser, precedence, drift, dry-run touching nothing,
  rollback of both an existing and a brand-new drop-in.
- **Chad notes:** `vm.swappiness`, `net.ipv4.tcp_*`, `kernel.nmi_watchdog`
  — cargo-culting a value from a forum post in 2019 is not tuning, it's
  archaeology. The drift column is there to tell you when the kernel
  disagrees with your config file.

### `makepkg-conf` — compilation tuning for *this* machine
- **Owns:** `/etc/makepkg.conf` (+ per-user XDG makepkg.conf), i.e.
  `CFLAGS`/`CXXFLAGS`/`LDFLAGS`, `MAKEFLAGS`, debug/strip options.
- **Already built:** the CPU probe (`x86_64_level_from_cpu_flag_set`)
  knows v2/v3/v4, which maps to `-march=x86-64-vN` proposals.
- **Plan:** comment-preserving parser → propose flags from the detected
  level (stating the portability trade-off of `-march=native` loudly)
  → validate with `makepkg --printsrcinfo` and a small test build →
  preview/apply with backup.
- **Chad notes:** `-march=native` compiles fastest on the machine that
  built it and exports its fragility to every machine that didn't. The
  preview will say so. Loudly. Twice.

### `kernel-command-line` — boot parameters, via the bootloader
- **Owns:** nothing directly — the kernel command line belongs to
  whichever bootloader is in charge (see `bootloader` below). Live view:
  `/proc/cmdline`.
- **Plan:** read the current cmdline from the owning bootloader's config
  (through the bootloader module's detection), offer edits to the
  persistent line, warn that most changes need a reboot, distinguish
  one-shot boot-menu edits from persistent ones.

### `modprobe` — module parameters & modprobe-db
- **Owns:** `/etc/modprobe.d/*.conf` (`options`, `blacklist`,
  `install` lines), inspection of the modprobe-db parameter database.
- **Plan:** parser + `modinfo`-based parameter discovery → preview
  writer → `depmod` → initramfs-regeneration warning where a module is
  early-boot. Blacklist with prejudice; un-blacklist with remorse
  (both shown in the diff, obviously).

### `gpu` — per-vendor, forever
- **Owns:** vendor-specific files/tools (`/etc/modprobe.d/`,
  `/etc/X11/xorg.conf.d/` where applicable, vendor query tools such as
  `nvidia-smi`).
- **Plan:** read-only hardware/driver probing first
  (`/sys/class/drm`, vendor tool output), then *separate* submodules per
  vendor family (proprietary NVIDIA, amdgpu, Intel). There will never be
  one magic "GPU settings" write path, because vendors treat consensus
  as a non-binding suggestion.

### `bootloader` — GRUB and Limine detection & editing
- **Owns:** bootloader *source* configs only.
  GRUB: `/etc/default/grub` → regenerate with `grub-mkconfig`
  (generated `grub.cfg` untouched by hand).
  Limine (the maintainer's preferred bootloader): `limine.conf` on the
  EFI system partition.
- **Plan:** detect which bootloader owns this install's boot partition →
  parse source config → share the kernel cmdline editing surface with
  the `kernel-command-line` module → regenerate/validate with the
  owning tool → shout about reboots and Secure Boot (warn-only; signing
  keys are a human's religion, not a TUI's side quest).

## How a module graduates from "planned" to "implemented"

1. Builder metadata updated (status constant change is a *code* change
   reviewed like one).
2. Parser/writer + round-trip and dry-run tests in `tests/`.
3. Diff preview + backup path exercised in tests with temp XDG dirs.
4. TUI screen + CLI subcommands wired; [cli-reference.md](cli-reference.md)
   and this page updated; [TODO.md](../TODO.md) boxes ticked;
   [CHANGELOG.md](../CHANGELOG.md) entry written while the diff is warm.

`sysctl` has run this checklist end to end (0.3.0). Order for the rest:
makepkg.conf → modprobe → kernel cmdline + bootloader (paired) → GPU
(per-vendor, last, humbly).

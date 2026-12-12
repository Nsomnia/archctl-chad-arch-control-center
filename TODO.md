# TODO — the hit-list (kept current for humans, LLMs and future sessions)

> Maintainer's note to whoever reads this next (including future-us at
> 3am): tick boxes off in the same commit that does the work, update
> [CHANGELOG.md](CHANGELOG.md), and keep
> [docs/system-tweaks-and-performance-roadmap.md](docs/system-tweaks-and-performance-roadmap.md)
> honest. A "planned" module that quietly starts writing to `/etc`
> without tests will be treated as a hostile act against the project,
> the user, and Linus personally.

## Now / next

### System tweaks — implement in this order (safest wins first)
- [ ] **sysctl module** (`archctl/system_tweaks_and_performance_optimization/sysctl_kernel_parameter_tweak_module.py`)
  - [ ] Read-only listing: parse `/etc/sysctl.d/*.conf`, overlay `/proc/sys` live values, show drift between persistent and live.
  - [ ] Diff-preview writer to a numbered drop-in (e.g. `99-archctl.conf`) with backup + `sysctl -p` validation.
  - [ ] CLI: `archctl tweaks sysctl list|show <key>|set <key> <value>` (keep `tweaks list|show` roadmap behaviour compatible).
  - [ ] TUI screen inside System Tweaks: key browser with current/persistent values.
  - [ ] Tests: parser round-trip, writer writes only the drop-in, dry-run touches nothing.
- [ ] **makepkg.conf module** — read/parse `/etc/makepkg.conf` preserving comments; propose flags from the existing `x86_64_level_from_cpu_flag_set()` probe (`-march=x86-64-v3` style, `MAKEFLAGS=-j$(nproc)`); validate with a throwaway build; never silently apply `-march=native` to the system file without stating the portability trade-off in the preview.
- [ ] **modprobe / modprobe-db module** — parse `/etc/modprobe.d/*.conf` (`options`/`blacklist`/`install`), `modinfo` parameter discovery, modprobe-db database inspection; writer must run `depmod` and warn about initramfs regeneration where relevant.
- [ ] **kernel command-line + bootloader modules (pair)** — detect GRUB vs Limine (Limine is the maintainer's preference; GRUB support is non-negotiable), edit only source configs (`/etc/default/grub` → `grub-mkconfig`; `limine.conf` on the ESP), never hand-edit generated entries; one-shot vs persistent parameter editing with a loud reboot warning.
- [ ] **GPU module** — per-vendor submodules only (NVIDIA proprietary / amdgpu / Intel). Read-only probing first (`nvidia-smi -L`, `/sys/class/drm`, `lspci` if present). No pretend vendor-neutral writes.

### Pacman section hardening
- [ ] Disabled-stanza parser: blank lines currently close a commented stanza; decide whether to support blank-line-tolerant disabled blocks and test either way.
- [ ] Commented `Include` with a bare relative filename (no `/`) is currently treated as implausible (not a repo). Revisit with a test if anyone actually does this.
- [ ] The stock `#[custom]` example still lists as a disabled repo by design (real `file://` server, real-world name). Revisit only with an `/etc/pacman.conf` hash check of the exact factory block + user override.
- [ ] Offline tests for `provision_repo_keys` / `fetch_url_bytes` paths using mocked `SysRunner` (these paths were import-bug magnets during the split — see CHANGELOG 0.2.0).
- [ ] Optional local HTTP server fixture test for `benchmark_mirrors` happy path (loopback only, port 0).

### Docs & packaging
- [ ] Reconcile licence mismatch: source headers say `GPL-2.0-only`, `LICENSE` file says MIT. Maintainer decision needed; then fix headers or LICENSE and note it in CHANGELOG.
- [ ] PKGBUILD (and eventually AUR) using the `pyproject.toml` console script.
- [ ] Screenshots/GIF of the TUI main menu for the README (terminal recordings, user's machine, user's dignity intact).
- [ ] `man archctl.1` source page generated from docs/cli-reference.md.

## Later / someday-maybe

- [ ] Per-module TUI editors for each tweak area (browse → preview diff → apply), reusing the registry ordering.
- [ ] `archctl pacman …` parity audit: every TUI action reachable from CLI and vice versa.
- [ ] Mirrorlist rater: passive mode using `pacman -Syy` timings; IPv6-aware probing.
- [ ] Wiki cache diffing between fetches ("3 new repos, 1 deprecated since last week").
- [ ] Secure Boot / kernel signing awareness in the bootloader module (warn, never auto-sign).
- [ ] Shell completions (bash/zsh) for commands + global flags before the command (because parser uses REMAINDER, completions must know that).
- [ ] i18n: the humour is load-bearing and untranslatable; leave it.

## Done (see CHANGELOG.md for details)

- [x] Commit + push the stock `pacman.conf` factory-example fix (`71d6b21`).
- [x] Split the monolith into the verbose `archctl/` package; thin `archctl-main.py` shim kept working.
- [x] TUI main menu: Pacman section inside it, System Tweaks showcase, Logs & About top-level.
- [x] `--usage` synopsis + `--help`/`-h` parity; canonical `pacman …` CLI grouping with legacy aliases.
- [x] System-tweak registry (sysctl, makepkg.conf, kernel cmdline, modprobe, GPU, GRUB/Limine) — registered, documented, writing nothing.
- [x] Test suite (62 tests) + `docs/` tree + this TODO + CHANGELOG.
- [x] `pyproject.toml` with `archctl` console script; `python3 -m archctl` supported.

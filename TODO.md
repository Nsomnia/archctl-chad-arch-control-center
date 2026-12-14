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
- [x] **sysctl module** (`archctl/system_tweaks_and_performance_optimization/sysctl_kernel_parameter_tweak_module.py`) — landed in 0.3.0
  - [x] Read-only listing: parse `/etc/sysctl.d/*.conf`, overlay `/proc/sys` live values, show drift between persistent and live.
  - [x] Diff-preview writer to a numbered drop-in (e.g. `99-archctl.conf`) with backup + `sysctl -p` validation (rollback on rejection).
  - [x] CLI: `archctl tweaks sysctl list|show <key>|set <key> <value>` (kept `tweaks list|show` registry behaviour compatible).
  - [x] TUI screen inside System Tweaks: key browser with current/persistent values (`e` edit, `a` all/live, `r` refresh).
  - [x] Tests: parser round-trip, writer writes only the drop-in, dry-run touches nothing, rollback paths.
- [ ] **makepkg.conf module** — read/parse `/etc/makepkg.conf` preserving comments; propose flags from the existing `x86_64_level_from_cpu_flag_set()` probe (`-march=x86-64-v3` style, `MAKEFLAGS=-j$(nproc)`); validate with a throwaway build; never silently apply `-march=native` to the system file without stating the portability trade-off in the preview.
- [ ] **modprobe / modprobe-db module** — parse `/etc/modprobe.d/*.conf` (`options`/`blacklist`/`install`), `modinfo` parameter discovery, modprobe-db database inspection; writer must run `depmod` and warn about initramfs regeneration where relevant.
- [ ] **kernel command-line + bootloader modules (pair)** — detect GRUB vs Limine (Limine is the maintainer's preference; GRUB support is non-negotiable), edit only source configs (`/etc/default/grub` → `grub-mkconfig`; `limine.conf` on the ESP), never hand-edit generated entries; one-shot vs persistent parameter editing with a loud reboot warning.
- [ ] **GPU module** — per-vendor submodules only (NVIDIA proprietary / amdgpu / Intel). Read-only probing first (`nvidia-smi -L`, `/sys/class/drm`, `lspci` if present). No pretend vendor-neutral writes.

### Pacman section hardening
- [x] Disabled-stanza parser: blank lines close a commented stanza. Decision: keep it (swallowing the prose after a disabled block is worse), now pinned by a regression test.
- [ ] Commented `Include` with a bare relative filename (no `/`) is currently treated as implausible (not a repo). Revisit with a test if anyone actually does this.
- [ ] The stock `#[custom]` example still lists as a disabled repo by design (real `file://` server, real-world name). Revisit only with an `/etc/pacman.conf` hash check of the exact factory block + user override.
- [x] Offline tests for `provision_repo_keys` / `fetch_url_bytes` paths using mocked runners (test_mocked_key_provisioning_and_local_http_benchmark.py).
- [x] Local HTTP server fixture test for `benchmark_mirrors` happy path (loopback only, port 0) + a 404 mirror.

### Docs & packaging
- [x] Reconcile licence mismatch: decided `GPL-2.0-only` (matches every source header + pyproject); `LICENSE` replaced with the GPL-2 text and noted in CHANGELOG 0.3.0.
- [x] PKGBUILD (AUR-ready template) using the `pyproject.toml` console script; installs the man page and licence.
- [ ] Screenshots/GIF of the TUI main menu for the README (terminal recordings, user's machine, user's dignity intact).
- [x] `man archctl.1` source page (man/archctl.1), kept in sync with docs/cli-reference.md.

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
- [x] Sysctl tweak module end to end: parser, drift view, diff-preview drop-in writer, `sysctl -p` validation + rollback, CLI + TUI browser, tests (0.3.0).
- [x] Standard repository metadata header + `repos normalize`, `repos add`, `keys trust` (0.3.0).
- [x] `pacman.conf` exact round-trip (trailing blanks / CRLF / missing final newline), parser and CLI hardening (0.3.0).
- [x] Single-window threaded TUI provisioning log + bounded audit-log rotation (0.3.0).
- [x] `AGENTS.md`, GPL-2.0-only `LICENSE`, `PKGBUILD`, `man/archctl.1` (0.3.0).

## User additons (unranked by severityy P0 etc)

- [x] Write a basic AGENTS.md in any directory it is appropriate in with the root being the minimum industry standard. This being as the project is completely LLM developed. This markdown document should note LLM agents having full autonomy with the user simply operating as a high level overseeing body and the LLM agent being every roll underneath. Embrace full autonomy indicating to go above and beyond, if the TODO has unfinished elements to continue freely, and to not worry about token expendature, while maintaining the most professional and industry standard use of source control such as git to keep the project maintaintable between sessions (plus anything else *you* beleive fits). → Done: root `AGENTS.md` (autonomy charter, house rules, git discipline, definition of done).
- [x] ArchZFS change. As found from their github user details and release notes the proper way currently (keyring package link in the works) is as follows (0.3.0 automates it: `archctl pacman keys trust <FINGERPRINT>` or `archctl pacman repos add … --trust-key --key-id <FINGERPRINT>`):
```
sudo pacman-key --recv-keys 3A9917BF0DED5C13F69AC68FABEC0A1208037BE9
# optional: sudo pacman-key --finger 3A9917BF0DED5C13F69AC68FABEC0A1208037BE9
sudo pacman-key --lsign-key 3A9917BF0DED5C13F69AC68FABEC0A1208037BE9

# Ensure a empty line break is present at end of document

echo "" | sudo tee -a /etc/pacman.conf

# TODO: ensure all repos handled by this script use the same syntax for repos handled where information exists.

# Add repo details (probably a better way to do this).
echo -en "#  Name: ArchZFS
#  Desc: zfs support
# KeyID: 3A9917BF0DED5C13F69AC68FABEC0A1208037BE9
[archzfs]
SigLevel = Required
Server = https://github.com/archzfs/archzfs/releases/download/experimental" | sudo tee -a /etc/pacman.conf
```
- [x] After an operation is finished, in this case selecting a handful of repos to add to pacman.conf, there is two "layers" of message pop-up/overlay elements and thus the one underneath is both not viewable fully as seen in the preview below and neither are interactable besides being both closed simutaniously:
```
 [*]  ArchZFS                  PGP   UNADDED  Packages for ZFS on Arch Linux.
 [*]  artafinde                PGP   UNAD┌─ Provisioning & Sync-Testing Repos ──────────────────────────────────────────────┐
 [*]  avr                      PGP   UNAD│ Maintainer key already trusted in archlinux-keyring.                             │that I used to build for my own use as w
 [*]  blackeagle-pre-community PGP   UNAD│ Syncing pacman DB to verify 'artafinde'...                    sword for nsomnia: │
 [*]  blaharch                 PGP   ┌─ Provisioning Report ────────────────────────────────────────────────────────────────────┐
 [ ]  boreas                   PGP   │ Valid: 7/8                                                                               │-smu-dkms`.
 [ ]  build.kilabit.info       PGP   │                                                                                          │
 [ ]  coderkun-aur             PGP   │ [OK] blackeagle-pre-community: Synced & validated                                        │se signing.
 [ ]  comus3                   PGP   │ [OK] blaharch: Synced & validated                                                        │apebox), Hyprland helpers for script
 [ ]  desolve                  PGP   │ [OK] arcanisrepo: Synced & validated                                                     │
 [ ]  devkitpro                PGP   │ [OK] artafinde: Synced & validated                                                       │, and Nintendo Switch.
 [ ]  dontknow09               PGP   │ [OK] andontie-aur: Synced & validated                                                    │matically with pkgctl. Currently `x8
 [ ]  enhancedX11              PGP   │ [OK] ALHP: Already present in pacman.conf                                                │g performance and lower power consum
 [ ]  grawlinson               PGP   │ [FAIL] ArchZFS: failed to sync on 2026-12-13 (rc=1: error: failed to synchronize all dat │
 [ ]  herecura                 PGP   │ [OK] avr: Synced & validated                                                             │
 [ ]  ivasilev                 PGP   │                                                                                          │
 [ ]  justpkg                  PGP   │                                                                                          │
 [ ]  kawaii                   PGP   └─[j/k: scroll | Enter/q/Esc: close]───────────────────────────────────────────────────────┘
 [ ]  lahwaacz                 PGP   UNAD│ VALIDATED: 'avr' synced cleanly.                                                 │
 [ ]  linux-lts66              PGP   UNAD│                                                                                  │eaders (AUR) and linux-lts66-docs (AUR).
 [ ]  linux-nitrous            PGP   UNAD└──────────────────────────────────────────────────────────────────────────────────┘
 [ ]  linux-surface            PGP   UNADDED  Prebuilt packages for the Microsoft Surface line of computers.
```
Perhaps there should be some form of message bus that queues messages while operations are running so that the user can scroll back/forward in time or up/down in index of occurance which is cleared when the program ends or can have the last N messages stored in the programs working directory within $HOME/.local/share/ or $HOME/.config (whatever was chosen already) with on second thought perhaps just checking if over N lines or N KiB on startup can be deleted after confirming with the user to prevent months/years (or days, knowing arch user standard time between re-installs) of textual bloat consuming precious storage thus allowing for more japanese anime girl "adult media" to be stored. → 0.3.0: provisioning runs behind ONE threaded window (live scrollable log that becomes the report); the audit log rotates at a configurable size into bounded numbered archives.
- [x] Need to infuse with nerd, chad, arch linux, LLM, linus tech tips, linus torvolds, over 9000, and other such humor and memes wherever possible inlcuding heavily in the packages markdown docs. → Ongoing by design; 0.3.0 refreshed README/docs/CHANGELOG in the house register.
- [x] User realized was not a bug, just didn't see the message or know that added repositories scraped from the arch wiki are then removed once added without it being noted. (0.3.0: the TUI flips to ALL after provisioning and says so; `normalize`/`add` stamp the standard header below.) This task becoming that all repos that has information found somewhere should have their pacman.conf entries follow a standard format to make for the changing positon index and enabling/disabling, really anything, logic easily programmatically processed. The following the user just doodled up which is free to be changed and perhaps any entries that dont hold this shape should be scanned for and modified to follow it when operations begin, after confirming with the user or allowing to be skipped until next time operations are run:
```
#  Name: ArchZFS
#  Desc: zfs support
# KeyID: 3A9917BF0DED5C13F69AC68FABEC0A1208037BE9
[archzfs]
SigLevel = Required
Server = https://github.com/archzfs/archzfs/releases/download/experimental
```
Note the space padding after the hash thus to allow the colon to be vertically aligned.
- [ ] A PKGBUILD to be pacman controlled and managed should be developed and thusly to allow easy install/uninstall/update ability between versions. A changelog must be kept by agents if not already started.

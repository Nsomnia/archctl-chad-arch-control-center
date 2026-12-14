# Pacman repository management

[← Documentation index](README.md) · [↑ Main README](../README.md)

The Pacman section is the implemented heart of archctl: everything that
used to live in the monolith's first half, now in
`archctl/pacman_repository_management/`. In the TUI it is one item on
the main menu with three tabs; on the CLI it is the `pacman` command
group (with legacy top-level aliases). Commands/flags in full:
[cli-reference.md](cli-reference.md).

## 1. `pacman.conf` in, model out

`parse_pacman_conf()` builds a `PacmanConfigurationDocument`:

- `options_lines` — the `[options]` section, verbatim.
- `repos` — ordered `PacmanRepositoryStanza`s (name, enabled, raw
  lines, leading comments, optional auto-disable reason).
- `trailing_comments` — whatever prose lives after the last repo.

The parser is **comment-preserving and round-trip faithful**:
`serialize(parse(text)) == text` for well-formed files, including the
stock `/etc/pacman.conf` — trailing blank lines, CRLF leftovers and a
missing final newline included. (It used to `rstrip("\n")` and politely
eat the evidence; a live-system round-trip test caught it, which is why
that test now exists.) Disabled repos (`#[extra-testing]` +
`#Include = …`) parse as disabled stanzas you can toggle; explanatory
comment blocks stay attached as leading comments. This property is
under test ([tests/test_pacman_conf_round_trip_toggling_and_reordering.py](../tests/test_pacman_conf_round_trip_toggling_and_reordering.py))
because "we rewrote your pacman.conf and lost your comments" is the
kind of bug that gets a project uninvited from people's machines.

### The factory example that became a fake repo (fixed in 0.2.0)

Every stock Arch install ships this documentation block:

```
# Repository entries are of the format:
#       [repo-name]
#       Server = ServerName
#       Include = IncludePath
```

Pre-0.2.0 parser logic — "a commented `[x]` header followed by a
commented `Server=` line is a disabled repo" — promoted that prose to
`0. [OFF] [repo-name] -> IncludePath`. Peerless own-goal.

The fix uses two independent signals, so variants die too:

1. **Placeholder names** (`repo-name`, `reponame`, `repo_name`,
   `repository-name`, case-insensitive) are never stanzas.
2. **Placeholder values**: a commented block only counts as a repo if
   some `Server=`/`Include=` directive carries a plausible URL/path
   (contains `/`, `.`, `:`, or `$`) and isn't exactly
   `ServerName`/`IncludePath`. Scanning skips `SigLevel`/`Usage` lines,
   so both `#[extra-testing]`/`#Include = /etc/pacman.d/mirrorlist`
   and SigLevel-first `#[custom]`/`#Server = file:///home/custompkgs`
   still list and toggle.

Rejected blocks remain in the file as comments (round-trip preserved).
Regression suite:
[tests/test_pacman_conf_factory_documentation_example.py](../tests/test_pacman_conf_factory_documentation_example.py).

Deliberate non-fix: the stock `#[custom]` stanza at the end of
`pacman.conf` *does* list as a disabled repo. It has a plausible
`file://` server and "custom" is a genuine name for local repos;
distinguishing factory from user there is impossible without a hash of
the whole file, and toggling the template is arguably a feature.

Known parser edges (documented in [TODO.md](../TODO.md)): blank lines
close a disabled stanza (deliberate, now pinned by a test so it cannot
change by accident); a commented `Include` with only a bare relative
filename is treated as implausible.

## 2. The standard repository metadata header

Every stanza archctl writes follows the maintainer-doodled shape:

```
#  Name: ArchZFS
#  Desc: zfs support
# KeyID: 3A9917BF0DED5C13F69AC68FABEC0A1208037BE9
[archzfs]
SigLevel = Required
Server = https://github.com/archzfs/archzfs/releases/download/experimental
```

The colon is aligned by right-padding the key to five columns, so the
block is grep-able (`^# *Name:`), diff-stable and pleasant to look at.
`archctl pacman repos normalize` scans every stanza for:

- a missing/duplicate/out-of-order `Name`, `Desc` or `KeyID` field,
- a `Name` that disagrees with the `[stanza]` header,
- `Desc`/`KeyID` that could be filled in from the Arch Wiki cache,
- directive lines that are not exactly `Key = value`.

It prints a unified diff per repo and writes nothing unless confirmed
(or `--yes`); `--check` is the CI gate. New stanzas added through
`repos add` or the wiki provisioner are stamped with the header
immediately, so the format stays consistent instead of decaying into
"whatever the last pasted snippet looked like".

## 3. Stanza operations

- **Toggle** (`set_enabled`): comments/uncomments header + directives,
  records `# [archctl] Auto-disabled: <reason>` when disabling with a
  reason. Round-trips: disable → enable restores the original text.
- **Move**: priority order is file order; move exchanges neighbours
  (pacman searches first-match-wins, so order is a feature, not decor).
- **Convert Server→Include**: first `Server=` becomes
  `Include = <mirrorlist>`; stays commented if the stanza is disabled.
  Candidate search order: local mirrorlist files → installed packages
  (`pacman -Qlq`) → sync DB (`pacman -Ssq mirrorlist`) → wiki metadata.
- **Delete** (TUI): removes the stanza (and its leading comments) on
  save. The backup from the atomic writer is your undo button.

## 4. Mirrorlist rater

- Discovery: `/etc/pacman.d/*mirrorlist*` / `*-mirrors`, excluding
  `.pacnew`/`.pacsave`/`.bak` (pacnew files get their own therapy arc).
- Probing: `$repo`/`$arch` substitution (`mirrorlist` → `core`,
  `foo-mirrorlist` → `foo`, ALHP → your detected x86-64-vN level),
  concurrent workers from config, per-mirror timeout/sample caps,
  HTTPS-only filtering configurable.
- Rewrite: ranked output with the top-N reachable mirrors enabled and
  metrics annotated (`2.00 MiB/s | 12 ms`), the rest preserved as
  comments, dead ones tagged `[UNREACHABLE: …]`. Nothing is deleted;
  the file is a leaderboard, not a purge.

## 5. Arch Wiki unofficial repositories

- `parse_wiki_raw()` splits Signed/Unsigned sections, extracts
  `{{bc|<nowiki>}}` stanzas (plus indented paste blocks), maintainers,
  descriptions, key IDs/keyfiles/keyring packages and mirrorlist
  packages/URLs/paths. Cache: XDG JSON with per-repo sync history.
- **Safe-add** (`safe_add_unofficial_repos`), one repo at a time:
  1. Provision keys: keyring-package URL → keyfile import + local sign →
     keyserver receive + local sign → keyring-package fallback. Receiving a
     key without locally signing it (`--lsign-key`) is the classic "repo
     fails to sync and nobody knows why"; the helper always does both.
     Unsigned repos get `SigLevel = PackageOptional` injected.
  2. Expand CPU placeholders (`'''''N'''''` → your x86-64-vN level,
     floor v2), download wiki mirrorlists and rewrite `Server=` to
     `Include=` where provided.
  3. Append missing stanzas, stamp the `Name`/`Desc`/`KeyID` metadata
     header, write atomically (backed up), then `pacman -Sy` to validate
     against the *new* config.
  4. On failure: comment the stanza out with a dated reason, persist
     `failed` status, continue with the next repo. On success: `valid`.
- In the TUI the whole provisioning run happens behind **one** window: the
  live log is scrollable while it works and turns into the final report when
  it finishes (no stacked modals fighting over the same six terminal rows).
  Afterwards the Wiki tab switches to `ALL` so the just-added repos remain
  visible with their status instead of vanishing into the "unadded" filter.
- `--dry-run` turns every privileged step into a log line. Use it before
  your first real add; future-you says thanks.

## 6. TUI behaviour in the Pacman section

Tabs: `1` Repos · `2` Mirrors · `3` Wiki (`Tab` cycles, numbers jump,
`Esc` returns to the main menu, `q` quits via the unsaved-edits prompt).
Repos tab: `Space/e` toggle, `K/J` reorder, `N` normalise the metadata
format, `m` mirrorlist-convert, `r` jump to rater, `s` save, `S` save +
`pacman -Sy`, `D` delete. Mirrors tab: `h/l` file, `b` benchmark, `w`
rewrite. Wiki tab: `f` fetch, `Space` select, `I` safe-add, `a`
all/unadded, `/` filter.

### ArchZFS and friends (the key-trust flow)

Third-party repos whose maintainer key is not in `archlinux-keyring` need
the key received **and locally signed** before `pacman -Sy` will believe
them. The one-shot CLI form:

```bash
archctl pacman keys trust <FINGERPRINT...>
# or, while adding the repo:
archctl pacman repos add archzfs --desc "zfs support" --siglevel Required \
  --trust-key --key-id <FINGERPRINT> \
  --server https://github.com/archzfs/archzfs/releases/download/experimental --yes
```

`--dry-run` prints the would-be `pacman-key` calls without touching the
keyring. If a repo's wiki entry supplies key IDs, the normal wiki
provisioner does the same dance automatically.

> Linus Sebastian once dropped a prototype Xeon on camera. We drop
> *slow mirrors* instead. Bandwidth was harmed in the making of this
> rating; dignity, hopefully, was not. (Our sponsor does not exist,
> which also means our sponsor never drops packets. Flawless logic.)

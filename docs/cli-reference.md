# CLI reference

[← Documentation index](README.md) · [↑ Main README](../README.md)

Invocation forms (all equivalent entry points):

```bash
./archctl-main.py [GLOBAL FLAGS] [COMMAND [SUBARGS]]
python3 -m archctl [GLOBAL FLAGS] [COMMAND [SUBARGS]]
archctl [GLOBAL FLAGS] [COMMAND [SUBARGS]]        # after `pip install .`
```

**Global flags go before the command.** The parser deliberately uses a
remainder for subargs (so repo names, paths and `--all` survive
untouched), which means `archctl repos list -c /path` will treat `-c`
as a subarg, not a flag. This is documented behaviour, not a bug having
a midlife crisis about itself. Example of the correct shape:

```bash
archctl --dry-run -c /tmp/pacman.conf pacman repos list
```

## Help & usage flags

| Flag | Effect |
|---|---|
| `-h`, `--help` | Full nested, colour-aware help overview (commands, flags, TUI keys, XDG paths). If both `--help` and `--usage` are given, `--help` wins. |
| `--usage` | Pocket synopsis: usage line, command table, examples, and where the docs/tests live. Built for small terminals, pipes, and LLM context windows. |
| `-V`, `--version` | `archctl <version> (x86-64-vN, Arch btw)` using the CPU probe. |

Exit codes: `0` success · `1` operational failure (repo not found, write
failed, TUI without a TTY, `normalize --check` found drift, a failed repo
batch or a rejected sysctl drop-in) · `2` usage error (unknown command or
subcommand, bad grouping, unknown tweak slug, malformed `repos add`). Wiki
`add` returns `2` if any repo failed validation (see below).

## Global flags

| Flag | Effect |
|---|---|
| `-c`, `--config <path>` | `pacman.conf` to read/write (default `/etc/pacman.conf`) |
| `--wiki-file <path>` | Parse Arch Wiki raw markup from a local file instead of HTTPS (offline dev/testing) |
| `--dry-run` | Simulate privileged writes and pacman invocations; log them, touch nothing |
| `--no-color` | Disable ANSI colour (also honours `NO_COLOR`) |
| `--ascii` | Force pure-ASCII box drawing (auto on `TERM=linux`/`dumb`) |

## Commands

### `tui` (default)

No command launches the interactive TUI: main menu first, then the
Pacman section inside it. Requires a real TTY on stdin/stdout; without
one it exits `1` and points you at `--usage`. Key bindings are in
`--help` and [pacman-repository-management.md](pacman-repository-management.md).

### `pacman repos` — repository stanzas

Canonical grouping. Legacy alias: `repos`. Operates on the file given
by `--config`.

| Subcommand | Effect |
|---|---|
| `list` (default) | Numbered repos in file order: `[ON ]/[OFF] [name] -> Server/Include…`. The stock documentation example (`[repo-name]`) never appears — see the Pacman page. |
| `toggle <repo>` | Comment out or uncomment the stanza; exits `1` if not found |
| `move <repo> <pos\|up\|down>` | Reorder priority (index is 0-based in `list` output) |
| `add <name> …` | Append a canonical stanza. Flags: `--server URL` (repeatable), `--include PATH`, `--siglevel LVL`, `--desc TEXT`, `--key-id ID`, `--trust-key` (receive + locally sign first), `--sync` (run `pacman -Sy`), `--yes` |
| `normalize [--check\|--yes]` | Standardise every stanza to the `#  Name:` / `#  Desc:` / `# KeyID:` header and `Key = value` spacing, showing a unified diff. `--check` writes nothing and exits `1` on drift; without `--yes` a non-interactive run previews only |

The ArchZFS recipe in one reviewed command (instead of six pasted ones):

```bash
archctl pacman repos add archzfs --desc "zfs support" \
  --siglevel Required --trust-key \
  --key-id 3A9917BF0DED5C13F69AC68FABEC0A1208037BE9 \
  --server https://github.com/archzfs/archzfs/releases/download/experimental \
  --yes
```

### `pacman keys` — PGP key trust

Legacy top-level spelling: `archctl keys …` (same subcommands).

| Subcommand | Effect |
|---|---|
| `trust <keyid…>` | For each key: `pacman-key --recv-keys <id> --keyserver <configured>` then `pacman-key --lsign-key <id>`. Receiving without locally signing leaves the repo failing to sync, which is why this is one command, not two footnotes. |

`--dry-run` logs the pacman-key calls and never touches the keyring.

### `pacman mirrors` — mirrorlists

Legacy alias: `mirrors`. Discovers `/etc/pacman.d/*mirrorlist*` files.

| Subcommand | Effect |
|---|---|
| `list` (default) | Print discovered mirrorlist paths |
| `rank <file>` | Concurrently benchmark (`ms` + throughput), rewrite with the top-N fastest enabled (configurable) and the rest commented with metrics |
| `convert <repo>` | Replace `Server =` with `Include = <mirrorlist path>` using the best candidate (local file → installed pkg → sync DB → wiki suggestions) |

### `pacman wiki` — Arch Wiki unofficial repositories

Legacy alias: `wiki`. Scrapes
`Unofficial_user_repositories?action=raw` (or `--wiki-file`), parses
signed/unsigned entries, keys and mirrorlists, caches to XDG JSON.

| Subcommand | Effect |
|---|---|
| `fetch` | Download/parse and refresh the XDG cache |
| `list [--all]` | List cached repos not already in `pacman.conf` (`--all` includes installed ones) |
| `add <name...>` | Provision each repo **one at a time**: keys/keyrings/mirrorlists → append stanza → `pacman -Sy` validation. Failures are auto-commented with a dated reason and the batch continues. Exit `2` if anything failed. |

### `tweaks` — system tweaks (sysctl live, rest roadmap)

| Subcommand | Effect |
|---|---|
| `list` (default) | Registry listing: slug, name, status, targets, humour note |
| `show <slug>` | Full detail for one module (targets + safety requirements); unknown slug exits `2` listing known slugs |
| `sysctl list [--all] [--drift]` | Persistent-vs-live table. `--all` includes every live `/proc/sys` key; `--drift` only mismatches |
| `sysctl show <key>` | Live value, persistent value, source file:line and drift for one key |
| `sysctl set [--yes] [--no-validate] [--dropin PATH] <key> <value>` | Print a unified diff against archctl's drop-in, then (confirmed or `--yes`) back up, write and validate with `sysctl -p`; a rejected drop-in is rolled back |

Slugs: `sysctl`, `makepkg-conf`, `kernel-command-line`, `modprobe`,
`gpu`, `bootloader`. `sysctl` reports
`IMPLEMENTED (read + diff preview + validated writes)`; the rest still
report `PLANNED (read-only roadmap entry; writes nothing)` — by design,
see [system-tweaks-and-performance-roadmap.md](system-tweaks-and-performance-roadmap.md).

`sysctl set` is preview-first on purpose: system-wide kernel knobs are
exactly the kind of thing a typo should not get to apply silently. The
only file written is the configured drop-in (`/etc/sysctl.d/99-archctl.conf`
by default); other `sysctl.d` files are read-only context.

### `logs` — the on-disk audit trail

The TUI Logs screen shows this session; this command reads the persistent XDG log.

| Subcommand | Effect |
|---|---|
| `tail [N]` (default) | Print the last `N` lines (default 50) of `archctl.log` |
| `path` | Print the log path and every rotated archive (`archctl.log.1`, `.2`, …) |

## Examples

```bash
archctl --usage
archctl -h
archctl pacman repos list
archctl --dry-run -c /tmp/test-pacman.conf pacman repos toggle extra-testing   # flags first!
archctl --dry-run pacman wiki add chaotic-aur
archctl pacman repos normalize --check          # CI-friendly formatting gate
archctl pacman keys trust 3A9917BF0DED5C13F69AC68FABEC0A1208037BE9
archctl tweaks show bootloader
archctl tweaks sysctl list --drift
archctl --dry-run tweaks sysctl set vm.swappiness 10
```

> "Global flags before the command" — the CLI equivalent of putting
> your pants on before your shoes. Everyone learns eventually; the
> error messages try to teach gently.

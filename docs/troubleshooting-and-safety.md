# Troubleshooting & safety

[← Documentation index](README.md) · [↑ Main README](../README.md)

## Where state lives (XDG, like a civilised citizen)

| Thing | Default location |
|---|---|
| JSON config (`pacman_conf` path, mirror settings, keyservers…) | `$XDG_CONFIG_HOME/archctl/config.json` |
| Arch Wiki repo cache | `$XDG_DATA_HOME/archctl/unofficial_repos.json` |
| Audit log (every runner action, timestamped) | `$XDG_DATA_HOME/archctl/archctl.log` |
| Rotated audit logs (kept bounded) | `…/archctl.log.1`, `.2`, … (config `audit_log_max_kib`, `audit_log_keep_archives`) |
| Backups of overwritten system files | `$XDG_DATA_HOME/archctl/backups/<file>.<timestamp>.bak` |

Defaults follow the XDG spec (`~/.config`, `~/.local/share`). Tests and
careful humans override both env vars to sandbox everything.

## "Error: TUI requires an interactive TTY"

The TUI needs a real terminal on stdin/stdout. Pipes, CI and `ssh`
without `-tt` won't do. Use `--usage` for the command list, or run it
in a terminal — raw Linux VTs included (`TERM=linux` degrades colours
and Unicode gracefully; `--ascii` forces the ASCII fallback).

## Flags in the wrong place

`archctl repos list -c /path/to/pacman.conf` treats `-c …` as subargs,
because global flags must come **before** the command:

```bash
archctl -c /path/to/pacman.conf repos list
```

This is the documented shape (see [cli-reference.md](cli-reference.md)),
and the eventual fix — subcommand-aware parsing — is on the
[TODO](../TODO.md) list behind "don't break the remainder semantics
everyone's scripts rely on".

## A repo I added fails `pacman -Sy`

Expected behaviour, handled: safe-add validates one repo at a time and,
on failure, comments the stanza out with
`# [archctl] Auto-disabled: failed to sync on <date> (rc=…: <tail>)`
and records the reason in the wiki cache (`failed` status). Fix the
underlying issue (key, URL, expired repo), re-enable with
`archctl pacman repos toggle <name>`, or remove the stanza. Check
`archctl pacman wiki list --all` for per-repo status.

## My log file ate my disk / the log is huge

The audit log rotates at startup once it passes `audit_log_max_kib`
(default 1 MiB, in `config.json`) into numbered archives, keeping
`audit_log_keep_archives` of them (default 2). Total disk use is bounded
at roughly (1 + keep) × the limit. Older archives are deleted oldest-first,
which is also the order you care about them in. If you want a smaller
footprint: lower the limits in the config, or delete `archctl.log.*`
yourself between sessions.

## A repo has no `#  Name:` / `#  Desc:` / `# KeyID:` header

Run `archctl pacman repos normalize` (preview + prompt) or
`archctl pacman repos normalize --yes` (apply). It also fixes `Key=value`
spacing. `--check` exits 1 when anything is non-standard, which is the
intended CI/pre-commit gate. The header is cosmetic to pacman but makes
index/toggle/enable logic and grep-based archaeology dramatically less
guessy.

## Repo added, but `pacman -Sy` says the key is unknown/untrusted

Receive **and locally sign** the maintainer key:

```bash
archctl pacman keys trust <FINGERPRINT>
```

or do it while adding the stanza with
`archctl pacman repos add <name> … --trust-key --key-id <FINGERPRINT>`.
Receiving without `--lsign-key` is exactly the half-done state that fails
sync. `--dry-run` prints the calls without touching the keyring.

## Sysctl value did not stick / the drop-in was rejected

`archctl tweaks sysctl set` writes only its own drop-in, then validates
with `sysctl -p <drop-in>`. If the kernel rejects a value, archctl restores
the previous drop-in (or removes the brand-new one) and reports the
`sysctl` error. Persistent-vs-live drift is visible with
`archctl tweaks sysctl list --drift`; a reboot re-applies persistent
values, so a value that is right after `sysctl -p` but wrong later usually
means another `sysctl.d` file has higher precedence (archctl's `99-` prefix
is deliberately last). Backups still live in the XDG backups directory.

## I broke a config file. Undo?

Every system-file write snapshots the previous version to the backups
dir above before replacing it (atomically, via a temp file +
`os.replace`, or `install -Dm<mode>` when privileged, preserving the
target's permissions). If the backup itself fails, the write is refused
rather than performed unprotected. Restore the newest matching `.bak`:

```bash
cp "$XDG_DATA_HOME/archctl/backups/pacman.conf.<timestamp>.bak" /etc/pacman.conf
```

(`--dry-run` runs never get this far, which is the point.)

## Mirror ranking made everything slower?!

Ranking probes `$repo.db` downloads concurrently and rewrites the
mirrorlist with the top-N reachable enabled, everything else preserved
as comments with metrics. If your network changed character (VPN on,
ISP having a day), just re-rank: `archctl pacman mirrors rank <file>`.
The pre-rank file is backed up like everything else. Myths about
specific mirrors being eternally fastest are how continents fall.

## The factory `[repo-name]` thing

Fixed in 0.2.0: if an old build lists a repository called `repo-name`
with source `IncludePath`/`ServerName`, upgrade — that was the stock
`pacman.conf` documentation example being parsed as a repo. Details and
regression tests: [pacman-repository-management.md](pacman-repository-management.md).

## Safety model in one paragraph

Reads are free, writes are gated: one atomic writer (`write_system_file`)
with backup-first semantics, an optional `--dry-run` that simulates
privileged operations, sudo/doas/pkexec escalation only when needed,
and no module — present or planned — that edits system files without a
preview + backup + validation story (see the
[safety constitution](system-tweaks-and-performance-roadmap.md#the-safety-constitution-non-negotiable-applies-to-every-module)).
Unofficial repos remain *your* responsibility: Arch devs vet the
official repos, nobody vets the long tail, PGP signing status is shown
everywhere for exactly this reason.

> When in doubt: `--dry-run` first, backup second, `pacman -Sy`
> third, panic never. Panic is reserved for accidentally formatting
> the wrong partition, at which point no TUI can help you anyway.

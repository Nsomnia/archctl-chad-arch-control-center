# Developer guide — for humans and LLMs alike

[← Documentation index](README.md) · [↑ Main README](../README.md)

Welcome. Whether you arrived with a keyboard, a prompt window, or both
plus strong opinions: this page is the house rules. Read
[architecture-and-module-map.md](architecture-and-module-map.md) for the
map; this page is about *how we work in the territory*. Agents with
autonomy should also read [../AGENTS.md](../AGENTS.md) first -- it is the
operating charter (own the stack, finish the TODO, commit in coherent
steps, never pretend a module works).

## Getting started

```bash
./archctl-main.py --usage                       # CLI synopsis
./archctl-main.py --dry-run pacman repos list   # safe first run (flags before command!)
python3 -m unittest discover -s tests -v        # 128 tests, no root, no external network
```

Zero runtime dependencies (stdlib only, Python ≥ 3.10). Dev on the
live Arch environment is fine; installing packages is the maintainer's
call, not a reflex — if a task seems to need one, say so in the commit
message/PR description instead of quietly `pacman -S`ing the world.

## House rules

1. **Verbose names win.** `PacmanConfigurationDocument` over `Conf`,
   `unoffical_repository_key_mirrorlist_provisioning_and_safe_syncer`
   over `prov.py`. If a name needs a comment to explain what it *is*
   (as opposed to why), rename it. Pre-refactor short names survive as
   aliases — don't add new ones.
2. **Preservation is a feature.** Parsers round-trip:
   `serialize(parse(text)) == text`. Comments in user config files are
   sacred text; we do not lose a single `#` without a test arguing why.
3. **Writes go through the one door.**
   `ArchctlPrivilegedCommandRunner.write_system_file()` (backup →
   atomic replace → privileged install fallback). No ad-hoc
   `open('/etc/...', 'w')` anywhere. `--dry-run` must keep working.
4. **Honest status.** "Planned" modules write nothing. If you implement
   a writer, update its status, the registry test, docs and CHANGELOG
   in the same change. Claiming functionality you haven't tested is
   how projects die (and how Linus sends strongly worded emails).
5. **Tests with the fix.** Every bug fix lands with the regression test
   that would have caught it (see the factory-example suite). Every new
   parser path gets a round-trip test. Tests use temp XDG dirs and
   never touch the network or real system files.
6. **Dependency direction.** Domain modules never import TUI/CLI.
   See the rules in [architecture-and-module-map.md](architecture-and-module-map.md).
7. **Version/log hygiene.** Bump `APP_VERSION` in
   `application_constants.py` + `pyproject.toml` together for releases;
   add a [CHANGELOG.md](../CHANGELOG.md) entry; tick [TODO.md](../TODO.md).

## Humour policy (binding, surprisingly)

This project is maintained in a light-hearted register: Linus quotes,
LTT-flavoured mirror jokes, Richard-Stallman-adjacent "free software
forever" energy, `btw` where structurally sound. Humans like it; it
keeps the repo sounding like a person, not a press release.

- Sprinkle humour in help text, comments, docs and quips — where it
  fits a human writing them. The `NERD_QUIPS` list in
  `application_constants.py` is the canonical overflow reservoir.
- Jokes never replace clarity. Error messages stay precise first, witty
  second. A funny error nobody understands is just a bug in a clown nose.
- No punching down at users, distros, or the Arch devs (they have enough
  to deal with; also we depend on their wiki).
- If you're an LLM: write like a contributor with a sense of humour,
  not like a corporate blog post about synergy. Short sentences are
  allowed. So is leaving a joke out when the code is serious (sync
  failures, key handling — those get boring correctness, deservedly).

## LLM-specific notes (yes, this section is for you)

- Entry points: `./archctl-main.py --usage` (compact) and
  `./archctl-main.py --help` (everything). Read both before changing
  CLI surface. Canonical import example:

  ```python
  from archctl.pacman_repository_management.pacman_conf_document_parser_model_and_serializer import (
      parse_pacman_conf,
  )
  ```

- The TUI is curses; don't try to drive it through a pipe. Route logic
  through `_dispatch_key_press()`-style seams so it's testable with the
  fake-window pattern in
  [tests/test_interactive_tui_main_menu_screen_routing.py](../tests/test_interactive_tui_main_menu_screen_routing.py).
- Network in tests = failure. Mock runners, temp files, local fixtures.
- Prefer `gh` (GitHub CLI) for GitHub operations; the maintainer's
  `gh` is already authenticated. Check `gh auth status` before assuming.
- When in doubt about a factory/default file format, read the actual
  file on the system (`/etc/pacman.conf` etc.) and add a test pinned to
  its shape — that's how the `[repo-name]` bug was found and fixed.

## Commit style

Short imperative subject, body explains *why* (and the failure mode it
prevents). Example from the factory-example fix:

```
Fix stock pacman.conf example being parsed as a repository

The commented documentation example ... was brought in as a disabled
pacman repository. Treat placeholder names and non-URL/non-path
Server/Include values as prose, preserving the lines as comments on
round-trip serialization.
```

Ship the test in the same commit. Linus reviews patches, not vibes.

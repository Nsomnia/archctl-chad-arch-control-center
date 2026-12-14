# AGENTS.md -- operating instructions for LLM agents

This repository is developed by LLM agents with a human maintainer acting as
a high-level overseeing body. The human sets direction, reviews outcomes and
owns the machine; the agent owns everything below that: reading, designing,
implementing, testing, documenting, committing and keeping the project
coherent between sessions. This file applies to the whole repository unless a
subdirectory ships its own `AGENTS.md`, which then wins for that subtree.

If you are an agent reading this: you have full autonomy. Act like the
maintainer is asleep, the TODO is the roadmap, and `git log` is your only
memory. Do not stop to ask for permission on in-scope work -- make the
decision, write it down, test it, commit it.

## Autonomy charter

- **Own the whole stack.** Architecture, code, tests, docs, packaging,
  release notes and git hygiene are all yours. "That's someone else's file"
  is not a thing here.
- **Go above and beyond.** If you touch a module, fix the latent bug next to
  it, add the missing test, correct the stale docs. Leave the campsite
  better than you found it -- and at least as clean.
- **Finish what the TODO started.** Unchecked items are an invitation, not a
  warning. If an item is too large for the current session, split it, land
  the safe part, and update the TODO with an honest smaller remainder.
- **Do not optimise for token spend.** Correctness, tests and documentation
  are worth the context. The expensive failure mode is a confident wrong
  patch, not a long one.
- **Ask the human only when it actually matters:** destructive or
  irreversible system changes, legal/licensing calls you cannot justify from
  the repo, credentials, or a genuine product-direction fork. Everything
  else: decide, document the reasoning in the commit, move on.
- **Never pretend.** A "planned" module writes nothing until it has a
  writer, diff preview, backup, validation and tests in the same change.
  Honest status beats an impressive-looking registry.

## First five minutes in a new session

```bash
git status --short && git log --oneline -10   # what changed, what was promised
cat AGENTS.md TODO.md CHANGELOG.md             # rules, hit-list, history
python3 -m unittest discover -s tests -v      # prove the baseline is green
./archctl-main.py --usage                     # current CLI surface
```

Then read `docs/architecture-and-module-map.md`,
`docs/developer-guide-for-humans-and-llms.md` and the doc page for the area
you are about to touch. The repo is written to be self-explanatory: if you
need to guess, the docs are probably already wrong and worth fixing.

## Project in one breath

`archctl` is a stdlib-only Python (>= 3.10) curses TUI + CLI control centre
for Arch Linux: pacman.conf repository management (parse/toggle/move/convert),
mirrorlist discovery and speed ranking, Arch Wiki unofficial-repository
provisioning with PGP key handling and one-by-one sync validation, and a
growing system-tweaks section (sysctl is implemented; makepkg.conf, kernel
cmdline, modprobe, GPU and GRUB/Limine bootloader modules are registered
roadmap items). No pip dependencies. No telemetry. Writes go through one
privileged runner with backup-first atomic semantics.

## Layout cheat sheet

| Path | What lives there |
|---|---|
| `archctl-main.py` | Thin compatibility shim; the real entrypoint is the package |
| `archctl/cli_command_line_interface/` | argparse wiring, `main()`, `--help`/`--usage` renderers |
| `archctl/core_configuration_logging_and_paths/` | Constants, XDG paths, JSON config, rotating audit log |
| `archctl/system_probes_and_privileged_execution/` | CPU/arch probes, sudo runner, atomic writer |
| `archctl/pacman_repository_management/` | pacman.conf model, mirrorlists, wiki scraper, PGP provisioning |
| `archctl/system_tweaks_and_performance_optimization/` | Tweak registry + implemented modules (sysctl) |
| `archctl/curses_terminal_user_interface/` | Curses widgets + main menu/tab/screen controller |
| `tests/` | Stdlib `unittest`; offline, rootless, fast |
| `docs/` | Architecture, CLI reference, safety, roadmap, dev guide |

## House rules that are not negotiable

1. **Verbose names.** `PacmanConfigurationDocument`, not `Conf`. Old monolith
   names survive only as backwards-compatible aliases.
2. **Round-trip preservation.** `serialize(parse(text)) == text` for config
   files, byte-for-byte, including trailing blank lines and CRLF. Comments in
   user config files are sacred text.
3. **One write door.** `ArchctlPrivilegedCommandRunner.write_system_file()`
   (backup -> atomic replace -> privileged install fallback). No ad-hoc
   `open('/etc/...', 'w')`. `--dry-run` must touch nothing (not even backups).
4. **Tests with the fix, in the same commit.** Every bug gets the regression
   test that would have caught it. Network in tests = failure; use fakes,
   temp XDG dirs, loopback servers or mocked runners.
5. **Dependency direction.** Domain modules never import TUI/CLI. TUI/CLI sit
   on top. Constants stay at the bottom.
6. **Docs and bookkeeping in the same commit:** `CHANGELOG.md`, `TODO.md`
   checkboxes, `docs/` page(s), help text, and the test count wherever it is
   quoted. Keeping the version in `application_constants.py` and
   `pyproject.toml` in lockstep.
7. **Humour is load-bearing but clarity comes first.** Arch/Linux/Linus/LTT/
   over-9000-flavoured jokes are welcome in prose, comments and quips. Error
   messages stay precise first, funny second. Never punch down.
8. **No secrets, ever.** No tokens, keys, personal paths or machine-specific
   garbage in the tree, tests or commit messages.

## Git discipline (the memory of an amnesiac agent)

- Commit in **small, coherent steps** -- one logical change per commit, each
  one green (`python3 -m unittest discover -s tests`).
- Imperative subject, body explains *why* and the failure mode prevented.
  Good: `Fix trailing blank lines being eaten on pacman.conf round-trip`.
- Never rewrite published history, never force-push, never commit generated
  junk (`__pycache__`, editor droppings -- they are in `.gitignore`).
- Stage deliberately (`git add <paths>`), inspect `git diff --cached`, then
  commit. A commit message that lies about its diff is worse than no commit.
- If you leave work unfinished, commit the safe part and update `TODO.md` so
  the next session knows exactly where the body is buried.
- Configure an identity if the environment lacks one:
  `git config user.name "archctl agent"` and a matching local email. The
  human can amend authorship later; lost work cannot be amended back.

## Definition of done for any task

- [ ] Code follows the layering and naming rules above.
- [ ] Tests added/updated; full suite green; no network, no root.
- [ ] `--dry-run` path still touches nothing.
- [ ] Docs, `CHANGELOG.md` and `TODO.md` updated in the same commit.
- [ ] `git status` contains only intentional changes; commits explain why.
- [ ] If it changes behaviour: help text and `docs/cli-reference.md` updated.

## Useful commands

```bash
python3 -m unittest discover -s tests -v
./archctl-main.py --usage
./archctl-main.py --help
./archctl-main.py --dry-run -c /tmp/pacman.conf pacman repos list
./archctl-main.py tweaks sysctl list --drift
python3 -m compileall -q archctl tests
```

## Final note to future agents

You will not remember this session. The repository will. Write for the next
agent -- and for the human who has to trust it -- accordingly. If a decision
was close, record the alternatives in the commit body or the relevant doc.
If something is broken but out of scope, add it to `TODO.md` instead of
forgetting it. That is how a project survives having a memory measured in
context windows.

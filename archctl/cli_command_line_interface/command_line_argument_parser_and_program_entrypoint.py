#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""argparse wiring and main(): CLI subcommands, TUI launch, --help/--usage."""

import argparse
import curses
import difflib
import sys
from dataclasses import asdict
from pathlib import Path
from typing import List, Optional

from archctl.cli_command_line_interface.nested_help_and_usage_overview_renderer import (
    detect_term_caps,
    render_nested_help,
    render_usage_overview,
)
from archctl.core_configuration_logging_and_paths.application_constants import APP_NAME, APP_VERSION
from archctl.core_configuration_logging_and_paths.audit_action_logger import ArchctlAuditActionLogger
from archctl.core_configuration_logging_and_paths.persistent_application_configuration import (
    ArchctlPersistentApplicationConfiguration,
)
from archctl.core_configuration_logging_and_paths.xdg_config_and_data_directory_paths import xdg_data_dir
from archctl.curses_terminal_user_interface.interactive_tui_main_menu_and_tab_controller import (
    ArchctlInteractiveCursesController,
)
from archctl.pacman_repository_management.arch_wiki_unofficial_repository_scraper_and_cache import (
    ArchWikiUnofficialRepositoryCache,
)
from archctl.pacman_repository_management.pacman_conf_document_parser_model_and_serializer import (
    PacmanConfigurationDocument,
    parse_pacman_conf,
)
from archctl.pacman_repository_management.pacman_mirrorlist_discovery_benchmarking_and_rewriting import (
    benchmark_mirrors,
    discover_mirrorlist_files,
    format_ranked_mirrorlist,
    parse_mirrorlist,
    search_mirrorlist_packages,
)
from archctl.pacman_repository_management.unofficial_repository_key_mirrorlist_provisioning_and_safe_syncer import (
    receive_and_locally_sign_keys,
    safe_add_unofficial_repos,
)
from archctl.system_probes_and_privileged_execution.cpu_microarchitecture_and_host_architecture_probes import (
    detect_x86_64_level,
)
from archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer import (
    ArchctlPrivilegedCommandRunner,
)
from archctl.system_tweaks_and_performance_optimization.sysctl_kernel_parameter_tweak_module import (
    apply_sysctl_dropin_write_plan,
    build_sysctl_dropin_write_plan,
    build_sysctl_parameter_reports,
    canonical_sysctl_key,
    collect_persistent_sysctl_assignments,
    read_live_sysctl_value,
)
from archctl.system_tweaks_and_performance_optimization.system_tweak_module_registry import (
    PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS,
    format_system_tweak_module_registry_for_human_readers,
    get_system_tweak_module_definition_by_slug,
)

def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False, prog=APP_NAME)
    p.add_argument("-h", "--help", action="store_true")
    p.add_argument("--usage", action="store_true", help="Pocket synopsis (see also --help)")
    p.add_argument("-V", "--version", action="store_true")
    p.add_argument("-c", "--config", type=Path)
    p.add_argument("--wiki-file", type=Path)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-color", action="store_true")
    p.add_argument("--ascii", action="store_true")
    p.add_argument("command", nargs="?")
    p.add_argument("subargs", nargs=argparse.REMAINDER)
    return p


def normalize_repository_stanzas(
    conf: PacmanConfigurationDocument,
    cfg: ArchctlPersistentApplicationConfiguration,
    runner: ArchctlPrivilegedCommandRunner,
    wiki_cache: ArchWikiUnofficialRepositoryCache,
    conf_path: Path,
    check_only: bool = False,
    assume_yes: bool = False,
) -> int:
    """
    Preview (and optionally apply) the standard repo-entry format.

    Every stanza gets the aligned '#  Name:' / '#  Desc:' / '# KeyID:' header
    where the information exists, plus 'Key = value' directive spacing, so
    later index/toggle/enable logic can stop guessing. Exit 0 clean/applied,
    1 for drift in --check mode or a failed write.
    """
    descriptions = {name.lower(): repo.description for name, repo in wiki_cache.repos.items()}
    key_ids = {name.lower(): repo.key_ids for name, repo in wiki_cache.repos.items()}
    proposals = conf.scan_repository_formatting_drift(descriptions, key_ids)
    if not proposals:
        print("All repository stanzas already use the standard metadata/spacing format.")
        return 0
    for proposal in proposals:
        print(f"=== [{proposal.repository_name}]")
        for problem in proposal.problems:
            print(f"  ! {problem}")
        diff = difflib.unified_diff(
            proposal.original_block.splitlines(),
            proposal.proposed_block.splitlines(),
            fromfile=f"{proposal.repository_name} (current)",
            tofile=f"{proposal.repository_name} (proposed)",
            lineterm="",
        )
        print("\n".join(diff))
        print()
    if check_only:
        print(f"{len(proposals)} repo(s) need normalising (--check mode; nothing written).")
        return 1
    if not assume_yes:
        if not sys.stdin.isatty():
            print(f"{len(proposals)} repo(s) need normalising. Re-run with --yes to apply, or --check for CI gating.")
            return 1
        if input(f"Apply canonical formatting to {len(proposals)} repo(s)? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Skipped; pacman.conf untouched.")
            return 0
    conf.apply_repository_formatting_proposals(proposals)
    ok, msg = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
    print(msg)
    return 0 if ok else 1


def add_repository_stanza(
    conf: PacmanConfigurationDocument,
    cfg: ArchctlPersistentApplicationConfiguration,
    runner: ArchctlPrivilegedCommandRunner,
    conf_path: Path,
    sub: List[str],
) -> int:
    """
    `archctl pacman repos add <name> --server URL... [flags]`

    Writes a canonically formatted stanza (Name/Desc/KeyID header included),
    optionally receiving + locally signing the given key first -- the whole
    ArchZFS recipe as one reviewed command instead of six pasted ones.
    """
    name: Optional[str] = None
    servers: List[str] = []
    includes: List[str] = []
    siglevel = ""
    description = ""
    key_ids: List[str] = []
    trust_key = assume_yes = sync_after = False
    index = 0
    while index < len(sub):
        token = sub[index]
        if token in ("--server", "--include", "--siglevel", "--desc", "--key-id") and index + 1 < len(sub):
            value = sub[index + 1]
            if token == "--server":
                servers.append(value)
            elif token == "--include":
                includes.append(value)
            elif token == "--siglevel":
                siglevel = value
            elif token == "--desc":
                description = value
            else:
                key_ids.append(value)
            index += 2
            continue
        if token == "--trust-key":
            trust_key = True
        elif token in ("--yes", "-y"):
            assume_yes = True
        elif token == "--sync":
            sync_after = True
        elif token.startswith("-"):
            print(f"Unknown flag '{token}' for repos add.", file=sys.stderr)
            return 2
        elif name is None:
            name = token
        else:
            print(f"Unexpected argument '{token}' (values with spaces: quote them, or use --desc).", file=sys.stderr)
            return 2
        index += 1
    if not name or not (servers or includes):
        print("Usage: archctl pacman repos add <name> --server <url>|--include <path> [--siglevel <level>] [--desc <text>] [--key-id <id>] [--trust-key] [--sync] [--yes]", file=sys.stderr)
        return 2
    if conf.get_repo(name) is not None:
        print(f"Repository [{name}] already exists in {conf_path}.", file=sys.stderr)
        return 1
    if trust_key and not key_ids:
        print("--trust-key needs at least one --key-id (the fingerprint to receive and sign).", file=sys.stderr)
        return 2
    if trust_key:
        ok, detail = receive_and_locally_sign_keys(key_ids, cfg, runner, print)
        print(detail)
        if not ok and not runner.dry_run:
            return 1
    header = f"[{name}]"
    stanza_lines = [header]
    if siglevel:
        stanza_lines.append(f"SigLevel = {siglevel}")
    stanza_lines.extend(f"Server = {url}" for url in servers)
    stanza_lines.extend(f"Include = {path}" for path in includes)
    added = conf.add_stanza_block("\n".join(stanza_lines) + "\n")
    if not added:
        print(f"Repository [{name}] was not added (already present?).", file=sys.stderr)
        return 1
    for stanza in added:
        stanza.set_metadata(name=name, description=description, key_ids=key_ids)
        stanza.normalize_directive_spacing()
    print("Proposed stanza:")
    print("\n".join(added[0].leading_comments + added[0].lines))
    if not assume_yes and not runner.dry_run:
        if not sys.stdin.isatty():
            print("Preview only (non-interactive). Re-run with --yes to write.")
            return 1
        if input(f"Add [{name}] to {conf_path}? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Skipped; nothing written.")
            return 0
    ok, message = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
    print(message)
    if not ok:
        return 1
    if sync_after:
        rc, out, err = runner.run(["pacman", "-Sy", "--config", str(conf_path)], need_root=True, timeout=90)
        print(f"pacman -Sy rc={rc}")
        if rc != 0:
            print((err or out).strip(), file=sys.stderr)
            return 1
    return 0


def trust_repository_signing_keys(
    key_ids: List[str],
    cfg: ArchctlPersistentApplicationConfiguration,
    runner: ArchctlPrivilegedCommandRunner,
) -> int:
    """Receive + locally sign PGP keys (the ArchZFS-recommended flow)."""
    ok, detail = receive_and_locally_sign_keys(key_ids, cfg, runner, print)
    print(detail)
    return 0 if ok else 1


def handle_sysctl_tweak_subcommand(
    sub: List[str],
    cfg: ArchctlPersistentApplicationConfiguration,
    runner: ArchctlPrivilegedCommandRunner,
) -> int:
    """
    `archctl tweaks sysctl list|show <key>|set <key> <value> [flags]`.

    `set` is preview-first: it prints the unified diff and only writes with
    --yes (or an interactive y), then validates via `sysctl -p`.
    """
    act = sub[0].lower() if sub else "list"
    if act == "list":
        flags = {token.lower() for token in sub[1:]}
        reports = build_sysctl_parameter_reports(include_all_live=("--all" in flags or "-a" in flags))
        if "--drift" in flags:
            reports = [r for r in reports if r.drift]
        if not reports:
            print("No sysctl parameters matched. Try --all to include live-only keys, or drop --drift.")
            return 0
        print(f"{'KEY':<42} {'LIVE':<26} {'PERSISTENT':<26} {'':<5} SOURCE")
        for report in reports:
            print(
                f"{report.key:<42} {report.live_display():<26} {report.persistent_display():<26} "
                f"{'DRIFT' if report.drift else '':<5} {report.persistent_source or '-'}"
            )
        return 0
    if act == "show" and len(sub) >= 2:
        key = canonical_sysctl_key(sub[1])
        assignment = collect_persistent_sysctl_assignments().get(key)
        live = read_live_sysctl_value(key)
        if assignment is None and live is None:
            print(f"Unknown sysctl parameter '{key}' (not live and not in any config file).", file=sys.stderr)
            return 1
        print(f"Key:        {key}")
        print(f"Live:       {live if live is not None else '(not present)'}")
        print(f"Persistent: {assignment.value if assignment else '(unset)'}")
        print(f"Source:     {assignment.source_path}:{assignment.line_number}" if assignment else "Source:     -")
        if assignment and live is not None:
            print(f"Drift:      {'YES (persistent != live)' if assignment.value.split() != live.split() else 'no'}")
        return 0
    if act == "set":
        dropin = Path(cfg.sysctl_dropin)
        assume_yes, validate, positional = False, True, []
        tokens = list(sub[1:])
        index = 0
        while index < len(tokens):
            token = tokens[index]
            if token in ("--yes", "-y"):
                assume_yes = True
                index += 1
            elif token == "--no-validate":
                validate = False
                index += 1
            elif token == "--dropin" and index + 1 < len(tokens):
                dropin = Path(tokens[index + 1])
                index += 2
            elif token.startswith("--dropin="):
                dropin = Path(token.split("=", 1)[1])
                index += 1
            else:
                positional.append(token)
                index += 1
        if len(positional) < 2:
            print("Usage: archctl tweaks sysctl set [--yes] [--no-validate] [--dropin <path>] <key> <value>", file=sys.stderr)
            return 2
        key, value = canonical_sysctl_key(positional[0]), " ".join(positional[1:])
        plan = build_sysctl_dropin_write_plan(dropin, {key: value})
        if not plan.has_changes():
            print(f"{key} is already {value!r} in {dropin}; nothing to do.")
            return 0
        print(plan.unified_diff(), end="")
        if not assume_yes and not runner.dry_run:
            if not sys.stdin.isatty():
                print("Preview only (non-interactive). Re-run with --yes to apply.")
                return 1
            if input("Apply this drop-in change? [y/N] ").strip().lower() not in ("y", "yes"):
                print("Skipped; nothing written.")
                return 0
        ok, message = apply_sysctl_dropin_write_plan(plan, runner, validate_with_sysctl=validate)
        print(message)
        return 0 if ok else 1
    print("Usage: archctl tweaks sysctl list [--all] [--drift] | show <key> | set <key> <value> [--yes]", file=sys.stderr)
    return 2


def main(argv: Optional[List[str]] = None) -> int:
    """
    main() - CLI & curses TUI entrypoint
    @argv: Optional CLI argument list
    Return: POSIX exit status.
    """
    args = build_arg_parser().parse_args(argv)
    caps = detect_term_caps(force_ascii=args.ascii, no_color=args.no_color)
    if args.help:
        print(render_nested_help(caps))
        return 0
    if args.usage:
        print(render_usage_overview(caps))
        return 0
    if args.version:
        print(f"{APP_NAME} {APP_VERSION} (x86-64-{detect_x86_64_level()}, Arch btw)")
        return 0

    cfg = ArchctlPersistentApplicationConfiguration.load(persist_defaults=not args.dry_run)
    if args.config:
        cfg.pacman_conf = str(args.config)
    logger = ArchctlAuditActionLogger(
        cfg.audit_log_max_kib, cfg.audit_log_keep_archives, rotate=not args.dry_run,
    )
    runner = ArchctlPrivilegedCommandRunner(logger, dry_run=args.dry_run)
    wiki_cache = ArchWikiUnofficialRepositoryCache()
    conf_path = Path(cfg.pacman_conf)
    conf = parse_pacman_conf(conf_path.read_text(encoding="utf-8", errors="replace")) if conf_path.exists() else PacmanConfigurationDocument()

    cmd, sub = (args.command or "tui").lower(), args.subargs

    # `archctl pacman repos|mirrors|wiki ...` is the canonical grouping (and
    # the TUI main-menu structure); the bare top-level spellings below are the
    # legacy aliases and keep working forever, because breaking muscle memory
    # is a war crime in this house.
    if cmd == "pacman":
        if not sub or sub[0].lower() not in ("repos", "mirrors", "wiki", "keys"):
            print("Usage: archctl pacman repos|mirrors|wiki|keys [SUBARGS]  (or run 'archctl --usage')", file=sys.stderr)
            return 2
        cmd, sub = sub[0].lower(), sub[1:]

    if cmd == "repos":
        act = sub[0].lower() if sub else "list"
        if act == "list":
            for i, r in enumerate(conf.repos):
                print(f"{i:2d}. [{'ON ' if r.enabled else 'OFF'}] [{r.name}] -> {', '.join(r.includes() or r.servers())}")
            return 0
        if act == "toggle" and len(sub) >= 2:
            if not (r := conf.get_repo(sub[1])):
                print(f"Repository '{sub[1]}' not found. Try: archctl pacman repos list", file=sys.stderr)
                return 1
            r.set_enabled(not r.enabled)
            ok, msg = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1
        if act == "move" and len(sub) >= 3:
            if not (r := conf.get_repo(sub[1])):
                print(f"Repository '{sub[1]}' not found. Try: archctl pacman repos list", file=sys.stderr)
                return 1
            idx, d = conf.repos.index(r), sub[2].lower()
            if d == "up":
                conf.move_repo(idx, -1)
            elif d == "down":
                conf.move_repo(idx, +1)
            else:
                try:
                    new_idx = int(d)
                except ValueError:
                    print(f"Invalid position '{sub[2]}': use an index, 'up' or 'down'.", file=sys.stderr)
                    return 2
                conf.repos.insert(max(0, min(new_idx, len(conf.repos) - 1)), conf.repos.pop(idx))
            ok, msg = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1
        if act == "normalize":
            return normalize_repository_stanzas(
                conf, cfg, runner, wiki_cache, conf_path,
                check_only="--check" in sub[1:],
                assume_yes="--yes" in sub[1:] or "-y" in sub[1:],
            )
        if act == "add":
            return add_repository_stanza(conf, cfg, runner, conf_path, sub[1:])
        print("Usage: archctl pacman repos list|toggle <repo>|move <repo> <pos|up|down>|add <name> …|normalize [--check|--yes]", file=sys.stderr)
        return 2

    elif cmd == "keys":
        act = sub[0].lower() if sub else "trust"
        if act in ("trust", "recv", "sign") and len(sub) >= 2:
            return trust_repository_signing_keys(sub[1:], cfg, runner)
        print("Usage: archctl pacman keys trust <keyid...>   (receive from keyservers + locally sign)", file=sys.stderr)
        return 2

    elif cmd == "mirrors":
        act = sub[0].lower() if sub else "list"
        if act == "list":
            for mf in discover_mirrorlist_files():
                print(mf)
            return 0
        if act == "rank" and len(sub) >= 2:
            mf = Path(sub[1])
            try:
                raw_mirrorlist = mf.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                print(f"Cannot read mirrorlist '{mf}': {exc}", file=sys.stderr)
                return 1
            ranked = benchmark_mirrors(parse_mirrorlist(raw_mirrorlist)[1], mf.name, cfg)
            ok, msg = runner.write_system_file(mf, format_ranked_mirrorlist(mf.name, ranked, cfg.mirror_keep_top), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1
        if act == "convert" and len(sub) >= 2:
            if not (r := conf.get_repo(sub[1])):
                print(f"Repository '{sub[1]}' not found. Try: archctl pacman repos list", file=sys.stderr)
                return 1
            cands = search_mirrorlist_packages(r.name, runner, {k: asdict(v) for k, v in wiki_cache.repos.items()})
            if not cands:
                print(f"No mirrorlist candidate found for [{r.name}].", file=sys.stderr)
                return 1
            r.replace_servers_with_include(cands[0]["path"])
            ok, msg = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1
        print("Usage: archctl pacman mirrors list|rank <file>|convert <repo>", file=sys.stderr)
        return 2

    elif cmd == "wiki":
        act = sub[0].lower() if sub else "list"
        if act == "fetch":
            ok, msg = wiki_cache.fetch_remote(args.wiki_file)
            print(msg); return 0 if ok else 1
        if act == "list":
            inst = conf.repo_names()
            for r in wiki_cache.repos.values():
                if "--all" in sub or (r.name.lower() not in inst and not any(s.lower() in inst for s in r.stanzas)):
                    print(f"[{'SIGNED  ' if r.signed else 'UNSIGNED'}] {r.name:<24} stanzas={','.join(r.stanzas)} | {r.description[:60]}")
            return 0
        if act == "add" and len(sub) >= 2:
            by_lower = {n.lower(): r for n, r in wiki_cache.repos.items()}
            chosen = [by_lower[n.lower()] for n in sub[1:] if n.lower() in by_lower]
            if not chosen:
                print("No matching cached repositories. Fetch first: archctl pacman wiki fetch", file=sys.stderr)
                return 1
            outcomes = safe_add_unofficial_repos(chosen, conf, cfg, wiki_cache, runner, print)
            return 0 if all(ok for ok, _ in outcomes.values()) else 2
        print("Usage: archctl pacman wiki fetch|list [--all]|add <name...>", file=sys.stderr)
        return 2

    elif cmd == "tweaks":
        # sysctl is implemented (preview-first writes); the rest are honest
        # roadmap entries that write nothing until they earn the same tests.
        act = sub[0].lower() if sub else "list"
        if act == "sysctl":
            return handle_sysctl_tweak_subcommand(sub[1:], cfg, runner)
        if act == "list":
            print(format_system_tweak_module_registry_for_human_readers(), end="")
            return 0
        if act == "show" and len(sub) >= 2:
            m = get_system_tweak_module_definition_by_slug(sub[1])
            if m is None:
                known = ", ".join(x.slug for x in PLANNED_SYSTEM_TWEAK_MODULE_DEFINITIONS)
                print(f"Unknown tweak module '{sub[1]}'. Known slugs: {known}", file=sys.stderr)
                return 2
            print(f"{m.display_name}  [{m.slug}]  [{m.status_label()}]")
            print(m.short_description)
            print("Targets:")
            for t in m.target_files_and_tools:
                print(f"  - {t}")
            print("Safety requirements before any future writer lands:")
            for s in m.safety_requirements:
                print(f"  - {s}")
            if m.humour_note:
                print(f"({m.humour_note})")
            return 0
        print("Usage: archctl tweaks list | show <slug> | sysctl list|show <key>|set <key> <value>", file=sys.stderr)
        return 2

    elif cmd == "logs":
        act = sub[0].lower() if sub else "tail"
        log_path = xdg_data_dir() / "archctl.log"
        if act == "path":
            print(log_path)
            for archive in sorted(log_path.parent.glob(log_path.name + ".*")):
                print(archive)
            return 0
        if act in ("tail", "show"):
            count = next((int(token) for token in sub[1:] if token.isdigit()), 50)
            try:
                lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            except FileNotFoundError:
                print("No audit log yet -- run something first.")
                return 0
            except OSError as exc:
                print(f"Cannot read audit log: {exc}", file=sys.stderr)
                return 1
            for line in lines[-max(1, count):]:
                print(line)
            return 0
        print("Usage: archctl logs tail [N] | path", file=sys.stderr)
        return 2

    elif cmd != "tui":
        print(f"Unknown command '{cmd}'. Run '{APP_NAME} --usage' or '{APP_NAME} --help'.", file=sys.stderr)
        return 2

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Error: TUI requires an interactive TTY. Use `--usage` for CLI commands.", file=sys.stderr)
        return 1

    curses.wrapper(lambda s: ArchctlInteractiveCursesController(s, cfg, conf, wiki_cache, runner, logger, args.wiki_file).run())
    return 0

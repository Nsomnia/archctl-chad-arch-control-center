#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from __future__ import annotations

"""argparse wiring and main(): CLI subcommands, TUI launch, --help/--usage."""

import argparse
import curses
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
    safe_add_unofficial_repos,
)
from archctl.system_probes_and_privileged_execution.cpu_microarchitecture_and_host_architecture_probes import (
    detect_x86_64_level,
)
from archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer import (
    ArchctlPrivilegedCommandRunner,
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

    cfg = ArchctlPersistentApplicationConfiguration.load()
    if args.config:
        cfg.pacman_conf = str(args.config)
    logger = ArchctlAuditActionLogger()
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
        if not sub or sub[0].lower() not in ("repos", "mirrors", "wiki"):
            print("Usage: archctl pacman repos|mirrors|wiki [SUBARGS]  (or run 'archctl --usage')", file=sys.stderr)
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
                return 1
            r.set_enabled(not r.enabled)
            ok, msg = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1
        if act == "move" and len(sub) >= 3:
            if not (r := conf.get_repo(sub[1])):
                return 1
            idx, d = conf.repos.index(r), sub[2].lower()
            if d == "up":
                conf.move_repo(idx, -1)
            elif d == "down":
                conf.move_repo(idx, +1)
            else:
                conf.repos.insert(max(0, min(int(d), len(conf.repos) - 1)), conf.repos.pop(idx))
            ok, msg = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1

    elif cmd == "mirrors":
        act = sub[0].lower() if sub else "list"
        if act == "list":
            for mf in discover_mirrorlist_files():
                print(mf)
            return 0
        if act == "rank" and len(sub) >= 2:
            mf = Path(sub[1])
            ranked = benchmark_mirrors(parse_mirrorlist(mf.read_text(encoding="utf-8", errors="replace"))[1], mf.name, cfg)
            ok, msg = runner.write_system_file(mf, format_ranked_mirrorlist(mf.name, ranked, cfg.mirror_keep_top), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1
        if act == "convert" and len(sub) >= 2:
            if not (r := conf.get_repo(sub[1])):
                return 1
            cands = search_mirrorlist_packages(r.name, runner, {k: asdict(v) for k, v in wiki_cache.repos.items()})
            if not cands:
                return 1
            r.replace_servers_with_include(cands[0]["path"])
            ok, msg = runner.write_system_file(conf_path, conf.serialize(), backup=cfg.auto_backup)
            print(msg); return 0 if ok else 1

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
            chosen = [wiki_cache.repos[n] for n in sub[1:] if n in wiki_cache.repos]
            if not chosen:
                return 1
            outcomes = safe_add_unofficial_repos(chosen, conf, cfg, wiki_cache, runner, print)
            return 0 if all(ok for ok, _ in outcomes.values()) else 2

    elif cmd == "tweaks":
        # Read-only on purpose: these modules are registered/planned, and a
        # roadmap entry that pretends to write /etc is worse than no entry.
        act = sub[0].lower() if sub else "list"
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
        print("Usage: archctl tweaks list | archctl tweaks show <slug>", file=sys.stderr)
        return 2

    elif cmd != "tui":
        print(f"Unknown command '{cmd}'. Run '{APP_NAME} --usage' or '{APP_NAME} --help'.", file=sys.stderr)
        return 2

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Error: TUI requires an interactive TTY. Use `--usage` for CLI commands.", file=sys.stderr)
        return 1

    curses.wrapper(lambda s: ArchctlInteractiveCursesController(s, cfg, conf, wiki_cache, runner, logger, args.wiki_file).run())
    return 0

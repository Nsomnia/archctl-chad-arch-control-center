# SPDX-License-Identifier: GPL-2.0-only
"""Sysctl kernel-parameter module: parse, show drift, preview, write, validate.

The first system-tweak module to earn a writer. It obeys the project's safety
constitution in order: read persistent + live values first, show a unified
diff, back up through ArchctlPrivilegedCommandRunner.write_system_file, write
only our numbered drop-in, then let `sysctl -p` (the format's owner) validate
it -- restoring the previous drop-in if it complains.

Nothing here hand-edits somebody else's /etc/sysctl.d file: we own exactly one
numbered drop-in and treat the rest of the directory as read-only context.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from archctl.core_configuration_logging_and_paths.application_constants import APP_NAME, APP_VERSION
from archctl.system_probes_and_privileged_execution.privileged_command_runner_and_atomic_system_file_writer import (
    ArchctlPrivilegedCommandRunner,
)
from archctl.system_tweaks_and_performance_optimization.system_tweak_module_definition import (
    SYSTEM_TWEAK_STATUS_IMPLEMENTED,
    SystemTweakModuleDefinition,
)

# Where sysctl values live. The test suite passes temp roots instead; the
# defaults are only ever read (never written) by the scan paths.
SYSCTL_LIVE_PROC_ROOT = Path("/proc/sys")
SYSCTL_LEGACY_CONFIGURATION_FILE = Path("/etc/sysctl.conf")
# Precedence high -> low, matching systemd-sysctl: a file with the same name in
# /etc wins over /run, which wins over /usr/local/lib, which wins over /usr/lib.
SYSCTL_CONFIGURATION_DIRECTORIES_IN_PRECEDENCE_ORDER: Tuple[Path, ...] = (
    Path("/etc/sysctl.d"),
    Path("/run/sysctl.d"),
    Path("/usr/local/lib/sysctl.d"),
    Path("/usr/lib/sysctl.d"),
)
DEFAULT_SYSCTL_DROPIN_PATH = Path("/etc/sysctl.d/99-archctl.conf")

_RE_SYSCTL_ASSIGNMENT = re.compile(r"^\s*(-?)\s*([A-Za-z0-9_.\-/]+)\s*=\s*(.*?)\s*$")


def canonical_sysctl_key(key: str) -> str:
    """Normalise the proc-path spelling (net/ipv4/x) to dotted form (net.ipv4.x)."""
    return key.strip().replace("/", ".")


def normalise_sysctl_value(value: Optional[str]) -> str:
    """Collapse whitespace so 'a\\tb' and 'a  b' compare equal (kernel uses tabs)."""
    return " ".join((value or "").split())


@dataclass(frozen=True)
class SysctlParameterAssignment:
    """One `key = value` line from a persistent sysctl configuration file."""

    key: str
    value: str
    source_path: Path
    line_number: int
    raw_line: str
    ignore_errors: bool = False


@dataclass
class SysctlParameterReport:
    """Persistent-vs-live view of one kernel parameter."""

    key: str
    live_value: Optional[str] = None
    persistent_value: Optional[str] = None
    persistent_source: Optional[Path] = None
    drift: bool = False

    def live_display(self) -> str:
        return "(not present)" if self.live_value is None else self.live_value

    def persistent_display(self) -> str:
        return "(unset)" if self.persistent_value is None else self.persistent_value


@dataclass
class SysctlDropinWritePlan:
    """A fully prepared drop-in write: prior bytes, proposed bytes, diff."""

    target_path: Path
    prior_text: str
    proposed_text: str
    target_existed: bool
    updates: Dict[str, str] = field(default_factory=dict)

    def unified_diff(self) -> str:
        return "".join(difflib.unified_diff(
            self.prior_text.splitlines(keepends=True),
            self.proposed_text.splitlines(keepends=True),
            fromfile=f"{self.target_path} (current)",
            tofile=f"{self.target_path} (proposed)",
        ))

    def has_changes(self) -> bool:
        return self.prior_text != self.proposed_text


def parse_sysctl_configuration_text(raw_text: str, source_path: Path) -> List[SysctlParameterAssignment]:
    """
    parse_sysctl_configuration_text() - Parse a sysctl.conf/sysctl.d file
    @raw_text: File contents
    @source_path: Path recorded on each assignment (for the drift view)
    Return: Assignments in file order. '#'/';' comment lines and junk are skipped;
    a leading '-' (ignore-errors, sysctl -p semantics) is remembered.
    """
    out: List[SysctlParameterAssignment] = []
    for line_number, line in enumerate(raw_text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped[0] in "#;":
            continue
        match = _RE_SYSCTL_ASSIGNMENT.match(line)
        if not match:
            continue
        out.append(SysctlParameterAssignment(
            key=canonical_sysctl_key(match.group(2)),
            value=match.group(3).strip(),
            source_path=source_path,
            line_number=line_number,
            raw_line=line,
            ignore_errors=bool(match.group(1)),
        ))
    return out


def discover_sysctl_configuration_files(
    directories: Iterable[Path] = SYSCTL_CONFIGURATION_DIRECTORIES_IN_PRECEDENCE_ORDER,
    legacy_file: Path = SYSCTL_LEGACY_CONFIGURATION_FILE,
) -> List[Path]:
    """
    discover_sysctl_configuration_files() - Effective config file list
    Return: Sorted *.conf files (same-name files resolved by directory
    precedence) followed by /etc/sysctl.conf, mirroring `sysctl --system`.
    """
    chosen: Dict[str, Path] = {}
    for directory in directories:  # already highest priority first
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.conf")):
            if path.is_file():
                chosen.setdefault(path.name, path)
    files = [chosen[name] for name in sorted(chosen)]
    if legacy_file.is_file():
        files.append(legacy_file)
    return files


def collect_persistent_sysctl_assignments(
    files: Optional[Iterable[Path]] = None,
) -> Dict[str, SysctlParameterAssignment]:
    """Merge all effective config files; later files (and lines) win."""
    merged: Dict[str, SysctlParameterAssignment] = {}
    for path in (discover_sysctl_configuration_files() if files is None else files):
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for assignment in parse_sysctl_configuration_text(text, Path(path)):
            merged[assignment.key] = assignment
    return merged


def read_live_sysctl_value(key: str, proc_root: Path = SYSCTL_LIVE_PROC_ROOT) -> Optional[str]:
    """Read /proc/sys/<dotted-key>; None when the parameter does not exist."""
    path = Path(proc_root).joinpath(*canonical_sysctl_key(key).split("."))
    try:
        return normalise_sysctl_value(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None


def discover_live_sysctl_keys(proc_root: Path = SYSCTL_LIVE_PROC_ROOT) -> List[str]:
    """Walk /proc/sys and return every parameter in dotted form (sorted)."""
    root = Path(proc_root)
    if not root.is_dir():
        return []
    return sorted(
        ".".join(path.relative_to(root).parts)
        for path in root.rglob("*")
        if path.is_file()
    )


def build_sysctl_parameter_reports(
    persistent: Optional[Dict[str, SysctlParameterAssignment]] = None,
    include_all_live: bool = False,
    proc_root: Path = SYSCTL_LIVE_PROC_ROOT,
) -> List[SysctlParameterReport]:
    """
    build_sysctl_parameter_reports() - Overlay persistent values onto live ones
    @persistent: Pre-collected assignments (re-read from disk when None)
    @include_all_live: Also list every live key, not just persistent ones
    @proc_root: /proc/sys root (temp dir in tests)
    Return: Sorted reports with a drift flag when persistent != live.
    """
    persistent = collect_persistent_sysctl_assignments() if persistent is None else persistent
    keys = set(persistent)
    if include_all_live:
        keys.update(discover_live_sysctl_keys(proc_root))
    reports: List[SysctlParameterReport] = []
    for key in sorted(keys):
        live = read_live_sysctl_value(key, proc_root)
        assignment = persistent.get(key)
        persistent_value = assignment.value if assignment else None
        reports.append(SysctlParameterReport(
            key=key,
            live_value=live,
            persistent_value=persistent_value,
            persistent_source=assignment.source_path if assignment else None,
            drift=(persistent_value is not None and live is not None
                   and normalise_sysctl_value(persistent_value) != normalise_sysctl_value(live)),
        ))
    return reports


def render_sysctl_dropin(assignments: Dict[str, str], note: str = "") -> str:
    """Serialize a key->value mapping to our deterministic drop-in format."""
    lines = [
        f"# Managed by {APP_NAME} v{APP_VERSION} -- sysctl kernel parameters.",
        "# This file is archctl's drop-in: edit it through `archctl tweaks sysctl set`",
        "# (or by hand, if you enjoy being overwritten on the next apply).",
    ]
    if note:
        lines.append(f"# {note}")
    lines.append("")
    lines.extend(f"{key} = {value}" for key, value in sorted(assignments.items()))
    return "\n".join(lines).rstrip() + "\n"


def build_sysctl_dropin_write_plan(target_path: Path, updates: Dict[str, str]) -> SysctlDropinWritePlan:
    """Merge updates into the existing drop-in and prepare the diff."""
    target_path = Path(target_path)
    existed = target_path.exists()
    prior = target_path.read_text(encoding="utf-8", errors="replace") if existed else ""
    merged = {a.key: a.value for a in parse_sysctl_configuration_text(prior, target_path)}
    merged.update({canonical_sysctl_key(k): v for k, v in updates.items()})
    return SysctlDropinWritePlan(
        target_path=target_path,
        prior_text=prior,
        proposed_text=render_sysctl_dropin(merged),
        target_existed=existed,
        updates=dict(updates),
    )


def apply_sysctl_dropin_write_plan(
    plan: SysctlDropinWritePlan,
    runner: ArchctlPrivilegedCommandRunner,
    log_cb: Callable[[str], None] = print,
    validate_with_sysctl: bool = True,
) -> Tuple[bool, str]:
    """
    apply_sysctl_dropin_write_plan() - Backup, write, validate, restore on failure
    @plan: Prepared write plan (diff already shown to the user by the caller)
    @runner: ArchctlPrivilegedCommandRunner (handles backup/atomic/privileged)
    @log_cb: Status callback
    @validate_with_sysctl: Run `sysctl -p <dropin>` after writing
    Return: (success, message). On validation failure the old drop-in is restored.
    """
    if not plan.has_changes():
        return True, f"No changes needed for {plan.target_path}."
    ok, message = runner.write_system_file(plan.target_path, plan.proposed_text, backup=True)
    if not ok:
        return False, message
    log_cb(message)
    if not validate_with_sysctl:
        return True, f"{message} (validation skipped)"
    log_cb(f"Validating with `sysctl -p {plan.target_path}` ...")
    rc, out, err = runner.run(["sysctl", "-p", str(plan.target_path)], need_root=True, timeout=30)
    if rc == 0:
        return True, f"{message}; validated with sysctl -p."
    error_lines = [ln for ln in (err or out or f"exit {rc}").strip().splitlines() if ln.strip()]
    detail = error_lines[-1] if error_lines else f"exit {rc}"
    if plan.target_existed or plan.prior_text:
        restored_ok, restored_msg = runner.write_system_file(plan.target_path, plan.prior_text, backup=False)
        restore_note = f"previous drop-in restored ({restored_msg})" if restored_ok else f"RESTORE FAILED: {restored_msg}"
    else:
        removed = runner.remove_system_file(plan.target_path)
        restore_note = "new drop-in removed" if removed else "could not remove the new drop-in"
    return False, f"sysctl -p rejected the drop-in (rc={rc}: {detail[:120]}); {restore_note}."


def build_sysctl_kernel_parameter_tweak_module_definition() -> SystemTweakModuleDefinition:
    """Metadata for the implemented sysctl module (`sysctl -a`, sysctl.d drop-ins)."""
    return SystemTweakModuleDefinition(
        slug="sysctl",
        display_name="Sysctl kernel parameters",
        short_description="View persistent /etc/sysctl.d/*.conf vs live /proc/sys values, preview and safely write our numbered drop-in.",
        target_files_and_tools=(
            "/etc/sysctl.d/*.conf (persistent values, read-only context)",
            str(DEFAULT_SYSCTL_DROPIN_PATH) + " (the only file archctl writes)",
            "/proc/sys/* (live values)",
            "`sysctl -p <drop-in>` (validation and rollback trigger)",
        ),
        implementation_status=SYSTEM_TWEAK_STATUS_IMPLEMENTED,
        humour_note="vm.swappiness: lower is smugger, but your RAM is the real judge.",
    )

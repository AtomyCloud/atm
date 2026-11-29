"""Offline VS Code/current and Codex snapshots; never execute restored code."""

import json
from contextlib import closing
import os
from pathlib import Path
import platform
import pwd
import re
import shutil
import signal
import sqlite3
import stat
import sys
import tempfile
import uuid

from state import (MAX_METADATA_SIZE, PROTECTED, absolute, copy_entry, inside,
                   inventory, no_links, stamp, tr, username, validate_device)
from apps_backup import capacity
import codex_paths

MANIFEST = "atm-vscode-backup.json"
VERSION = re.compile(r"code_[0-9]+\.[0-9]+\.[0-9]+")


def directory(value):
    path = absolute(value)
    no_links(path)
    if not path.is_dir():
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_PATH_NOT_FOUND", item=path))
    return path


def account(user=None, home=None, restoring=False):
    if os.getuid() == 0 or os.geteuid() != os.getuid() or os.environ.get("SUDO_USER"):
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_USER_ONLY"))
    try:
        entry = pwd.getpwnam(username(user)) if user else pwd.getpwuid(os.getuid())
    except KeyError:
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_HOME_NOT_FOUND", user=user)) from None
    if entry.pw_uid == 0 or (restoring and entry.pw_uid != os.getuid()):
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_ACCOUNT_REQUIRED", user=entry.pw_name))
    path = directory(home if entry.pw_uid == os.getuid() and home else entry.pw_dir)
    if path == Path("/") or path.stat().st_uid != entry.pw_uid:
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_HOME_NOT_FOUND", user=entry.pw_name))
    return entry, path


def idle(proc=Path("/proc"), uid=None):
    if not proc.is_dir():
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_PROCESS_CHECK"))
    blocked = []
    for item in proc.iterdir():
        if not item.name.isdigit():
            continue
        try:
            if item.stat().st_uid != (os.getuid() if uid is None else uid):
                continue
            for executable in sorted(codex_paths.process_names(item) & codex_paths.APPLICATIONS):
                blocked.append(f"{executable} (PID {item.name})")
        except (FileNotFoundError, ProcessLookupError):
            continue
        except (PermissionError, ValueError):
            raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_PROCESS_CHECK")) from None
    if blocked:
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_BUSY", processes=", ".join(blocked[:20])))


def scan(root):
    """Reject special/unreadable files and fingerprint metadata without opening chats."""
    records, size = {}, 0
    pending = [root]
    while pending:
        path = pending.pop()
        info = path.lstat()
        key = path.relative_to(root).as_posix()
        records[key] = (info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
                        info.st_dev, info.st_ino)
        if stat.S_ISDIR(info.st_mode):
            if not os.access(path, os.R_OK | os.X_OK):
                raise PermissionError(tr("ATM_PLUGIN_BACKUP_RESTORE_UNREADABLE_DIRECTORY") + f": {path}")
            pending.extend(path.iterdir())
        elif stat.S_ISREG(info.st_mode):
            if not os.access(path, os.R_OK):
                raise PermissionError(tr("ATM_PLUGIN_BACKUP_RESTORE_UNREADABLE_FILE") + f": {path}")
            size += info.st_size
        elif stat.S_ISLNK(info.st_mode):
            records[key] += (os.readlink(path),)
        else:
            raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_SPECIAL", path=path))
    return records, size


def required_space(size, entries):
    return size + entries * 4096 + size // 100 + 16 * 1024 * 1024


def free_space(path, required):
    while not path.exists():
        path = path.parent
    return capacity(path, required)


def separate(paths):
    for index, first in enumerate(paths):
        for second in paths[index + 1:]:
            if inside(first, second) or inside(second, first):
                raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_OVERLAP"))


def sources(home, vscode_root, codex_home):
    home = directory(home)
    root = directory(vscode_root)
    current = root / "current"
    if not current.is_symlink():
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_CURRENT", path=current))
    active = current.resolve(strict=True)
    if active.parent != root or not VERSION.fullmatch(active.name):
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_CURRENT", path=current))
    directory(active)
    directory(active / "data")
    for executable in (active / "code", active / "bin/code"):
        no_links(executable)
        if not executable.is_file() or executable.is_symlink():
            raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_PATH_NOT_FOUND", item=executable))
    codex = absolute(codex_home)
    no_links(codex)
    if inside(home, codex) or any(inside(codex, Path(item)) for item in PROTECTED):
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_OVERLAP"))
    separate([root, codex])
    if codex.exists():
        directory(codex)
    return home, root, current, active, codex


def backup(home, vscode_root, codex_home, destination, media_root, mountinfo,
           mount_id=None, dry_run=False, proc=Path("/proc")):
    home, root, current, active, codex = sources(home, vscode_root, codex_home)
    def check_idle():
        uid = home.stat().st_uid
        idle(proc) if uid == os.getuid() else idle(proc, uid)
    check_idle()
    if not destination:
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_DESTINATION_REQUIRED"))
    destination = absolute(destination)
    no_links(destination)
    separate([destination, root, codex])
    if destination.exists() and not destination.is_dir():
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_DESTINATION_DIRECTORY"))
    selected = {"vscode": active}
    if codex.exists():
        selected["codex"] = codex
    else:
        print(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_NO_CODEX", path=codex), file=sys.stderr)
    before = {key: scan(path) for key, path in selected.items()}
    size = sum(value[1] for value in before.values())
    required = required_space(size, sum(len(value[0]) for value in before.values()))
    device = validate_device(destination, media_root, mountinfo, mount_id)
    plan = {"source_home": str(home), "current": str(current), "vscode": str(active),
            "codex": str(codex) if "codex" in selected else None, "destination": str(destination),
            "source_bytes": size, "required_bytes": required,
            "available_bytes": free_space(destination, required), "dry_run": dry_run}
    if dry_run:
        return plan
    validate_device(destination, media_root, mountinfo, device)
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".atm-vscode-pending-", dir=destination))
    final = destination / f"atm-vscode-{stamp()}-{uuid.uuid4().hex[:12]}"
    try:
        stored = {}
        for key, path in selected.items():
            skipped = []
            copy_entry(path, stage / key, path.parent, [], [], skipped)
            if skipped or scan(path) != before[key]:
                raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_CHANGED"))
            stored[key] = inventory(stage / key)
        check_idle()
        if current.resolve(strict=True) != active or any(scan(path) != before[key] for key, path in selected.items()):
            raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_CHANGED"))
        metadata = {"format": "atm-vscode", "schema": 1, "status": "success",
                    "version_dir": active.name, "source_home": str(home), "source_codex": str(codex),
                    "created_at": stamp(), "system": platform.system(), "machine": platform.machine(),
                    "codex_included": "codex" in selected, "inventories": stored}
        encoded = (json.dumps(metadata, indent=2) + "\n").encode()
        if len(encoded) > MAX_METADATA_SIZE:
            raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_METADATA_TOO_LARGE"))
        (stage / MANIFEST).write_bytes(encoded)
        (stage / MANIFEST).chmod(0o600)
        (stage / ".gitignore").write_text("*\n")
        validate_device(destination, media_root, mountinfo, device)
        stage.rename(final)
        return dict(plan, backup=str(final))
    finally:
        # Never clean a path on a disconnected or replaced device.
        try:
            validate_device(destination, media_root, mountinfo, device)
        except ValueError:
            pass
        else:
            if stage.exists():
                shutil.rmtree(stage)


def load(source):
    root = directory(source)
    path = root / MANIFEST
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_METADATA_SIZE:
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_INVALID"))
    obj = json.loads(path.read_text())
    if (not isinstance(obj, dict) or obj.get("format") != "atm-vscode" or type(obj.get("schema")) is not int
            or obj["schema"] != 1 or obj.get("status") != "success"
            or not isinstance(obj.get("version_dir"), str) or not VERSION.fullmatch(obj["version_dir"])
            or type(obj.get("codex_included")) is not bool
            or not isinstance(obj.get("source_home"), str) or not isinstance(obj.get("source_codex"), str)
            or not isinstance(obj.get("inventories"), dict)):
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_INVALID"))
    absolute(obj["source_home"])
    absolute(obj["source_codex"])
    expected = {"vscode", "codex"} if obj["codex_included"] else {"vscode"}
    if set(obj["inventories"]) != expected or {p.name for p in root.iterdir()} != expected | {MANIFEST, ".gitignore"}:
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_INVALID"))
    for name in expected:
        directory(root / name)
        if inventory(root / name) != obj["inventories"][name]:
            raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_INTEGRITY_FAILED"))
    directory(root / "vscode/data")
    for name in ("code", "bin/code"):
        path = root / "vscode" / name
        no_links(path)
        if not path.is_file():
            raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_INVALID"))
    return root, obj


def target_path(value, home):
    path = absolute(value)
    no_links(path)
    repo = Path(__file__).resolve().parents[2]
    if (len(path.parts) < 3 or inside(home, path) or inside(repo, path) or inside(path, repo)
            or any(inside(path, Path(item)) for item in PROTECTED)):
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_UNSAFE_RESTORE_TARGET"))
    if path.exists() and not path.is_dir():
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_RESTORE_TARGET_DIRECTORY"))
    return path


def publish(replacements):
    """Commit same-filesystem renames; retain each previous path for recovery."""
    actions = []
    old_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM})
    try:
        for staged, target, recovery in replacements:
            moved = False
            if os.path.lexists(target):
                target.rename(recovery)
                moved = True
            actions.append([staged, target, recovery, moved, False])
            staged.rename(target)
            actions[-1][4] = True
    except BaseException:
        failed = []
        for staged, target, recovery, moved, installed in reversed(actions):
            try:
                if installed:
                    target.rename(staged)
                if moved:
                    recovery.rename(target)
            except OSError:
                failed.append(str(recovery))
        if failed:
            raise OSError(tr("ATM_PLUGIN_BACKUP_RESTORE_ROLLBACK_FAILED", recovery=", ".join(failed))) from None
        raise
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
    return [str(recovery) for _, _, recovery, moved, _ in actions if moved]


def repair_staged_codex(payload, home, codex, metadata):
    """Repair only a verified staging copy, binding recovery records to its final path."""
    if not list(payload.glob("state_*.sqlite")):
        return {"status": "no-state-database", "counts": {}, "recovery": None}
    path = codex_paths.database(home, payload)
    with closing(codex_paths.connect(path, writable=True)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            plan = codex_paths.repair_plan(
                db, absolute(metadata["source_home"]), home, absolute(metadata["source_codex"]), codex,
                payload_codex=payload, allow_same_home=True)
            folder = None
            if plan["changes"]:
                folder = codex_paths.backup(path, home, payload, plan, logical_codex=codex, quiet=True)
                codex_paths.write_changes(db, plan)
            db.commit()
        except BaseException:
            db.rollback()
            raise
    return {"status": "repaired" if plan["changes"] else "unchanged", "counts": plan["counts"],
            "missing_project_directories": plan["missing_project_directories"],
            "recovery": str(codex / folder.relative_to(payload)) if folder else None}


def restore(source, home, vscode_root, codex_home, dry_run=False, proc=Path("/proc"),
            preserve_codex_paths=False):
    home = directory(home)
    codex_paths.owned(home, directory=True)
    idle(proc)
    root, obj = load(source)
    if obj.get("system") != platform.system() or obj.get("machine") != platform.machine():
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_PLATFORM"))
    vscode = target_path(vscode_root, home)
    codex = target_path(codex_home, home)
    separate([root, vscode, codex])
    target = target_path(vscode / obj["version_dir"], home)
    current = vscode / "current"
    if os.path.lexists(current) and not current.is_symlink():
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_CURRENT", path=current))
    selected = {"vscode": target}
    if obj["codex_included"]:
        selected["codex"] = codex
    changed_home = obj["source_home"] != str(home) or obj["source_codex"] != str(codex)
    repair = obj["codex_included"] and changed_home and not preserve_codex_paths
    if repair and (not inside(codex, home) or not inside(absolute(obj["source_codex"]), absolute(obj["source_home"]))):
        raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_REPAIR_SCOPE"))
    before = {key: scan(path) if path.exists() else None for key, path in selected.items()}
    old_current = os.readlink(current) if current.is_symlink() else None
    sizes = {name: scan(root / name) for name in selected}
    needs = {}
    # Aggregate requests on shared filesystems instead of checking each tree in isolation.
    for name, path in selected.items():
        ancestor = path.parent
        while not ancestor.exists():
            ancestor = ancestor.parent
        device = ancestor.stat().st_dev
        required = required_space(sizes[name][1], len(sizes[name][0]))
        if name == "codex" and repair:
            required += 2 * sum(p.stat().st_size for p in (root / name).glob("state_*.sqlite*")
                                if p.is_file() and not p.is_symlink()) + 16 * 1024 * 1024
        needs.setdefault(device, [ancestor, 0])[1] += required
    available = {str(path): free_space(path, required) for path, required in needs.values()}
    plan = {"source": str(root), "vscode_target": str(target), "current": str(current),
            "launch": str(current / "bin/code"),
            "codex_target": str(codex) if obj["codex_included"] else None,
            "source_home": obj["source_home"], "target_home": str(home),
            "paths_preserved": not repair, "codex_path_repair": "staged" if repair else "disabled",
            "available_bytes": available, "dry_run": dry_run}
    if changed_home and obj["codex_included"]:
        message = (tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_REPAIR_PLAN", source=obj["source_home"], target=str(home))
                   if repair else tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_OLD_PATHS", source=obj["source_home"], target=str(home)))
        print(message, file=sys.stderr)
    if dry_run:
        return plan
    containers, replacements = [], []
    suffix = f".before-atm-restore-{stamp()}-{uuid.uuid4().hex[:12]}"
    try:
        for name, path in selected.items():
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix=".atm-vscode-restore-", dir=path.parent))
            containers.append(stage)
            skipped = []
            copy_entry(root / name, stage / "payload", root, [], [], skipped)
            if skipped or inventory(stage / "payload") != obj["inventories"][name]:
                raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_STAGING_INTEGRITY_FAILED"))
            replacements.append((stage / "payload", path, path.with_name(path.name + suffix)))
        if repair:
            payload = next(staged for staged, path, _ in replacements if path == codex)
            try:
                plan["codex_path_repair"] = repair_staged_codex(payload, home, codex, obj)
            except (OSError, ValueError, sqlite3.Error) as error:
                raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_REPAIR_FAILED", error=error)) from None
        link_stage = Path(tempfile.mkdtemp(prefix=".atm-vscode-link-", dir=vscode))
        containers.append(link_stage)
        (link_stage / "current").symlink_to(target.name)
        replacements.append((link_stage / "current", current, current.with_name("current" + suffix)))
        if load(root)[1] != obj:
            raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_BACKUP_CHANGED"))
        idle(proc)
        for name, path in selected.items():
            no_links(path)
            if (scan(path) if path.exists() else None) != before[name]:
                raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_CHANGED"))
        if (os.readlink(current) if current.is_symlink() else None) != old_current or (
                os.path.lexists(current) and not current.is_symlink()):
            raise ValueError(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_CHANGED"))
        plan["recovery"] = publish(replacements)
        if repair:
            result = plan["codex_path_repair"]
            if result["status"] == "no-state-database":
                print(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_NO_STATE"), file=sys.stderr)
            else:
                counts = result["counts"]
                print(tr("ATM_PLUGIN_BACKUP_RESTORE_VSCODE_REPAIR_RESULT",
                         count=sum(n for key, n in counts.items() if key.endswith(".repairable")),
                         missing=sum(n for key, n in counts.items() if key.endswith(".missing_target"))),
                      file=sys.stderr)
        return plan
    finally:
        for stage in containers:
            if stage.exists():
                shutil.rmtree(stage)

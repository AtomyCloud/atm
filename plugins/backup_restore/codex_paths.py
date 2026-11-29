#!/usr/bin/env python3
"""Shared Codex metadata repair and manual Linux CLI; never executes Codex."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import time


FORMAT = "atm-codex-path-repair-v1"
FIELDS = {"threads": ("rollout_path", "cwd"), "project_roots": ("path",)}
KEYS = {"threads": ("id",), "project_roots": ("project_id", "position")}
TIMEOUT = 5
APPLICATIONS = {"code", "code-insiders", "codex", "codex-desktop", "chatgpt"}


def absolute(value):
    path = Path(value).expanduser()
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Use absolute paths without '..'.")
    return path


def within(path, parent):
    return path == parent or parent in path.parents


def no_links(path):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("Linked paths are not supported: " + str(path))


def owned(path, directory=False):
    no_links(path)
    info = path.stat()
    kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not kind or info.st_uid != os.getuid() or (not directory and info.st_nlink != 1):
        raise ValueError("Expected an unlinked path owned by the current user: " + str(path))


def process_names(item):
    try:
        name = Path(os.readlink(item / "exe")).name.removesuffix(" (deleted)").lower()
        if name:
            return {name}
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        pass

    # Linux may deny exe even for same-UID services (e.g. ssh-agent).
    # Use both available names; command arguments must never enter diagnostics.
    names = set()
    try:
        with (item / "comm").open("rb") as stream:
            name = os.fsdecode(stream.read(256)).rstrip("\n").lower()
        if name:
            names.add(name)
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        pass
    try:
        with (item / "cmdline").open("rb") as stream:
            first, separator, _ = stream.read(4096).partition(b"\0")
        if first and separator:
            name = Path(os.fsdecode(first)).name.lower()
            if name:
                names.add(name)
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        pass
    if names:
        return names
    item.stat()  # A process that disappeared is handled by idle().
    raise ValueError(
        f"Cannot identify same-user process PID {item.name}: exe, comm and cmdline "
        f"are unavailable or empty. Inspect with: ps -p {item.name} -o pid=,comm=. "
        "Close VS Code/Codex and retry from a normal terminal; do not use sudo."
    )


def idle(proc=Path("/proc")):
    if not proc.is_dir():
        raise ValueError("Accessible Linux /proc is required. Close VS Code and Codex first.")
    found = []
    for item in proc.iterdir():
        if not item.name.isdigit():
            continue
        try:
            if item.stat().st_uid != os.getuid():
                continue
            for name in sorted(process_names(item) & APPLICATIONS):
                found.append(f"{name} (PID {item.name})")
        except (FileNotFoundError, ProcessLookupError):
            continue
        except PermissionError:
            raise ValueError(
                f"Cannot inspect process PID {item.name}; refusing to continue. "
                f"Inspect with: ps -p {item.name} -o pid=,comm=. Do not use sudo."
            ) from None
    if found:
        raise ValueError("Close these applications normally, then retry: " + ", ".join(found[:20]))


def database(home, codex, name=None):
    owned(home, directory=True)
    owned(codex, directory=True)
    if codex == home or not within(codex, home):
        raise ValueError("CODEX_HOME must be inside the destination user's home.")
    if name is not None:
        if not re.fullmatch(r"state_[0-9]+\.sqlite", name):
            raise ValueError("--database must be a basename such as state_5.sqlite.")
        paths = [codex / name]
    else:
        paths = sorted(codex.glob("state_*.sqlite"))
    if len(paths) != 1:
        raise ValueError("Expected one state database; use --database if several exist.")
    path = paths[0]
    if not re.fullmatch(r"state_[0-9]+\.sqlite", path.name):
        raise ValueError("Unexpected state database name.")
    owned(path)
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = path.with_name(path.name + suffix)
        if os.path.lexists(sidecar):
            owned(sidecar)
    return path


def connect(path, writable=False):
    db = sqlite3.connect(path.as_uri() + ("?mode=rw" if writable else "?mode=ro"),
                         uri=True, isolation_level=None, timeout=TIMEOUT)
    db.execute("PRAGMA trusted_schema=OFF")
    if writable:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
    else:
        db.execute("PRAGMA query_only=ON")
    return db


def validate(db):
    if list(db.execute("PRAGMA integrity_check")) != [("ok",)]:
        raise ValueError("SQLite integrity check failed; no repair is allowed.")
    tables = {row[0]: row[1] for row in db.execute("SELECT name,type FROM sqlite_master")}
    for table in FIELDS:
        if table == "project_roots" and table not in tables:
            continue
        if tables.get(table) != "table":
            raise ValueError("Unsupported SQLite schema: " + table)
        cols = list(db.execute(f'PRAGMA table_info("{table}")'))
        names = {c[1] for c in cols}
        keys = tuple(c[1] for c in sorted(cols, key=lambda c: c[5]) if c[5])
        if not set(FIELDS[table] + KEYS[table]) <= names or keys != KEYS[table]:
            raise ValueError("Unsupported SQLite columns or primary keys: " + table)
    return tables


def rebase(value, mappings):
    if not isinstance(value, str) or not value.startswith("/"):
        return None
    path = absolute(value)
    for old, new in mappings:
        if within(path, old):
            return new / path.relative_to(old)
    return None


def existing(path, directory):
    no_links(path)
    return path.is_dir() if directory else path.is_file()


def rollout_file(path):
    if existing(path, False):
        return path
    # Codex can keep a logical .jsonl path in SQLite after compressing the file.
    if path.suffix == ".jsonl" and not path.exists():
        compressed = path.with_name(path.name + ".zst")
        if existing(compressed, False):
            return compressed
    return None


def repair_plan(db, old_home, new_home, old_codex, codex, project_maps=(), *,
                payload_codex=None, allow_same_home=False):
    tables = validate(db)
    if (within(new_home, old_home) or within(old_home, new_home)) and not (
            allow_same_home and new_home == old_home):
        raise ValueError("Source and destination homes must be different and separate.")
    if not within(old_codex, old_home) or old_codex == old_home:
        raise ValueError("The old Codex directory must be inside the old home.")
    mappings = []
    for old, new in project_maps:
        if not within(old, old_home) or not within(new, new_home) or not existing(new, True):
            raise ValueError("Project mappings require an old-home path and an existing new-home directory.")
        if any(old == previous for previous, _ in mappings):
            raise ValueError("Duplicate project mapping.")
        mappings.append((old, new))
    mappings.sort(key=lambda pair: len(pair[0].parts), reverse=True)
    mappings.append((old_home, new_home))
    changes, counts, missing_dirs = [], Counter(), set()
    for table, fields in FIELDS.items():
        if table not in tables:
            continue
        keys = KEYS[table]
        columns = keys + fields
        sql = 'SELECT ' + ','.join('"' + c + '"' for c in columns) + f' FROM "{table}"'
        for row in db.execute(sql):
            counts[table + ".rows"] += 1
            for index, column in enumerate(fields, len(keys)):
                before = row[index]
                rollout = column == "rollout_path"
                target = rebase(before, [(old_codex, codex)] if rollout else mappings)
                if target is None or str(target) == before:
                    continue
                label = table + "." + column
                counts[label + ".old_reference"] += 1
                if rollout and target.relative_to(codex).parts[:1] not in (("sessions",), ("archived_sessions",)):
                    raise ValueError("Unexpected rollout outside sessions/archived_sessions.")
                stored_target = payload_codex / target.relative_to(codex) if rollout and payload_codex else target
                payload = rollout_file(stored_target) if rollout else None
                available = payload is not None if rollout else existing(target, True)
                if not available:
                    counts[label + ".missing_target"] += 1
                    if not rollout:
                        missing_dirs.add(str(target))
                    continue
                if rollout and payload.name.endswith(".jsonl.zst"):
                    counts[label + ".compressed_target"] += 1
                changes.append({"table": table, "column": column, "key": list(row[:len(keys)]),
                                "before": before, "after": str(target)})
                counts[label + ".repairable"] += 1
    return {"changes": changes, "counts": dict(counts), "missing_project_directories": sorted(missing_dirs)}


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def row_value(db, change):
    keys = KEYS[change["table"]]
    where = " AND ".join(f'"{key}"=?' for key in keys)
    row = db.execute(f'SELECT "{change["column"]}" FROM "{change["table"]}" WHERE {where}',
                     change["key"]).fetchone()
    if row is None:
        raise ValueError("A referenced row no longer exists; refusing to overwrite newer state.")
    return row[0]


def undo_plan(db, folder, path, home, codex):
    validate(db)
    owned(folder, directory=True)
    manifest = folder / "repair.json"
    snapshot = folder / "before.sqlite"
    owned(manifest)
    owned(snapshot)
    if manifest.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("Recovery metadata is too large.")
    obj = json.loads(manifest.read_text())
    if (not isinstance(obj, dict) or obj.get("format") != FORMAT
            or obj.get("database") != str(path) or obj.get("destination_home") != str(home)
            or obj.get("codex_home") != str(codex) or digest(snapshot) != obj.get("backup_sha256")
            or not isinstance(obj.get("changes"), list)):
        raise ValueError("Recovery backup does not match this database/home, or its checksum failed.")
    changes, seen = [], set()
    with closing(connect(snapshot)) as original:
        validate(original)
        for change in obj["changes"]:
            if (not isinstance(change, dict) or change.get("table") not in FIELDS
                    or change.get("column") not in FIELDS[change["table"]]
                    or not isinstance(change.get("key"), list)
                    or len(change["key"]) != len(KEYS[change["table"]])
                    or any(type(v) not in (str, int) for v in change["key"])
                    or not isinstance(change.get("before"), str) or not isinstance(change.get("after"), str)):
                raise ValueError("Invalid recovery change record.")
            identity = (change["table"], change["column"], tuple(change["key"]))
            if identity in seen or row_value(original, change) != change["before"]:
                raise ValueError("Recovery record does not match the original SQLite snapshot.")
            seen.add(identity)
            value = row_value(db, change)
            if value == change["before"]:
                continue
            if value != change["after"]:
                raise ValueError("A repaired path changed again; undo refused to preserve newer edits.")
            changes.append(dict(change, before=change["after"], after=change["before"]))
    return {"changes": changes, "counts": {"metadata_fields_to_undo": len(changes)},
            "missing_project_directories": []}


def backup(path, home, codex, plan, *, logical_codex=None, quiet=False):
    parent = codex / "path-repair-backups"
    no_links(parent)
    required = sum(p.stat().st_size for p in (path, path.with_name(path.name + "-wal")) if p.exists())
    if shutil.disk_usage(codex).free < required * 2 + 16 * 1024 * 1024:
        raise ValueError("Insufficient free space for the SQLite backup and repair.")
    parent.mkdir(mode=0o700, exist_ok=True)
    owned(parent, directory=True)
    if parent.stat().st_mode & 0o077:
        raise ValueError("Backup directory must be private (mode 700): " + str(parent))
    prefix = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-")
    folder = Path(tempfile.mkdtemp(prefix=prefix, dir=parent))
    if not quiet:
        print("Recovery directory: " + str(folder), flush=True)
    snapshot = folder / "before.sqlite"
    deadline = time.monotonic() + 120

    def progress(_status, _remaining, _total):
        if time.monotonic() > deadline:
            raise TimeoutError("SQLite backup timed out; no repair was applied.")

    # The caller holds BEGIN IMMEDIATE: another reader can copy the committed pre-repair state.
    with closing(connect(path)) as source, closing(sqlite3.connect(snapshot)) as target:
        source.backup(target, pages=256, progress=progress, sleep=0.1)
        if list(target.execute("PRAGMA integrity_check")) != [("ok",)]:
            raise ValueError("Backup integrity check failed; no repair was applied.")
    snapshot.chmod(0o600)
    recorded_codex = logical_codex or codex
    obj = {"format": FORMAT, "database": str(recorded_codex / path.name), "destination_home": str(home),
           "codex_home": str(recorded_codex), "backup_sha256": digest(snapshot), "changes": plan["changes"]}
    manifest = folder / "repair.json"
    with manifest.open("x") as stream:
        stream.write(json.dumps(obj, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    manifest.chmod(0o600)
    with snapshot.open("rb") as stream:
        os.fsync(stream.fileno())
    for directory in (folder, parent, codex):
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return folder


def authorize(action, table, column, _database, trigger):
    if action == sqlite3.SQLITE_UPDATE:
        return sqlite3.SQLITE_OK if trigger is None and column in FIELDS.get(table, ()) else sqlite3.SQLITE_DENY
    allowed = (sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_TRANSACTION)
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def write_changes(db, plan):
    """Apply an approved plan inside the caller's transaction, with write restrictions."""
    foreign_keys = list(db.execute("PRAGMA foreign_key_check"))
    db.set_authorizer(authorize)
    try:
        for change in plan["changes"]:
            table, column = change["table"], change["column"]
            where = " AND ".join(f'"{key}"=?' for key in KEYS[table])
            cursor = db.execute(f'UPDATE "{table}" SET "{column}"=? WHERE {where} AND "{column}"=?',
                                [change["after"], *change["key"], change["before"]])
            if cursor.rowcount != 1:
                raise ValueError("A repair no longer matches exactly one row.")
    finally:
        db.set_authorizer(None)
    validate(db)
    if list(db.execute("PRAGMA foreign_key_check")) != foreign_keys:
        raise ValueError("Foreign key validation changed; transaction rolled back.")
    if any(row_value(db, change) != change["after"] for change in plan["changes"]):
        raise ValueError("Post-repair verification failed.")


def apply(path, home, codex, expected, planner, check_idle=None):
    check_idle = check_idle or idle
    check_idle()
    database(home, codex, path.name)
    with closing(connect(path, writable=True)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            current = planner(db)
            if current != expected:
                raise ValueError("The repair plan changed after preview; run the preview again.")
            folder = backup(path, home, codex, current)
            check_idle()
            if planner(db) != current:
                raise ValueError("Files changed while creating the backup; retry with applications closed.")
            write_changes(db, current)
            check_idle()
            db.commit()
            return folder
        except BaseException:
            db.rollback()
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-home", help="Original account home recorded in the backup")
    parser.add_argument("--old-codex-home", help="Original CODEX_HOME, if not OLD_HOME/.codex")
    parser.add_argument("--codex-home", default=os.environ.get("CODEX_HOME"), help="Restored Codex directory")
    parser.add_argument("--database", help="State database basename, required only if several exist")
    parser.add_argument("--project-map", nargs=2, action="append", default=[], metavar=("OLD", "NEW"))
    parser.add_argument("--undo", help="Recovery directory; undo only the recorded metadata changes")
    parser.add_argument("--apply", action="store_true", help="Confirm interactively and apply; otherwise preview only")
    args = parser.parse_args(argv)
    try:
        if os.geteuid() == 0 or os.environ.get("SUDO_USER"):
            raise ValueError("Run as the destination user, without sudo.")
        if sys.platform != "linux":
            raise ValueError("This first repair tool supports Linux only.")
        home = absolute(pwd.getpwuid(os.getuid()).pw_dir)
        codex = absolute(args.codex_home or home / ".codex")
        if args.undo:
            if args.old_home or args.old_codex_home or args.project_map:
                raise ValueError("Do not combine --undo with migration mappings.")
            recovery = absolute(args.undo)
        else:
            if not args.old_home:
                raise ValueError("Specify --old-home using the original account home from the backup.")
            old_home = absolute(args.old_home)
            old_codex = absolute(args.old_codex_home or old_home / ".codex")
            if within(home, old_home) or within(old_home, home):
                raise ValueError("Run on the NEW computer/account, not the source account.")
        idle()
        path = database(home, codex, args.database)
        if args.undo:
            planner = lambda db: undo_plan(db, recovery, path, home, codex)
        else:
            maps = [(absolute(old), absolute(new)) for old, new in args.project_map]
            planner = lambda db: repair_plan(db, old_home, home, old_codex, codex, maps)
        with closing(connect(path)) as db:
            db.execute("BEGIN")
            plan = planner(db)
        print(json.dumps({"database": str(path), "mode": "undo" if args.undo else "repair",
                          "apply": args.apply, "fields_to_change": len(plan["changes"]),
                          "counts": plan["counts"], "missing_project_directories": plan["missing_project_directories"]}, indent=2))
        if not plan["changes"]:
            print("No eligible metadata changes. Missing files/directories are never invented.")
            return 0
        if not args.apply:
            print("Preview only. Use --apply to confirm. No SQL updates or backup files were created.")
            return 0
        print("Close all VS Code/Codex instances and keep them closed. Known process names are checked.")
        print("A private, unencrypted SQLite backup is created first. Conversation files/config/auth are not modified.")
        word = "UNDO" if args.undo else "REPAIR"
        if input(f"Type {word} to modify only the listed metadata fields: ").strip() != word:
            print("Cancelled.")
            return 0
        old_mask = os.umask(0o077)
        try:
            folder = apply(path, home, codex, plan, planner)
        finally:
            os.umask(old_mask)
        print("Metadata transaction committed; SQLite integrity verified.")
        print("Recovery directory: " + str(folder))
        print("Open VS Code manually to verify history. This does not guarantee visibility of every conversation.")
        return 0
    except (ValueError, OSError, sqlite3.Error, EOFError) as exc:
        print("Repair stopped: " + str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. Keep recovery files; rerun preview before proceeding.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())

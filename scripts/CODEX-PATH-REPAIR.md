# Codex Path Repair After Restore

Manual Linux tool for a restored Codex home belonging to a different OS user.
Python 3.9+ and its standard-library SQLite support are required. No ATM runtime,
network, package installation, sudo or third-party Python dependency is used.
This is a local recovery utility, **not an official OpenAI migration command**.
Codex's internal schema can change; unfamiliar schemas are refused.

The engine is shared with the Backup & Restore plugin, which now automatically
repairs supported Codex path metadata in its verified staging copy before
publishing a cross-user restore. Its normal restore confirmation covers that
repair. It derives the source from the backup manifest and the destination from
the selected OS account; no hardcoded source username is needed. See the
[plugin guide](../plugins/backup_restore/README.md#vs-code-and-codex) for its menus,
scope, recovery records and `--preserve-codex-paths` opt-out.

This manual CLI remains available for diagnosis, additional project mappings and
undo. Run it only on the restored copy, never on the original computer/account.
The manual migration command refuses identical/overlapping old and new homes
and does not accept an override for the destination login home.

## What Changes

Only these SQLite fields are eligible:

- `threads.rollout_path`: rebase the old Codex home to the restored Codex home,
  only when the corresponding file exists under `sessions` or `archived_sessions`,
  either as the recorded file or its `.jsonl.zst` compressed counterpart.
- `threads.cwd`: rebase the old account home to the new home, only for existing
  directories. Explicit project mappings can handle a changed folder layout.
- `project_roots.path`: same directory mapping, when that table is present.

Missing files/directories are counted and left unchanged. No placeholder sessions
or project directories are created. A missing target does not prove that a record
is a user-visible chat; the database can also contain subagent/exec records.

Codex may record `rollout-name.jsonl` in SQLite while storing only
`rollout-name.jsonl.zst`. The repair recognizes that exact sibling, preserving the
logical `.jsonl` filename in SQLite. It does not decompress, rename, create or
rewrite the session file. An explicitly recorded `.jsonl.zst` suffix also stays
unchanged. Symlinks are refused and directories are not accepted as payloads.
File presence is checked, not the compressed stream's integrity or completeness.
If neither representation exists, the path is still left unchanged even when
paginated turns/items exist in `thread_history_*.sqlite`.

Messages, IDs, titles, timestamps, account/provider fields, permissions, auth,
configuration, JSONL/Zstandard session files, session indices, symlinks and VS Code files
are not rewritten. Metadata inside JSONL files remains unchanged for this first
repair. The tool does not start Codex, request sign-in or bypass account access.
If a schema trigger attempts an unrelated write, the transaction is refused.

The CLI uses the destination account's home from the OS account database, not a
spoofed `HOME`. `CODEX_HOME` defaults to that home's `.codex`; it must be a real,
current-user-owned directory inside that home. Database/sidecar hardlinks and
symlinks, ambiguous databases and linked mapped paths are refused.
This first utility assumes SQLite is stored inside the selected Codex home.
Custom `sqlite_home`/`CODEX_SQLITE_HOME` layouts need separate analysis.

## 1. Prepare

Keep the original full backup. Close all VS Code and Codex CLI/desktop instances,
including background daemons, on the destination computer. Use a separate terminal
as the normal destination account. Do not reopen applications during the repair.
Known same-user executable names are checked through `/proc`; renamed wrappers
are not exhaustively detected. No process is killed automatically.

Some ordinary Linux services deny access to `/proc/PID/exe` even for the same
user. The tool falls back to `comm` and the first `cmdline` entry (program name),
without displaying command arguments. Either name identifying VS Code/Codex
blocks repair. A service identified as unrelated does not block merely because
its executable link is restricted. These name checks are a precaution, not a
guarantee against renamed applications or an application starting during repair.

If no name can be read for a process that still exists, repair remains blocked
and reports its PID. Inspect it with `ps -p PID -o pid=,comm=` (replace `PID` with
the reported number), close related applications normally and retry. Do not use
sudo, kill unrelated services or bypass the guard. An older script's generic
`Cannot check same-user processes` error requires the updated script on the
destination computer; it does not indicate database corruption.

Run from an updated ATM checkout containing `scripts/codex_repair_paths.py`.
That file is a compatibility entry point requiring
`plugins/backup_restore/codex_paths.py` in the same checkout. The latter is the
standalone standard-library engine and can be run directly by absolute path,
including from an independently downloaded plugin:

```bash
python3 -B "$HOME/Apps/atm/plugins/backup_restore/codex_paths.py" --help
```

## 2. Preview

Example: source `/home/php`, destination `/home/atomy`:

```bash
python3 -B scripts/codex_repair_paths.py --old-home /home/php
```

The default is a read-only SQL preview. It prints counters, proposed field totals
and missing project directories, not chat contents or credentials. It does not
create a backup or issue SQL updates. SQLite can manage shared-memory sidecars
when reading an existing WAL database; this is not an immutable forensic reader.

Earlier diagnostics checked only literal `.jsonl` paths and could incorrectly
report compressed sessions as missing. Rerun preview using the updated tool;
`threads.rollout_path.compressed_target` counts eligible paths with compressed
storage. The metadata update preserves the original filename representation.
Missing-target counters now mean neither recognized representation was found.
Directory-field totals remain separate and depend on existing destination projects.
The earlier read-only command's `rollout_exists: false` alone is not a failure:
that command does not check the `.zst` sibling, even after a successful repair.

After a partial repair, rerunning skips already corrected paths and can repair
the remaining compressed sessions. Preserve every recovery directory: undo of a
second repair reverts only that repair, not the earlier successful changes.

If project paths also changed beyond the username, provide the actual mapping:

```bash
python3 -B scripts/codex_repair_paths.py --old-home /home/php \
  --project-map /home/php/Downloads/atm /home/atomy/Github/AtomyCloud/atm
```

Both paths are examples: the NEW directory must already exist. Mappings can be
repeated; the most specific old prefix wins. Path-component boundaries are used,
not global string replacement. Review `missing_project_directories` before apply.

Optional selectors for a nonstandard layout:

```bash
python3 -B scripts/codex_repair_paths.py --old-home /home/php \
  --old-codex-home /home/php/custom-codex \
  --codex-home /home/atomy/custom-codex --database state_5.sqlite
```

## 3. Apply

Repeat the same preview options and add `--apply`:

```bash
python3 -B scripts/codex_repair_paths.py --old-home /home/php --apply
```

Type `REPAIR` at the confirmation prompt. There is no assume-yes flag. Keep the
printed recovery directory path. A repeat run is a no-op for already repaired
fields. Missing targets remain eligible for a future run after restoring them.

Before any metadata updates, the tool:

1. Revalidates the database, files and plan under a SQLite `BEGIN IMMEDIATE` lock.
2. Creates a consistent SQLite backup, including committed WAL content, using the
   SQLite backup API. It does not copy just the main database file or delete WALs.
3. Checks and flushes the backup and recovery metadata before executing updates.
4. Updates only the selected fields, checks database/foreign-key integrity and
   commits one transaction. Ordinary errors before commit roll back the updates.

Backup location:

```text
~/.codex/path-repair-backups/DATE-RANDOM/
  before.sqlite     Complete pre-operation database
  repair.json       Checksum, destination binding and reversible field changes
```

Directories are private (700), files 600. **The SQLite backup is unencrypted and
can contain private chat metadata/text. Do not upload it, commit it or attach it
to support requests.** Recovery metadata is written before the transaction: its
existence alone does not mean the repair committed. Rerun preview after an
interruption. The tool does not guarantee recovery from failing hardware or an
unreliable filesystem, and does not defeat another process deliberately racing
filesystem renames. Keep applications closed and retain the original backup.

## 4. Test In VS Code

```bash
"$HOME/Apps/vscode/current/bin/code"
```

Open the project at its new path and inspect the Codex history. If available,
check the all-projects history view as well. Successful SQL repair does not
guarantee visibility: extension versions, project filters, account/provider
context, stale JSONL metadata and genuinely missing session files may still matter.
Do not globally replace path strings or delete the database to force a rebuild.

Paginated history can also live in `thread_history_*.sqlite`; this utility does
not modify or replace that database. Counts of restored turns/items help compare
backups but do not alone prove byte-for-byte completeness. Older backups can have
fewer turns than a source account that has continued to be used. Do not overwrite
a destination history database to repair metadata paths. A still-old `cwd` means
its rebased project directory is absent; restore the project or use an explicit
mapping to its real existing location. The utility does not invent directories.

## 5. Undo Metadata Changes

Close applications again. Replace the example with the recovery directory printed
by the repair. First preview, then confirm `UNDO`:

```bash
python3 -B scripts/codex_repair_paths.py --undo "$HOME/.codex/path-repair-backups/DATE-RANDOM"
python3 -B scripts/codex_repair_paths.py --undo "$HOME/.codex/path-repair-backups/DATE-RANDOM" --apply
```

Undo reverses **only recorded field changes**, not the entire database. New chats
and unrelated edits remain. If a repaired path changed again or its row was
deleted, undo stops instead of overwriting newer state. Already-original fields
are no-ops. A new full SQLite backup is created before undo as well.

`before.sqlite` is retained for disaster recovery, but automatic full database
replacement is deliberately not offered. Do not blindly replace an active SQLite
file while WAL/SHM sidecars or application processes may still exist.

## Validation

```bash
python3 -B -m unittest discover -s scripts/tests -p 'test_codex_repair_paths.py' -v
```

Tests use temporary fake homes, transcripts and databases. They cover WAL backup,
preview/no-op, migration, compressed rollouts, explicit project mappings, missing files, process guards,
transaction rollback, trigger restrictions, preservation of unrelated data and
undo after new chats. The user validated the manual cross-computer repair,
including compressed rollouts: all expected histories appeared in VS Code.
Acceptance of the newly automated plugin flow remains a separate manual test.

Official context: [Codex state locations](https://learn.chatgpt.com/docs/config-file/config-advanced#config-and-state-locations)
and [environment variables](https://learn.chatgpt.com/docs/config-file/environment-variables).

# ATM - Backup & Restore

Plugin ID: `backup_restore`. Version: `0.0.1`. Full Setup is disabled.

Open **ATM - Backup & Restore** from ATM's main menu, or run:

```bash
atm install backup_restore
```

This is a portable adaptation of the local user/destination workflows in
`atool-1.0.0-hotfix7.zip`. Python 3 is required (standard library only).
There is no system installation, automatic dependency installation, network
download, sudo, shell configuration execution, or PATH modification.

## Menu

```text
🛡️ ATM — Backup & Restore Tool
Version: 0.0.1

🧭 Main menu
=========
1) 📦 Create backup
2) 🔄 Restore backup
3) Backup ATM / Apps (.tar.gz)
4) VS Code + Codex: full backup / restore
0) Back
q) Exit
Choose option [0]:
```

**Create backup** opens User selection, Backup type, and Backup destination.
The user picker offers `0) All users`, numbered home-directory users,
`m) Manual username`, and `q) Cancel` (the default). Like the ZIP, discovery
starts with real directories under `/home`, ignores symlinked/unsafe names and
root/service accounts, and includes the caller's configured home when suitable.
Known accounts with UID below 1000 or at/above 65534 are excluded. Orphaned
regular home-directory names remain selectable, following the original tool.
Manual names must match a discovered home; arbitrary paths/accounts are refused.

Backup type offers Full, Main folders, Safe (default), and Custom. Safe uses
`excludes.txt`; Main includes existing Desktop, Documents, Downloads, Pictures,
Videos, Music; Custom takes relative paths, one per prompt, applied to every
selected user. The whole operation fails if any selected home/path is unreadable
or missing; there is no silent user skipping or automatic sudo/elevation.

**Restore backup** asks for a snapshot root, then lists the users stored in that
snapshot, with the same All/number/manual/cancel choices. Enter a separate
absolute restore target. One selected user restores directly into it; All users
restores into `TARGET/USERNAME/` for every stored user. It does not depend on
those accounts still existing on the destination system.

List and Verify remain available through CLI actions shown below.

All mutations show a plan and ask for confirmation. Close applications and avoid
concurrent changes while copying. This is a file-level backup, not a filesystem
snapshot; live databases and changing application files may be inconsistent.

## Storage

### VS Code And Codex

Option **4** opens **Create full backup (current)** and **Restore full backup**.
Each action first offers the current OS account, a manual username, or Cancel:

```text
User selection to Backup VS Code / User selection to Restore VS Code
==============
1) CURRENT_USERNAME
m) Manual username
q) Cancel
```

Names and home directories come from the OS account database, not a hardcoded
`/home/USERNAME` or the `USER` environment variable. For the current account,
the configured home/VS Code/Codex roots below remain supported. A different
backup account uses its actual home plus `Apps/vscode` and `.codex`, and must be
readable with your normal permissions. The backup destination still belongs to
the account running ATM. **Restore must run while logged in as the selected
account.** ATM does not use sudo or change file ownership to impersonate it.
There is no All users option in this application-specific picker.

Use a separate terminal: close VS Code and every Codex CLI/desktop instance first.
The helper checks the selected user's Linux processes, rejects sockets/FIFOs/devices, and
rechecks before publishing. It never terminates applications or deletes sockets.
Restricted executable links fall back to process names; an unidentifiable live
process still blocks the operation.
Process detection covers known executable names, not every renamed/wrapped
process; keep applications closed and do not edit files during the operation.

Backup follows `~/Apps/vscode/current` to a real sibling `code_X.Y.Z` directory.
It includes the **whole active installation**, including `code`, `bin`, `data`,
extensions, settings and workspace state. Other installed VS Code versions are
not included. Missing/broken/escaping `current` links or missing portable `data`
abort instead of guessing a version.

The complete `CODEX_HOME` directory (default `~/.codex`) is also copied, including
sessions, indices, SQLite databases and sidecars, configuration, plugins and
credentials. If it is absent, a prominent warning and the manifest explicitly
identify a VS Code-only backup; restoring that backup leaves existing Codex data
untouched. **Credentials and private chats are included. This is unencrypted.**
Protect the destination and review trust before restoring executable code/config.

The existing destination picker offers `~/Apps/Backups`, mounted devices and a
manual path. Source/destination overlap, symlinked roots, unavailable devices and
insufficient space are refused. Private staging and SHA-256 inventories detect
copy/content failures before publication. Only ordinary files, directories and
symlinks are supported; symlinks are preserved without copying their targets.
Backup file bytes are preserved; ownership follows the restoring user and privileged
mode bits are stripped. ACLs, xattrs, OS keyrings, external project files and
system packages are not part of this application backup. Use a filesystem that
supports Linux file modes and symlinks.

The result is an **uncompressed snapshot folder**, separate from atool home
snapshots and Apps TAR archives:

```text
~/Apps/Backups/atm-vscode-DATE-ID/
  atm-vscode-backup.json
  .gitignore
  vscode/                 full contents of the selected code_X.Y.Z
  codex/                  full CODEX_HOME, if present
```

For restore, select that complete folder in option 4, not its `vscode/data`
subdirectory and not the generic option 2. Restoration stages and validates both
trees, then replaces only the backed-up version under the destination VS Code
root and the destination Codex home. It switches `current` to the restored
version using a **relative link**. Other VS Code versions remain untouched.
Existing version/Codex directories and the previous `current` link are retained
beside their targets as `.before-atm-restore-DATE-ID`; the result lists them.
This is replacement, not a merge of chat histories. Ordinary publication errors
trigger rollback. SIGKILL, power loss and concurrent filesystem changes cannot be
made atomic across the two roots; retain the source backup and inspect recovery
paths after an interruption. Failed staging can leave empty parent directories.

**Cross-user Codex path repair is automatic after restore confirmation.** The
source home and Codex location come from `atm-vscode-backup.json`; the target
comes from the selected account and configured paths. Existing schema-1 backups
remain supported. No source username needs to be typed or built into the code.

Before replacing the destinations, ATM uses the validated repair engine on the
temporary Codex copy. It updates only `threads.rollout_path`, `threads.cwd` and
optional `project_roots.path`. Session references are changed only if the staged
file or its exact `.jsonl.zst` sibling exists, preserving the logical filename.
Project paths are changed only if the rebased destination directory exists.
Missing targets stay unchanged and are counted in the result. No empty session
files or project directories are invented. A missing state database is reported;
ambiguous databases, unfamiliar schemas or SQL failures stop publication.

Before changing SQL metadata, a private SQLite snapshot (including committed WAL)
and reversible change records are stored under the restored Codex directory's
`path-repair-backups/DATE-ID/`. The `codex_path_repair` result lists counts, missing
project directories and the recovery path. Conversation content, IDs, auth,
configuration, JSONL/Zstandard files, session indices and `thread_history_*.sqlite`
are **not rewritten**. The original full backup stays untouched. This does not
merge histories or guarantee authentication/extension compatibility on a new host.

Automatic repair requires source and destination Codex directories inside their
respective homes. Custom external SQLite locations are not migrated. Use
`--preserve-codex-paths` for an explicit file-preserving restore without metadata
repair, or for a layout that requires separate investigation. No automatic
fallback hides a repair failure. A no-write dry-run validates files, paths and
capacity, but defers SQLite schema/repair validation to staging after consent.

The [Codex path repair CLI](../../scripts/CODEX-PATH-REPAIR.md) remains available
for metadata-only undo and explicit project mappings when layouts differ beyond
the account name. Its engine ships inside the plugin as `codex_paths.py`, so
independently downloaded plugins do not depend on a checkout's `scripts` folder.

Restore refuses OS/CPU architecture mismatches. Matching them does not guarantee
compatible host libraries. It does not launch VS Code/Codex, install dependencies,
rewrite the VS Code plugin manifest, or create global CLI/desktop launchers.
For the first test, open `~/Apps/vscode/current/bin/code` directly. Customize the
roots below when your ATM installation or CODEX_HOME uses another location.

```bash
# Preview or create on the source computer, after closing the applications:
atm --dry-run install backup_restore --action backup-vscode
atm install backup_restore --action backup-vscode

# On the destination computer, use the complete snapshot folder:
atm --dry-run install backup_restore --action restore-vscode --source /mnt/backup/atm-vscode-DATE-ID
atm install backup_restore --action restore-vscode --source /mnt/backup/atm-vscode-DATE-ID

# Explicit account (the interactive menu provides the same choice):
atm install backup_restore --action backup-vscode --user "$(id -un)"

# Optional: restore files without automatically adapting Codex metadata:
atm install backup_restore --action restore-vscode --source /mnt/backup/atm-vscode-DATE-ID --preserve-codex-paths
```

All actions still require confirmation, except no-write dry-run. Do not overwrite
or merge an existing destination `.codex` manually: use the retained recovery
directory to preserve conversations already created on the destination computer.

### ATM / Apps Archive

Option **3** backs up the current user's entire `~/Apps` directory, including
hidden files and existing `Apps/Backups` contents. It first measures logical file
sizes (including sparse-file sizes), then lists mounted devices using the same
Linux device discovery below. Select a device or an **existing** manual directory
outside `~/Apps`. Enter defaults to Cancel. `~/Apps/Backups` is not offered for
this action, and destinations inside the source or through symlinks are refused.
The source follows `ATM_BACKUP_RESTORE_HOME/Apps`, not the checkout location.

The initial **preflight** checks `tar`/`gzip`, source access and unsupported special
files while calculating size. It collects blockers rather than stopping at the
first socket; up to 50 details are displayed, with the total issue count. A VS Code
socket under `Apps/vscode/.../data/user-data` is labelled with a VS Code hint.
Close the application normally, then choose `r) Recheck`; Enter/`q` cancels.
No devices are offered and no archive is created until preflight passes. CLI and
dry-run failures report the same blockers without a retry prompt; rerun after fixing.
Preflight runs again before actual compression, after confirmation.

Application names are inferred from directory names, not a process inventory.
Sockets can be stale; ATM neither deletes them nor terminates applications. Review
remaining blockers rather than bypassing them. Access checks are advisory and
concurrent changes can still cause runtime errors; a clean preflight does not prove
all applications are closed. Existing space and device checks remain in place.

Before confirmation, the plan shows source size, required space, and available
space in bytes/GiB. Required space includes TAR padding/headers, 1% allowance and
a 16 MiB reserve. No compression savings are assumed. Insufficient space aborts
before creating output. Space and mount identity are checked again before writing;
mount identity is also checked before publishing. Changing files or a disk filling
during compression may still cause failure; this is not a reservation or snapshot.

GNU `tar` and `gzip` stream directly into a private destination directory:

```text
DESTINATION/atm-apps-YYYY-MM-DD_HHMMSS-ID/Apps.tar.gz
```

No intermediate copy of Apps is made. A `.part` file is renamed only after tar
succeeds; ordinary failures clean up the partial output. Disconnects or forced
termination can leave a partial directory to review after reconnecting. Nothing
is automatically mounted, formatted, deleted from the source, or run with sudo.
Symlinks are archived without following targets; hard-linked files are stored as
independent contents. Special files (sockets, FIFOs, devices) block preflight:
close the associated applications first. Close all applications and stop other
backup operations to avoid inconsistent live data. Archives are unencrypted,
with directory/file permissions 0700/0600 where the destination supports them.
ACLs/xattrs and a complete operating-system image are not included.

This is a **separate TAR archive**, not an atool snapshot. The existing Restore,
List and Verify actions do not consume it. Extract into a new, empty directory
for inspection, never directly over a running ATM installation:

```bash
mkdir -m 700 "$HOME/Restored-Apps"
tar -xzf /media/USER/DEVICE/atm-apps-DATE-ID/Apps.tar.gz -C "$HOME/Restored-Apps"
```

### Existing Home Snapshots

The default is **`~/Apps/Backups`** (`$ATM_APPS_DIR/Backups`), independent of
the ATM checkout. Choose `0` or press Enter in the destination picker to use
it; an existing `ATM_BACKUP_RESTORE_DIR` override is preserved. Existing
snapshots are not moved or deleted and remain valid restore sources.

Connected mounted devices directly under `/media/$USER/<DEVICE>` appear as
numbered destinations, including their source, filesystem, and free GiB.
Discovery reads Linux `/proc/self/mountinfo`, correctly decoding spaces, rather
than assuming every directory is a connected drive. Read-only devices are
marked and cannot be selected. Symlinks, unmounted directories, control-character
paths, and ambiguous stacked mounts are not offered. `m` accepts a manual
absolute destination; `q` cancels. Devices are neither mounted nor formatted.

For media destinations, the helper checks mount presence/identity before work,
between users, and before publication. Missing/replaced/read-only devices fail
instead of intentionally falling back to local storage. Do not unmount/unplug
devices while copying; checks cannot eliminate every concurrent-unmount race.
If a device disappears mid-copy, its private `.pending-*` directory may remain
for manual review when reconnected; no successful snapshot is published.
Manual paths outside the configured media root require the operator to verify
any expected mount. Listing uses the configured destination (or CLI override).

```text
DESTINATION/atool-backups/HOST/YYYY-MM-DD_HHMMSS-ID/
  atool-backup.json
  users/USERNAME/...
  logs/summary.txt
```

One operation publishes one snapshot for all selected users, only after every
copy succeeds. Single-user snapshots retain ATM format 1; multi-user snapshots
use format 2 with separate SHA-256 inventories. Readers accept both plus legacy
atool schema 1.0. The repository writes an owned `atool-backups/.gitignore`
containing `*` to keep new private snapshots out of accidental Git staging.
It refuses an incompatible/symlinked ignore file instead of overwriting it.
This does not untrack previously committed files or replace storage encryption.

Snapshots are independent directory copies, not compressed archives or hardlink
snapshots. The chosen destination subtree is always excluded, including for Full
backups, to prevent recursive copies. Safe exclusions apply to every matching
basename or relative path. Main folder names use the English names above;
use Custom for localized XDG folder names.

Snapshot roots are private (`0700`); metadata is `0600`. Regular file modes and
timestamps are copied. Setuid/setgid/sticky bits are stripped. Ownership, ACLs,
hardlink relationships, filesystem flags, and portable xattr preservation are not
guaranteed. Symlinks are copied as links and never traversed; their targets are
not backed up and links may point outside the restored directory. Sockets, FIFOs,
and devices are skipped during backup and listed in its metadata/result. Other
copy failures abort publication rather than report a successful snapshot.

**Backups are not encrypted.** They can contain keys, passwords, cookies,
history, and other sensitive information. Protect the storage medium.
SHA-256 detects accidental content changes, not an attacker who can also replace
metadata. A failed copy may leave newly created empty repository parents, but
no successful snapshot; cancellation and dry-run create no backup/restore artifacts.
Outside dry-run, ATM's normal startup may initialize its own configuration/logs.
Metadata is limited to 64 MiB; oversized inventories abort publication. Split
very large homes into several Custom backups if necessary.

## Restore

Restore accepts a successful, non-dry-run `atool-backup.json` schema 1.0 backup
root with real `users/USERNAME` directories. Select one user or All users;
CLI multi-user sources require `--user` or `--all-users`. Legacy
snapshots have no stored hashes: validation checks metadata/tree structure but
cannot prove that content is unchanged. Partial, failed, or malformed backups
are refused. No metadata or configuration is shell-sourced.

Choose a **separate destination**, for example `~/Restored/home`. Direct restore
over a discovered live user home, system directories, ATM's checkout, overlapping
backup paths, or symlinked destination components is blocked. Review restored
files before moving them back into active use, especially scripts/configuration.

For an existing destination, ATM stages a full merged copy beside it: matching
files are replaced, unrelated files remain. After validation, it renames the old
directory to `TARGET.before-atm-restore-TIMESTAMP-ID` and publishes the staged
copy. This recovery copy is retained, never automatically deleted. Rename
failures trigger rollback; if rollback also fails, its location is reported.
Original backup files are not modified. Allow disk space for both the staging
copy and retained original. Restore refuses special files in either tree.

## CLI

The `install` callback opens this built-in utility; it does not install software.
Explicit actions are also available (Backup and Restore still ask for confirmation):

```bash
atm install backup_restore --action backup --type safe
atm install backup_restore --action backup-apps --destination "/media/$USER/USB Disk"
atm install backup_restore --action backup --user alice --type safe
atm install backup_restore --action backup --all-users --type safe
atm install backup_restore --action backup --type custom --path Documents --path .zshrc
atm install backup_restore --action backup --type full --destination /mnt/backup
atm install backup_restore --action list
atm install backup_restore --action verify --source /mnt/backup/atool-backups/HOST/ID
atm install backup_restore --action restore --source /mnt/backup/atool-backups/HOST/ID --target "$HOME/Restored/home"
atm install backup_restore --action restore --all-users --source /mnt/backup/atool-backups/HOST/ID --target "$HOME/Restored/users"
atm --dry-run install backup_restore --action backup --type safe
```

Use `--user USERNAME` or `--all-users` when restoring/verifying a multi-user
snapshot. They are mutually exclusive. On backup, `--user` now selects that
discovered user's actual home, not a label for the caller's home. With neither
flag, CLI backup still defaults to the caller's configured home.
Paths with spaces must be quoted. Dry-run validates and prints plans without
creating directories, temporary files, logs, manifests, or backups. Read-only
List/Verify remain read-only. Remove/uninstall/version-switch actions do not
delete backups; this utility ships with ATM and has no external install state.

Environment/config overrides:

| Variable | Default |
| --- | --- |
| `ATM_BACKUP_RESTORE_HOME` | `$HOME` |
| `ATM_BACKUP_RESTORE_DIR` | `$ATM_APPS_DIR/Backups` (normally `~/Apps/Backups`) |
| `ATM_BACKUP_RESTORE_EXCLUDES` | Plugin-local `excludes.txt` |
| `ATM_BACKUP_RESTORE_HOME_BASE` | `/home` |
| `ATM_BACKUP_RESTORE_MEDIA_ROOT` | `/media/$USER` |
| `ATM_BACKUP_RESTORE_MOUNTINFO` | `/proc/self/mountinfo` (fixture override for tests) |
| `ATM_BACKUP_RESTORE_VSCODE_ROOT` | `$ATM_APPS_DIR/vscode` (source and restore root; detects `current` for backup) |
| `ATM_BACKUP_RESTORE_CODEX_HOME` | `$CODEX_HOME`, or `$ATM_BACKUP_RESTORE_HOME/.codex` when unset |

Use the normal account. No automatic privileged access to other users is offered.

## Scope And Origin

Adapted from the supplied **atool 1.0.0 hotfix7**, by Atomy Cloud, whose source
declares `GPL-3.0-only`. Archive SHA-256:

```text
33e54de51b69afb7ac38214280fbb90769fe91131d6e0c0bfc0842f8af6c482f
```

The ZIP was inspected, not executed or installed. This plugin is an independent
implementation of its local file workflows and schema, not a bundled copy of
the GPL Bash program. Newly written files follow ATM's root MIT license;
the original archive remains GPL-3.0-only and is not redistributed here.

Still not ported: privileged root access, remote SSH/rclone
transfers, GPG/age/rclone-crypt, retention deletion, snapshot hardlinks, mirror
deletion, original system installer, and original locales. Existing local
atool snapshots can be restored as described above. This is not a complete
replacement for every original atool option. Plugin messages are available in
all 11 supported runtime languages.

## Validation

```bash
bash -n plugins/backup_restore/plugin.sh
bash plugins/backup_restore/tests/test_lifecycle.sh
python3 -B -m unittest discover -s plugins/backup_restore/tests -p 'test_*.py' -v
python3 -B -m unittest discover -s scripts/tests -p 'test_codex_repair_paths.py' -v
```

Tests use disposable directories, never real personal files. Real environment
backup/restore validation remains manual.

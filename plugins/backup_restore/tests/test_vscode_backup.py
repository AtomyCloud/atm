"""Complete editor/Codex snapshots in temporary homes; no real chats or processes."""

import contextlib
import io
import json
import os
from pathlib import Path
import pwd
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vscode_backup as v
import state


class VSCodeBackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="atm-vscode-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "homes/php"
        self.home.mkdir(parents=True)
        self.editor = self.home / "Apps with spaces/vscode"
        self.active = self.editor / "code_1.145.2"
        (self.active / "bin").mkdir(parents=True)
        (self.active / "data/extensions").mkdir(parents=True)
        (self.active / "data/user-data").mkdir()
        (self.active / "code").write_bytes(b"fixture executable")
        (self.active / "code").chmod(0o755)
        (self.active / "bin/code").write_bytes(b"fixture script")
        (self.active / "bin/code").chmod(0o755)
        (self.active / "data/extensions/fixture").write_bytes(b"extension fixture")
        (self.active / "data/user-data/settings.json").write_text('{"fixture":true}')
        (self.editor / "current").symlink_to(self.active.name)
        self.codex = self.home / ".codex"
        (self.codex / "sessions/2026").mkdir(parents=True)
        (self.codex / "sessions/2026/chat.jsonl").write_text(
            json.dumps({"fixture": "text /home/php must stay unchanged"}) + "\n")
        (self.codex / "auth.json").write_text('{"fixture":"not a credential"}')
        (self.codex / "session_index.jsonl").write_text('{"fixture":"index"}\n')
        (self.codex / "state_5.sqlite-wal").write_bytes(b"closed fixture sidecar")
        with sqlite3.connect(self.codex / "state_5.sqlite") as db:
            db.execute("CREATE TABLE threads (cwd TEXT, rollout_path TEXT)")
            db.execute("INSERT INTO threads VALUES (?, ?)",
                       (str(self.home / "project"), str(self.codex / "sessions/2026/chat.jsonl")))
        (self.codex / "external-link").symlink_to("/home/php/external-fixture")
        self.destination = self.home / "Apps with spaces/Backups"
        self.proc = self.root / "proc"
        self.proc.mkdir()
        self.media = self.root / "media"
        self.mountinfo = self.root / "mountinfo"
        self.mountinfo.write_text("")
        self.target_home = self.root / "homes/atomy"
        self.target_home.mkdir()
        self.target_editor = self.target_home / "Apps/vscode"
        self.target_codex = self.target_home / ".codex"

    def backup(self, **kwargs):
        return v.backup(self.home, self.editor, self.codex, self.destination,
                        self.media, self.mountinfo, proc=self.proc, **kwargs)

    def restore(self, source, **kwargs):
        kwargs.setdefault("preserve_codex_paths", True)
        return v.restore(source, self.target_home, self.target_editor, self.target_codex,
                         proc=self.proc, **kwargs)

    def snapshot(self):
        return v.inventory(self.root)

    def test_full_round_trip_preserves_data_sqlite_paths_and_bytes(self):
        before = v.inventory(self.codex)
        backup = Path(self.backup()["backup"])
        self.assertEqual(v.inventory(backup / "codex"), before)
        self.assertEqual(v.inventory(backup / "vscode"), v.inventory(self.active))
        original = v.inventory(backup)
        warning = io.StringIO()
        with contextlib.redirect_stderr(warning):
            result = self.restore(backup)
        self.assertIn(str(self.home), warning.getvalue())
        self.assertEqual(result["recovery"], [])
        self.assertTrue(result["paths_preserved"])
        self.assertEqual(v.inventory(self.target_codex), before)
        self.assertEqual(v.inventory(self.target_editor / self.active.name), v.inventory(self.active))
        self.assertEqual(os.readlink(self.target_editor / "current"), self.active.name)
        self.assertEqual(v.inventory(backup), original)
        self.assertEqual((backup / ".gitignore").read_text(), "*\n")
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)

    def test_only_current_version_is_included_and_absolute_current_supported(self):
        old = self.editor / "code_1.100.0"
        old.mkdir()
        (old / "not-selected").write_text("old version")
        (self.editor / "current").unlink()
        (self.editor / "current").symlink_to(self.active)
        backup = Path(self.backup()["backup"])
        self.assertFalse((backup / "vscode/not-selected").exists())
        self.assertEqual(v.load(backup)[1]["version_dir"], self.active.name)

    def test_missing_invalid_or_escaping_current_refused(self):
        link = self.editor / "current"
        for value in ("missing", "../../../outside", "data"):
            link.unlink()
            link.symlink_to(value)
            with self.assertRaises((ValueError, OSError)):
                self.backup()
        link.unlink()
        link.mkdir()
        with self.assertRaises(ValueError):
            self.backup()
        self.assertFalse(self.destination.exists())

    def test_missing_codex_explicit_and_existing_destination_codex_preserved(self):
        shutil.rmtree(self.codex)
        warning = io.StringIO()
        with contextlib.redirect_stderr(warning):
            backup = Path(self.backup()["backup"])
        self.assertIn("VS Code only", warning.getvalue())
        self.target_codex.mkdir()
        (self.target_codex / "keep").write_text("destination only")
        before = v.inventory(self.target_codex)
        self.restore(backup)
        self.assertEqual(v.inventory(self.target_codex), before)

    def test_backup_and_restore_dry_run_write_nothing(self):
        before = self.snapshot()
        self.assertTrue(self.backup(dry_run=True)["dry_run"])
        self.assertEqual(self.snapshot(), before)
        backup = Path(self.backup()["backup"])
        before = self.snapshot()
        self.assertTrue(self.restore(backup, dry_run=True)["dry_run"])
        self.assertEqual(self.snapshot(), before)

    def test_existing_installation_codex_and_pointer_retained_for_recovery(self):
        backup = Path(self.backup()["backup"])
        old = self.target_editor / "code_1.100.0"
        old.mkdir(parents=True)
        (old / "keep").write_text("other version")
        dest = self.target_editor / self.active.name
        dest.mkdir()
        (dest / "previous").write_text("old active payload")
        (self.target_editor / "current").symlink_to(old.name)
        self.target_codex.mkdir()
        (self.target_codex / "new-chat").write_text("destination history")
        result = self.restore(backup)
        self.assertEqual(len(result["recovery"]), 3)
        paths = [Path(p) for p in result["recovery"]]
        self.assertTrue(any((p / "new-chat").is_file() for p in paths if p.is_dir() and not p.is_symlink()))
        self.assertTrue(any((p / "previous").is_file() for p in paths if p.is_dir() and not p.is_symlink()))
        self.assertEqual((old / "keep").read_text(), "other version")
        self.assertFalse((self.target_codex / "new-chat").exists())

    def test_process_detection_blocks_without_termination(self):
        for name in ("code", "codex", "chatgpt"):
            with self.subTest(name=name):
                process = self.proc / "12345"
                process.mkdir(exist_ok=True)
                exe = process / "exe"
                exe.unlink(missing_ok=True)
                exe.symlink_to("/fixture/" + name)
                with self.assertRaisesRegex(ValueError, "12345"):
                    self.backup()
                self.assertTrue(exe.is_symlink())
        self.assertFalse(self.destination.exists())

    def test_special_files_block_instead_of_skipping(self):
        for parent in (self.active / "data", self.codex):
            special = parent / "blocked.fifo"
            os.mkfifo(special)
            with self.assertRaisesRegex(ValueError, "Special file"):
                self.backup()
            special.unlink()
        self.assertFalse(self.destination.exists())

    def test_overlapping_or_linked_destinations_refused(self):
        for destination in (self.active / "backup", self.codex / "backup", self.home):
            with self.assertRaises(ValueError):
                v.backup(self.home, self.editor, self.codex, destination,
                         self.media, self.mountinfo, proc=self.proc)
        linked = self.root / "linked"
        linked.symlink_to(self.home)
        with self.assertRaises(ValueError):
            v.backup(self.home, self.editor, self.codex, linked / "backup",
                     self.media, self.mountinfo, proc=self.proc)

    def test_insufficient_space_and_device_change_publish_nothing(self):
        with mock.patch.object(v.shutil, "disk_usage", return_value=shutil._ntuple_diskusage(10, 10, 0)):
            with self.assertRaises(ValueError):
                self.backup()
        self.assertFalse(self.destination.exists())
        calls = 0
        def changed(*args):
            nonlocal calls
            calls += 1
            if calls >= 3:
                raise ValueError("fixture disconnected")
            return "1"
        with mock.patch.object(v, "validate_device", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "disconnected"):
                self.backup()
        self.assertEqual(list(self.destination.glob("atm-vscode-*")), [])

    def test_changed_source_aborts_and_removes_partial_backup(self):
        copy = v.copy_entry
        def mutate(source, target, *args):
            copy(source, target, *args)
            if source == self.codex:
                (source / "session_index.jsonl").write_text("changed fixture")
        with mock.patch.object(v, "copy_entry", side_effect=mutate):
            with self.assertRaisesRegex(ValueError, "changed"):
                self.backup()
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_invalid_or_tampered_backup_never_writes_destination(self):
        backup = Path(self.backup()["backup"])
        (backup / "codex/auth.json").write_text("tampered fixture")
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.restore(backup)
        self.assertFalse(self.target_editor.exists())
        self.assertFalse(self.target_codex.exists())

    def test_invalid_version_metadata_cannot_escape_targets(self):
        backup = Path(self.backup()["backup"])
        metadata = backup / v.MANIFEST
        obj = json.loads(metadata.read_text())
        obj["version_dir"] = "../../escape"
        metadata.write_text(json.dumps(obj))
        with self.assertRaises(ValueError):
            self.restore(backup)
        self.assertFalse(self.target_editor.exists())

    def test_platform_mismatch_and_linked_payload_refused(self):
        backup = Path(self.backup()["backup"])
        with mock.patch.object(v.platform, "machine", return_value="different-architecture"):
            with self.assertRaisesRegex(ValueError, "architecture"):
                self.restore(backup)
        shutil.rmtree(backup / "codex")
        (backup / "codex").symlink_to(self.codex)
        with self.assertRaises(ValueError):
            self.restore(backup)
        self.assertFalse(self.target_editor.exists())

    def test_restore_refuses_home_current_directory_and_linked_codex(self):
        backup = Path(self.backup()["backup"])
        with self.assertRaises(ValueError):
            v.restore(backup, self.target_home, self.target_editor, self.target_home, proc=self.proc)
        self.target_editor.mkdir(parents=True)
        (self.target_editor / "current").mkdir()
        with self.assertRaises(ValueError):
            self.restore(backup)
        (self.target_editor / "current").rmdir()
        self.target_codex.symlink_to(self.codex)
        with self.assertRaises(ValueError):
            self.restore(backup)

    def test_publish_failure_rolls_back_all_previous_targets(self):
        backup = Path(self.backup()["backup"])
        self.target_codex.mkdir()
        (self.target_codex / "old").write_text("old history")
        self.target_editor.mkdir(parents=True)
        (self.target_editor / "current").symlink_to("code_1.0.0")
        old = v.inventory(self.target_home)
        rename = Path.rename
        def fail_current(path, target):
            if path.name == "current" and path.parent.name.startswith(".atm-vscode-link-"):
                raise OSError("fixture publish failure")
            return rename(path, target)
        with mock.patch.object(Path, "rename", fail_current):
            with self.assertRaisesRegex(OSError, "publish failure"):
                self.restore(backup)
        self.assertEqual(v.inventory(self.target_home), old)

    def test_cli_routes_with_isolated_process_probe_and_no_write_dry_run(self):
        backup = Path(self.backup()["backup"])
        for action in ("backup-vscode", "restore-vscode"):
            args = ["state.py", action, "--home", str(self.home), "--vscode-root", str(self.editor),
                    "--codex-home", str(self.codex), "--destination", str(self.destination),
                    "--media-root", str(self.media), "--mountinfo", str(self.mountinfo), "--dry-run"]
            if action == "restore-vscode":
                args += ["--source", str(backup)]
            output = io.StringIO()
            before = self.snapshot()
            old_mask = os.umask(0o077)
            try:
                with mock.patch.object(sys, "argv", args), mock.patch.object(v, "idle"), contextlib.redirect_stdout(output):
                    self.assertEqual(state.main(), 0)
            finally:
                os.umask(old_mask)
            self.assertTrue(json.loads(output.getvalue())["dry_run"])
            self.assertEqual(self.snapshot(), before)

    def test_restore_rechecks_processes_and_target_changes_before_publication(self):
        backup = Path(self.backup()["backup"])
        self.target_codex.mkdir()
        marker = self.target_codex / "existing"
        marker.write_text("before")
        for failure in ("process", "target"):
            with self.subTest(failure=failure):
                calls = 0
                def change(proc):
                    nonlocal calls
                    calls += 1
                    if calls == 2:
                        if failure == "process":
                            raise ValueError("fixture app restarted")
                        marker.write_text("changed during staging")
                with mock.patch.object(v, "idle", side_effect=change):
                    with self.assertRaises(ValueError):
                        self.restore(backup)
                self.assertTrue(marker.exists())
                self.assertFalse((self.target_editor / "current").exists())
                self.assertEqual(list(self.target_home.rglob("*.before-atm-restore-*")), [])

    def valid_state(self, wal=False):
        for name in ("state_5.sqlite", "state_5.sqlite-wal", "state_5.sqlite-shm"):
            (self.codex / name).unlink(missing_ok=True)
        (self.target_home / "project").mkdir()
        (self.codex / "sessions/2026/compressed.jsonl.zst").write_bytes(b"opaque compressed fixture")
        (self.codex / "archived_sessions").mkdir()
        (self.codex / "archived_sessions/archived.jsonl").write_text("opaque archived fixture")
        history = self.codex / "thread_history_1.sqlite"
        with sqlite3.connect(history) as db:
            db.execute("CREATE TABLE thread_items (content TEXT)")
            db.execute("INSERT INTO thread_items VALUES ('unchanged conversation content')")
        db = sqlite3.connect(self.codex / "state_5.sqlite")
        if wal:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA wal_autocheckpoint=0")
            self.addCleanup(db.close)
        db.execute("CREATE TABLE threads (id TEXT PRIMARY KEY, cwd TEXT, rollout_path TEXT, title TEXT)")
        db.execute("CREATE TABLE project_roots (project_id TEXT, position INTEGER, path TEXT, "
                   "PRIMARY KEY (project_id,position))")
        for name, folder in (("chat", "sessions/2026"), ("compressed", "sessions/2026"),
                             ("missing", "sessions/2026"), ("archived", "archived_sessions")):
            db.execute("INSERT INTO threads VALUES (?,?,?,?)",
                       (name, str(self.home / ("missing-project" if name == "missing" else "project")),
                        str(self.codex / folder / (name + ".jsonl")), "private fixture"))
        db.execute("INSERT INTO project_roots VALUES ('project',0,?)", (str(self.home / "project"),))
        db.commit()
        if not wal:
            db.close()

    def test_auto_repair_plain_compressed_archived_and_recovery(self):
        self.valid_state()
        source_before = v.inventory(self.codex)
        backup = Path(self.backup()["backup"])
        before = v.inventory(backup)
        result = self.restore(backup, preserve_codex_paths=False)
        self.assertFalse(result["paths_preserved"])
        repair = result["codex_path_repair"]
        self.assertEqual(repair["counts"]["threads.rollout_path.repairable"], 3)
        self.assertEqual(repair["counts"]["threads.rollout_path.compressed_target"], 1)
        self.assertEqual(repair["counts"]["threads.rollout_path.missing_target"], 1)
        self.assertEqual(repair["missing_project_directories"], [str(self.target_home / "missing-project")])
        with v.codex_paths.closing(v.codex_paths.connect(self.target_codex / "state_5.sqlite")) as db:
            row = db.execute("SELECT cwd,rollout_path,title FROM threads WHERE id='compressed'").fetchone()
            self.assertEqual(row, (str(self.target_home / "project"),
                                  str(self.target_codex / "sessions/2026/compressed.jsonl"), "private fixture"))
            unchanged = db.execute("SELECT rollout_path FROM threads WHERE id='missing'").fetchone()[0]
            self.assertEqual(unchanged, str(self.codex / "sessions/2026/missing.jsonl"))
            recovery = Path(repair["recovery"])
            undo = v.codex_paths.undo_plan(db, recovery, self.target_codex / "state_5.sqlite",
                                           self.target_home, self.target_codex)
            self.assertEqual(len(undo["changes"]), 7)
        for name in ("auth.json", "session_index.jsonl", "thread_history_1.sqlite",
                     "sessions/2026/chat.jsonl", "sessions/2026/compressed.jsonl.zst"):
            self.assertEqual((self.codex / name).read_bytes(), (self.target_codex / name).read_bytes())
        self.assertEqual(v.inventory(backup), before)
        self.assertEqual(v.inventory(self.codex), source_before)
        self.assertEqual(recovery.stat().st_mode & 0o777, 0o700)
        self.assertEqual((recovery / "before.sqlite").stat().st_mode & 0o777, 0o600)

    def test_auto_repair_includes_committed_wal_without_modifying_snapshot(self):
        self.valid_state(wal=True)
        backup = Path(self.backup()["backup"])
        before = v.inventory(backup)
        result = self.restore(backup, preserve_codex_paths=False)
        self.assertEqual(result["codex_path_repair"]["counts"]["threads.rows"], 4)
        recovery = Path(result["codex_path_repair"]["recovery"]) / "before.sqlite"
        with sqlite3.connect(recovery) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM threads").fetchone()[0], 4)
        self.assertEqual(v.inventory(backup), before)

    def test_auto_dry_run_does_not_open_sqlite_or_write_even_with_wal(self):
        self.valid_state(wal=True)
        backup = Path(self.backup()["backup"])
        before = self.snapshot()
        with mock.patch.object(sqlite3, "connect", side_effect=AssertionError("dry-run opened SQLite")):
            result = self.restore(backup, preserve_codex_paths=False, dry_run=True)
        self.assertEqual(result["codex_path_repair"], "staged")
        self.assertEqual(self.snapshot(), before)

    def test_auto_repair_failure_keeps_destination_and_source(self):
        backup = Path(self.backup()["backup"])
        self.target_codex.mkdir()
        (self.target_codex / "existing").write_text("keep current data")
        self.target_editor.mkdir(parents=True)
        (self.target_editor / "current").symlink_to("code_1.0.0")
        before = v.inventory(self.target_home)
        original = v.inventory(backup)
        with self.assertRaisesRegex(ValueError, "repair failed before replacement"):
            self.restore(backup, preserve_codex_paths=False)
        self.assertEqual(v.inventory(self.target_home), before)
        self.assertEqual(v.inventory(backup), original)

    def test_auto_repair_sql_failure_and_publish_failure_roll_back(self):
        self.valid_state()
        backup = Path(self.backup()["backup"])
        self.target_codex.mkdir()
        (self.target_codex / "existing").write_text("keep current data")
        self.target_editor.mkdir(parents=True)
        before = v.inventory(self.target_home)
        with mock.patch.object(v.codex_paths, "write_changes", side_effect=sqlite3.OperationalError("fixture SQL")):
            with self.assertRaisesRegex(ValueError, "fixture SQL"):
                self.restore(backup, preserve_codex_paths=False)
        self.assertEqual(v.inventory(self.target_home), before)
        rename = Path.rename
        def fail_link(path, target):
            if path.name == "current" and path.parent.name.startswith(".atm-vscode-link-"):
                raise OSError("fixture rename")
            return rename(path, target)
        with mock.patch.object(Path, "rename", fail_link):
            with self.assertRaisesRegex(OSError, "fixture rename"):
                self.restore(backup, preserve_codex_paths=False)
        self.assertEqual(v.inventory(self.target_home), before)

    def test_auto_repair_missing_state_and_ambiguous_state(self):
        self.valid_state()
        shutil.copyfile(self.codex / "state_5.sqlite", self.codex / "state_6.sqlite")
        backup = Path(self.backup()["backup"])
        with self.assertRaisesRegex(ValueError, "one state database"):
            self.restore(backup, preserve_codex_paths=False)
        self.assertFalse(self.target_codex.exists())
        (self.codex / "state_5.sqlite").unlink()
        (self.codex / "state_6.sqlite").unlink()
        backup = Path(self.backup()["backup"])
        result = self.restore(backup, preserve_codex_paths=False)
        self.assertEqual(result["codex_path_repair"]["status"], "no-state-database")

    def test_same_account_custom_codex_home_remapped(self):
        self.valid_state()
        backup = Path(self.backup()["backup"])
        result = v.restore(backup, self.home, self.home / "Other/vscode", self.home / "Other/codex", proc=self.proc)
        self.assertEqual(result["codex_path_repair"]["counts"]["threads.rollout_path.repairable"], 3)

    def test_same_home_same_codex_does_not_repair(self):
        backup = Path(self.backup()["backup"])
        before = v.inventory(self.codex)
        with mock.patch.object(v, "repair_staged_codex", side_effect=AssertionError("unnecessary repair")):
            result = v.restore(backup, self.home, self.editor, self.codex, proc=self.proc)
        self.assertEqual(result["codex_path_repair"], "disabled")
        self.assertEqual(v.inventory(self.codex), before)

    def test_outside_home_repair_requires_explicit_preserve_mode(self):
        self.valid_state()
        backup = Path(self.backup()["backup"])
        outside = self.root / "external/codex"
        with self.assertRaises(ValueError):
            v.restore(backup, self.target_home, self.target_editor, outside, proc=self.proc)
        self.assertFalse(outside.exists())
        v.restore(backup, self.target_home, self.target_editor, outside, proc=self.proc, preserve_codex_paths=True)
        self.assertEqual(v.inventory(outside), v.inventory(backup / "codex"))

    def test_process_fallback_and_unknown_process_remain_guarded(self):
        process = self.proc / "12345"
        process.mkdir()
        (process / "comm").write_text("ssh-agent\n")
        self.backup(dry_run=True)
        (process / "comm").write_text("code\n")
        with self.assertRaisesRegex(ValueError, "12345"):
            self.backup(dry_run=True)
        (process / "comm").unlink()
        with self.assertRaisesRegex(ValueError, "processes"):
            self.backup(dry_run=True)

    def test_account_default_manual_and_foreign_restore_protection(self):
        current = pwd.getpwuid(os.getuid())
        with mock.patch.dict(os.environ, {"USER": "not-the-real-account"}):
            entry, home = v.account(home=self.home)
        self.assertEqual((entry.pw_name, home), (current.pw_name, self.home))
        self.assertEqual(v.account(current.pw_name, self.home)[1], self.home)
        other = pwd.struct_passwd(("other", "x", os.getuid() + 1, os.getgid(), "", str(self.target_home), "/bin/bash"))
        with mock.patch.object(v.pwd, "getpwnam", return_value=other):
            with self.assertRaisesRegex(ValueError, "logged in as other"):
                v.account("other", self.home, restoring=True)
            with self.assertRaises(ValueError):
                v.account("other", self.home)  # Home owner does not match this account.
        with mock.patch.object(v.pwd, "getpwnam", side_effect=KeyError):
            with self.assertRaises(ValueError):
                v.account("absent", self.home)
        for name in ("../escape", "bad\nname", "/home/name"):
            with self.assertRaises(ValueError):
                v.account(name, self.home)
        with mock.patch.dict(os.environ, {"SUDO_USER": "other"}):
            with self.assertRaisesRegex(ValueError, "sudo"):
                v.account(home=self.home)

    def test_cli_user_lookup_and_manual_user_default_repair(self):
        self.valid_state()
        backup = Path(self.backup()["backup"])
        current = pwd.getpwuid(os.getuid()).pw_name
        args = ["state.py", "vscode-user", "--user", current, "--home", str(self.home)]
        output = io.StringIO()
        with mock.patch.object(sys, "argv", args), contextlib.redirect_stdout(output):
            self.assertEqual(state.main(), 0)
        self.assertEqual(output.getvalue(), f"{current}\t{self.home}\n")
        args = ["state.py", "restore-vscode", "--user", current, "--home", str(self.target_home),
                "--vscode-root", str(self.target_editor), "--codex-home", str(self.target_codex),
                "--source", str(backup)]
        output = io.StringIO()
        with mock.patch.object(sys, "argv", args), mock.patch.object(v, "idle"), contextlib.redirect_stdout(output):
            self.assertEqual(state.main(), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["user"], current)
        self.assertEqual(result["codex_path_repair"]["status"], "repaired")

    def test_cli_other_account_uses_its_home_not_callers_configuration(self):
        other = pwd.struct_passwd(("other", "x", os.getuid() + 1, os.getgid(), "", str(self.target_home), "/bin/bash"))
        args = ["state.py", "backup-vscode", "--user", "other", "--home", str(self.home),
                "--vscode-root", str(self.editor), "--codex-home", str(self.codex), "--dry-run"]
        with mock.patch.object(sys, "argv", args), mock.patch.object(v, "account", return_value=(other, self.target_home)), \
                mock.patch.object(v, "backup", return_value={}) as backup, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(state.main(), 0)
        self.assertEqual(backup.call_args.args[:3],
                         (self.target_home, self.target_home / "Apps/vscode", self.target_home / ".codex"))

    def test_repair_space_reserve_included_before_creating_files(self):
        self.valid_state()
        backup = Path(self.backup()["backup"])
        required = []
        def capacity(path, size):
            required.append(size)
            return size + 1000000
        with mock.patch.object(v, "free_space", side_effect=capacity):
            self.restore(backup, preserve_codex_paths=True, dry_run=True)
            old = sum(required)
            required.clear()
            self.restore(backup, preserve_codex_paths=False, dry_run=True)
            self.assertGreaterEqual(sum(required) - old, 16 * 1024 * 1024)
        self.assertFalse(self.target_editor.exists())
        self.assertFalse(self.target_codex.exists())


if __name__ == "__main__":
    unittest.main()

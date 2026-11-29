"""Complete editor/Codex snapshots in temporary homes; no real chats or processes."""

import contextlib
import io
import json
import os
from pathlib import Path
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


if __name__ == "__main__":
    unittest.main()

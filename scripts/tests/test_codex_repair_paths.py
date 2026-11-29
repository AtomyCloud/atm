"""The manual repair touches synthetic SQLite metadata, never a real Codex home."""

from contextlib import closing, redirect_stdout, redirect_stderr
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[2] / "plugins/backup_restore/codex_paths.py"
SPEC = importlib.util.spec_from_file_location("codex_repair_paths", SCRIPT)
repair = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(repair)


class CodexRepairTests(unittest.TestCase):
    def test_manual_entry_points_share_help_without_runtime_dependencies(self):
        wrapper = SCRIPT.parents[2] / "scripts/codex_repair_paths.py"
        outputs = []
        for entry in (SCRIPT, wrapper):
            result = subprocess.run([sys.executable, "-B", str(entry), "--help"],
                                    cwd="/tmp", capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--old-home", result.stdout)
            self.assertIn("--undo", result.stdout)
            outputs.append(" ".join(result.stdout.replace(entry.name, "ENTRY").split()))
        self.assertEqual(outputs[0], outputs[1])

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="atm-codex-repair-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.old = self.root / "home/php"
        self.home = self.root / "home/atomy"
        self.codex = self.home / ".codex"
        self.sessions = self.codex / "sessions/2026"
        self.sessions.mkdir(parents=True)
        (self.home / "projects/demo").mkdir(parents=True)
        for name in ("one", "two"):
            (self.sessions / f"{name}.jsonl").write_text('{"message":"/home/php must stay intact"}\n')
        (self.codex / "config.toml").write_text('fixture_path = "/home/php"\n')
        (self.codex / "auth.json").write_text('{"fixture":"not a credential"}')
        self.path = self.codex / "state_5.sqlite"
        with sqlite3.connect(self.path) as db:
            db.executescript('''
                CREATE TABLE threads (id TEXT PRIMARY KEY, rollout_path TEXT NOT NULL,
                    cwd TEXT NOT NULL, title TEXT, first_user_message TEXT, updated_at INTEGER);
                CREATE TABLE project_roots (project_id TEXT, position INTEGER, path TEXT,
                    PRIMARY KEY(project_id, position));
                CREATE TABLE unrelated (value TEXT);
                INSERT INTO unrelated VALUES ('/home/php is not a path field');
            ''')
            for name, session, cwd in (("a", "one", "demo"), ("b", "missing", "missing"), ("c", "two", "demo")):
                db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?)",
                           (name, str(self.old / f".codex/sessions/2026/{session}.jsonl"),
                            str(self.old / f"projects/{cwd}"), "title /home/php", "text /home/php", 42))
            db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?)",
                       ("d", str(self.old) + "-other/.codex/sessions/no.jsonl", str(self.old) + "-other/project",
                        "unrelated home", "message", 17))
            db.execute("INSERT INTO project_roots VALUES (?,?,?)", ("project", 0, str(self.old / "projects/demo")))
        self.proc = self.root / "proc"
        self.proc.mkdir()

    def planner(self, db):
        return repair.repair_plan(db, self.old, self.home, self.old / ".codex", self.codex)

    def preview(self):
        with closing(repair.connect(self.path)) as db:
            return self.planner(db)

    def apply(self, plan=None, planner=None, **kwargs):
        with redirect_stdout(io.StringIO()):
            return repair.apply(self.path, self.home, self.codex, plan or self.preview(),
                                planner or self.planner, check_idle=lambda: repair.idle(self.proc), **kwargs)

    def dump(self, path=None):
        with closing(repair.connect(path or self.path)) as db:
            return list(db.iterdump())

    def payload(self):
        return {str(p.relative_to(self.codex)): p.read_bytes() for p in self.codex.rglob("*")
                if p.is_file() and (p.suffix == ".jsonl" or p.name in ("auth.json", "config.toml"))}

    def test_preview_no_writes_and_counts_missing_not_invented(self):
        before = {p: repair.digest(p) for p in self.codex.rglob("*") if p.is_file()}
        plan = self.preview()
        self.assertEqual(len(plan["changes"]), 5)
        self.assertEqual(plan["counts"]["threads.rollout_path.repairable"], 2)
        self.assertEqual(plan["counts"]["threads.rollout_path.missing_target"], 1)
        self.assertEqual(plan["counts"]["threads.cwd.missing_target"], 1)
        self.assertEqual(before, {p: repair.digest(p) for p in self.codex.rglob("*") if p.is_file()})
        self.assertFalse((self.codex / "path-repair-backups").exists())

    def test_compressed_rollout_preview_and_reversible_apply_preserve_payloads(self):
        plain = self.sessions / "one.jsonl"
        compressed = plain.with_name(plain.name + ".zst")
        plain.unlink()
        compressed.write_bytes(b"fixture compressed payload, never decoded by repair")
        history = self.codex / "thread_history_1.sqlite"
        with sqlite3.connect(history) as db:
            db.execute("CREATE TABLE thread_items (thread_id TEXT, item_json TEXT)")
            db.execute("INSERT INTO thread_items VALUES (?,?)", ("a", '{"text":"/home/php"}'))
        hashes = {p: repair.digest(p) for p in (compressed, history)}
        before = self.dump()
        plan = self.preview()
        self.assertEqual(self.dump(), before)
        self.assertEqual(plan["counts"]["threads.rollout_path.compressed_target"], 1)
        change = next(c for c in plan["changes"] if c["key"] == ["a"] and c["column"] == "rollout_path")
        self.assertEqual(change["after"], str(plain))
        folder = self.apply(plan)
        self.assertEqual(self.preview()["changes"], [])
        planner = lambda db: repair.undo_plan(db, folder, self.path, self.home, self.codex)
        with closing(repair.connect(self.path)) as db:
            undo = planner(db)
        self.apply(undo, planner)
        self.assertEqual(self.dump(), before)
        self.assertEqual(hashes, {p: repair.digest(p) for p in hashes})
        self.assertFalse(plain.exists())

    def test_compressed_rollout_refuses_symlinks_and_linked_parents(self):
        plain = self.sessions / "one.jsonl"
        compressed = plain.with_name(plain.name + ".zst")
        plain.unlink()
        for destination in (self.sessions / "two.jsonl", self.sessions / "absent"):
            compressed.symlink_to(destination)
            with self.assertRaisesRegex(ValueError, "Linked"):
                self.preview()
            compressed.unlink()
        linked = self.codex / "sessions/linked"
        linked.symlink_to(self.sessions, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Linked"):
            repair.rollout_file(linked / "missing.jsonl")

    def test_compressed_rollout_requires_regular_file_and_exact_suffix(self):
        plain = self.sessions / "missing.jsonl"
        for suffix in (".gz", ".zst.tmp", ".zst.zst"):
            other = plain.with_name(plain.name + suffix)
            other.write_bytes(b"unrecognized fixture")
            self.assertIsNone(repair.rollout_file(plain))
            other.unlink()
        compressed = plain.with_name(plain.name + ".zst")
        compressed.mkdir()
        self.assertIsNone(repair.rollout_file(plain))
        compressed.rmdir()
        compressed.write_bytes(b"fixture")
        plain.mkdir()
        self.assertIsNone(repair.rollout_file(plain))
        plain.rmdir()
        self.assertEqual(repair.rollout_file(plain), compressed)
        plain.write_bytes(b"plain takes precedence")
        self.assertEqual(repair.rollout_file(plain), plain)

    def test_compressed_payload_disappearing_during_backup_blocks_commit(self):
        plain = self.sessions / "one.jsonl"
        compressed = plain.with_name(plain.name + ".zst")
        plain.unlink()
        compressed.write_bytes(b"fixture")
        before = self.dump()
        original = repair.backup
        def disappearing(*args):
            result = original(*args)
            compressed.unlink()
            return result
        with mock.patch.object(repair, "backup", side_effect=disappearing):
            with self.assertRaisesRegex(ValueError, "Files changed"):
                self.apply()
        self.assertEqual(self.dump(), before)

    def test_archived_compressed_rollouts_and_explicit_zstd_paths(self):
        archived = self.codex / "archived_sessions"
        archived.mkdir()
        (archived / "old.jsonl.zst").write_bytes(b"fixture archived storage")
        for name in ("old.jsonl", "old.jsonl.zst"):
            with sqlite3.connect(self.path) as db:
                db.execute("UPDATE threads SET rollout_path=? WHERE id='a'",
                           (str(self.old / "custom-codex/archived_sessions" / name),))
            with closing(repair.connect(self.path)) as db:
                plan = repair.repair_plan(db, self.old, self.home, self.old / "custom-codex", self.codex)
            self.assertEqual(plan["counts"]["threads.rollout_path.compressed_target"], 1)
            paths = [c["after"] for c in plan["changes"] if c["column"] == "rollout_path"]
            self.assertEqual(paths, [str(archived / name)])

    def test_second_repair_finds_compressed_target_without_remapping_finished_rows(self):
        first = self.apply()
        compressed = self.sessions / "missing.jsonl.zst"
        compressed.write_bytes(b"fixture compressed session available after first repair")
        plan = self.preview()
        self.assertEqual(len(plan["changes"]), 1)
        self.assertEqual(plan["changes"][0]["key"], ["b"])
        self.assertEqual(plan["changes"][0]["column"], "rollout_path")
        self.assertEqual(plan["counts"]["threads.rollout_path.compressed_target"], 1)
        self.assertIn(str(self.home / "projects/missing"), plan["missing_project_directories"])
        second = self.apply(plan)
        self.assertNotEqual(first, second)
        self.assertEqual(self.preview()["changes"], [])
        with closing(repair.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT cwd FROM threads WHERE id='b'").fetchone()[0],
                             str(self.old / "projects/missing"))

    def test_apply_snapshot_integrity_and_preserved_conversations(self):
        original, payload = self.dump(), self.payload()
        folder = self.apply()
        self.assertEqual(self.dump(folder / "before.sqlite"), original)
        self.assertEqual(self.payload(), payload)
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual((folder / "before.sqlite").stat().st_mode & 0o777, 0o600)
        with closing(repair.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT rollout_path,cwd,title,first_user_message,updated_at FROM threads WHERE id='a'").fetchone(),
                             (str(self.sessions / "one.jsonl"), str(self.home / "projects/demo"),
                              "title /home/php", "text /home/php", 42))
            self.assertEqual(db.execute("SELECT rollout_path FROM threads WHERE id='b'").fetchone()[0],
                             str(self.old / ".codex/sessions/2026/missing.jsonl"))
            self.assertIn("php-other", db.execute("SELECT rollout_path FROM threads WHERE id='d'").fetchone()[0])
            self.assertEqual(db.execute("SELECT value FROM unrelated").fetchone()[0], "/home/php is not a path field")
            self.assertEqual(list(db.execute("PRAGMA integrity_check")), [("ok",)])
        self.assertEqual(self.preview()["changes"], [])

    def test_undo_keeps_new_chats_and_unrelated_edits(self):
        original = self.dump()
        folder = self.apply()
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE threads SET title='new title' WHERE id='a'")
            db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?)", ("new", "new-file", "new-cwd", "new", "new", 99))
        planner = lambda db: repair.undo_plan(db, folder, self.path, self.home, self.codex)
        with closing(repair.connect(self.path)) as db:
            plan = planner(db)
        undo_backup = self.apply(plan, planner)
        self.assertNotEqual(undo_backup, folder)
        with closing(repair.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT title FROM threads WHERE id='a'").fetchone()[0], "new title")
            self.assertEqual(db.execute("SELECT count(*) FROM threads WHERE id='new'").fetchone()[0], 1)
            self.assertEqual(planner(db)["changes"], [])
        with sqlite3.connect(self.path) as db:
            db.execute("DELETE FROM threads WHERE id='new'")
            db.execute("UPDATE threads SET title='title /home/php' WHERE id='a'")
        self.assertEqual(self.dump(), original)

    def test_undo_refuses_new_path_edits_wrong_home_and_tampered_snapshot(self):
        folder = self.apply()
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE threads SET cwd='/new/work' WHERE id='a'")
        before = self.dump()
        with closing(repair.connect(self.path)) as db:
            with self.assertRaisesRegex(ValueError, "changed again"):
                repair.undo_plan(db, folder, self.path, self.home, self.codex)
            with self.assertRaisesRegex(ValueError, "does not match"):
                repair.undo_plan(db, folder, self.path, self.old, self.codex)
            with (folder / "before.sqlite").open("ab") as stream:
                stream.write(b"tamper")
            with self.assertRaisesRegex(ValueError, "checksum"):
                repair.undo_plan(db, folder, self.path, self.home, self.codex)
        self.assertEqual(self.dump(), before)

    def test_undo_refuses_forged_keys_and_unknown_columns(self):
        folder = self.apply()
        manifest = folder / "repair.json"
        original = json.loads(manifest.read_text())
        for field, value in (("column", "title"), ("key", ["unknown"]), ("before", "/forged")):
            obj = json.loads(json.dumps(original))
            obj["changes"][0][field] = value
            manifest.write_text(json.dumps(obj))
            with closing(repair.connect(self.path)) as db, self.assertRaises(ValueError):
                repair.undo_plan(db, folder, self.path, self.home, self.codex)

    def test_wal_snapshot_includes_committed_uncheckpointed_rows(self):
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("PRAGMA wal_autocheckpoint=0")
            writer.execute("UPDATE threads SET title='committed WAL state' WHERE id='a'")
            writer.commit()
            folder = self.apply()
            with closing(repair.connect(folder / "before.sqlite")) as db:
                self.assertEqual(db.execute("SELECT title FROM threads WHERE id='a'").fetchone()[0], "committed WAL state")

    def test_unexpected_trigger_write_denied_and_whole_transaction_rolled_back(self):
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TRIGGER unexpected AFTER UPDATE OF cwd ON threads BEGIN UPDATE threads SET title='bad'; END")
        before = self.dump()
        with self.assertRaises(sqlite3.DatabaseError):
            self.apply()
        self.assertEqual(self.dump(), before)
        self.assertEqual(len(list((self.codex / "path-repair-backups").glob("*/before.sqlite"))), 1)

    def test_unrelated_timestamp_trigger_is_not_fired(self):
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TRIGGER timestamp_change AFTER UPDATE OF updated_at ON threads BEGIN UPDATE threads SET title='bad' WHERE id=NEW.id; END")
        self.apply()
        with closing(repair.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT title FROM threads WHERE id='a'").fetchone()[0], "title /home/php")

    def test_apply_failure_after_some_updates_rolls_everything_back(self):
        before = self.dump()
        calls = 0
        def guard():
            nonlocal calls
            calls += 1
            if calls == 3:
                raise ValueError("fixture application restarted")
        with redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "restarted"):
            repair.apply(self.path, self.home, self.codex, self.preview(), self.planner, check_idle=guard)
        self.assertEqual(self.dump(), before)

    def test_backup_failure_never_changes_database(self):
        before = self.dump()
        with mock.patch.object(repair, "backup", side_effect=OSError("fixture full disk")):
            with self.assertRaisesRegex(OSError, "full disk"):
                self.apply()
        self.assertEqual(self.dump(), before)

    def test_changed_plan_and_missing_payload_abort_before_update(self):
        plan = self.preview()
        (self.sessions / "one.jsonl").unlink()
        before = self.dump()
        with self.assertRaisesRegex(ValueError, "plan changed"):
            self.apply(plan)
        self.assertEqual(self.dump(), before)
        self.assertFalse((self.codex / "path-repair-backups").exists())

    def test_other_writer_blocks_repair(self):
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            with mock.patch.object(repair, "TIMEOUT", 0.01), self.assertRaises(sqlite3.OperationalError):
                self.apply()
            writer.rollback()
        self.assertFalse((self.codex / "path-repair-backups").exists())

    def test_process_check_refuses_code_and_codex(self):
        for name in ("code", "codex", "chatgpt"):
            item = self.proc / "123"
            item.mkdir(exist_ok=True)
            executable = item / "exe"
            executable.unlink(missing_ok=True)
            executable.symlink_to("/fixture/" + name)
            with self.assertRaisesRegex(ValueError, "Close these"):
                repair.idle(self.proc)
        self.assertFalse((self.codex / "path-repair-backups").exists())

    def test_restricted_exe_for_unrelated_service_does_not_block_repair(self):
        item = self.proc / "123"
        item.mkdir()
        (item / "comm").write_text("ssh-agent\n")
        (item / "cmdline").write_bytes(b"/usr/bin/ssh-agent\0code\0codex\0")
        with mock.patch.object(repair.os, "readlink", side_effect=PermissionError):
            repair.idle(self.proc)
            folder = self.apply()
        self.assertTrue((folder / "before.sqlite").is_file())
        self.assertEqual(self.preview()["changes"], [])

    def test_restricted_exe_uses_either_name_to_block_applications(self):
        item = self.proc / "123"
        item.mkdir()
        for name in sorted(repair.APPLICATIONS):
            for comm, argv0 in ((name, "/fixture/unrelated"), ("unrelated", "/fixture/" + name)):
                with self.subTest(comm=comm, argv0=argv0):
                    (item / "comm").write_text(comm + "\n")
                    (item / "cmdline").write_bytes(os.fsencode(argv0) + b"\0private-argument\0")
                    with mock.patch.object(repair.os, "readlink", side_effect=PermissionError):
                        with self.assertRaisesRegex(ValueError, "Close these") as caught:
                            repair.idle(self.proc)
                    self.assertIn(name + " (PID 123)", str(caught.exception))
                    self.assertNotIn("private-argument", str(caught.exception))

    def test_one_available_fallback_is_sufficient(self):
        item = self.proc / "123"
        item.mkdir()
        original_open = Path.open
        for available in ("comm", "cmdline"):
            def restricted_open(path, *args, **kwargs):
                if path.parent == item and path.name != available:
                    raise PermissionError
                return original_open(path, *args, **kwargs)
            for name in ("gpg-agent", "codex"):
                (item / "comm").write_text(name + "\n")
                (item / "cmdline").write_bytes(os.fsencode("/fixture/" + name) + b"\0")
                with self.subTest(available=available, name=name):
                    with mock.patch.object(repair.os, "readlink", side_effect=PermissionError), \
                            mock.patch.object(Path, "open", restricted_open):
                        if name == "codex":
                            with self.assertRaisesRegex(ValueError, "Close these"):
                                repair.idle(self.proc)
                        else:
                            repair.idle(self.proc)

    def test_unidentified_process_refuses_with_pid_before_database_changes(self):
        item = self.proc / "123"
        item.mkdir()
        before = self.dump()
        original_open = Path.open
        for reason in (PermissionError, FileNotFoundError):
            def unavailable_open(path, *args, **kwargs):
                if path.parent == item:
                    raise reason
                return original_open(path, *args, **kwargs)
            with self.subTest(reason=reason), mock.patch.object(repair.os, "readlink", side_effect=reason), \
                    mock.patch.object(Path, "open", unavailable_open):
                with self.assertRaisesRegex(ValueError, "Cannot identify same-user process PID 123") as caught:
                    self.apply()
                self.assertIn("ps -p 123 -o pid=,comm=", str(caught.exception))
        self.assertEqual(self.dump(), before)
        self.assertFalse((self.codex / "path-repair-backups").exists())

    def test_empty_names_and_truncated_argv0_do_not_identify_process(self):
        item = self.proc / "123"
        item.mkdir()
        (item / "comm").write_text("\n")
        for cmdline in (b"", b"\0", b"/\0", b"x" * 5000 + b"\0"):
            (item / "cmdline").write_bytes(cmdline)
            with self.subTest(cmdline_length=len(cmdline)), self.assertRaisesRegex(ValueError, "PID 123"):
                repair.idle(self.proc)

    def test_process_that_exits_during_inspection_is_ignored(self):
        item = self.proc / "123"
        item.mkdir()
        def exited(_):
            item.rmdir()
            raise ProcessLookupError
        with mock.patch.object(repair.os, "readlink", side_effect=exited):
            repair.idle(self.proc)

    def test_missing_exe_with_live_process_still_uses_names(self):
        item = self.proc / "123"
        item.mkdir()
        (item / "comm").write_text("Code\n")
        with self.assertRaisesRegex(ValueError, "code \\(PID 123\\)"):
            repair.idle(self.proc)

    def test_deleted_executable_still_blocks_and_other_users_are_skipped(self):
        item = self.proc / "123"
        item.mkdir()
        (item / "exe").symlink_to("/fixture/codex (deleted)")
        with self.assertRaisesRegex(ValueError, "Close these"):
            repair.idle(self.proc)
        with mock.patch.object(repair.os, "getuid", return_value=os.getuid() + 1):
            repair.idle(self.proc)

    def test_paths_schema_hardlinks_and_symlinks_fail_closed(self):
        with closing(repair.connect(self.path)) as db:
            with self.assertRaises(ValueError):
                repair.repair_plan(db, self.home, self.home, self.codex, self.codex)
        with self.assertRaises(ValueError):
            repair.absolute("/home/atomy/../php")
        with self.assertRaises(ValueError):
            repair.database(self.home, self.codex, "../state_5.sqlite")
        link = self.root / "db-link"
        os.link(self.path, link)
        with self.assertRaises(ValueError):
            repair.database(self.home, self.codex)
        link.unlink()
        (self.sessions / "one.jsonl").unlink()
        (self.sessions / "one.jsonl").symlink_to(self.sessions / "two.jsonl")
        with self.assertRaisesRegex(ValueError, "Linked"):
            self.preview()
        (self.sessions / "one.jsonl").unlink()
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TABLE project_roots")
            db.execute("CREATE TABLE project_roots (path TEXT PRIMARY KEY)")
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.preview()

    def test_explicit_project_mapping_does_not_rewrite_transcript_or_old_prefix_neighbors(self):
        new_project = self.home / "Github/atm"
        new_project.mkdir(parents=True)
        payload = self.payload()
        planner = lambda db: repair.repair_plan(db, self.old, self.home, self.old / ".codex", self.codex,
                                               [(self.old / "projects/demo", new_project)])
        with closing(repair.connect(self.path)) as db:
            plan = planner(db)
        self.apply(plan, planner)
        self.assertEqual(self.payload(), payload)
        with closing(repair.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT cwd FROM threads WHERE id='a'").fetchone()[0], str(new_project))
            self.assertIn("php-other", db.execute("SELECT cwd FROM threads WHERE id='d'").fetchone()[0])

    def test_optional_project_roots_and_multiple_databases(self):
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TABLE project_roots")
        self.assertEqual(len(self.preview()["changes"]), 4)
        (self.codex / "state_6.sqlite").touch()
        with self.assertRaises(ValueError):
            repair.database(self.home, self.codex)
        self.assertEqual(repair.database(self.home, self.codex, "state_5.sqlite"), self.path)

    def test_cli_preview_cancel_and_source_guard(self):
        output, errors = io.StringIO(), io.StringIO()
        args = ["--old-home", str(self.old), "--codex-home", str(self.codex)]
        with mock.patch.object(repair.pwd, "getpwuid", return_value=SimpleNamespace(pw_dir=str(self.home))), \
                mock.patch.object(repair.os, "geteuid", return_value=1000), \
                mock.patch.dict(os.environ, {"SUDO_USER": ""}), \
                mock.patch.object(repair, "idle"), redirect_stdout(output), redirect_stderr(errors):
            self.assertEqual(repair.main(args), 0)
            with mock.patch("builtins.input", return_value="no"):
                self.assertEqual(repair.main(args + ["--apply"]), 0)
            self.assertEqual(repair.main(["--old-home", str(self.home), "--codex-home", str(self.codex)]), 1)
        self.assertIn("Preview only", output.getvalue())
        self.assertIn("Cancelled", output.getvalue())
        self.assertIn("NEW computer", errors.getvalue())
        self.assertFalse((self.codex / "path-repair-backups").exists())

    def test_cli_apply_then_undo_and_no_op(self):
        before = self.dump()
        args = ["--old-home", str(self.old), "--codex-home", str(self.codex), "--apply"]
        with mock.patch.object(repair.pwd, "getpwuid", return_value=SimpleNamespace(pw_dir=str(self.home))), \
                mock.patch.object(repair.os, "geteuid", return_value=1000), \
                mock.patch.dict(os.environ, {"SUDO_USER": ""}), mock.patch.object(repair, "idle"), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            with mock.patch("builtins.input", return_value="REPAIR"):
                self.assertEqual(repair.main(args), 0)
            folders = list((self.codex / "path-repair-backups").iterdir())
            self.assertEqual(len(folders), 1)
            with mock.patch("builtins.input", side_effect=AssertionError("no-op must not prompt")):
                self.assertEqual(repair.main(args), 0)
            with mock.patch("builtins.input", return_value="UNDO"):
                self.assertEqual(repair.main(["--codex-home", str(self.codex), "--undo", str(folders[0]), "--apply"]), 0)
        self.assertEqual(self.dump(), before)

    def test_root_cli_and_corrupt_database_are_rejected(self):
        with mock.patch.object(repair.os, "geteuid", return_value=0), redirect_stderr(io.StringIO()):
            self.assertEqual(repair.main(["--old-home", str(self.old)]), 1)
        self.path.write_bytes(b"not sqlite")
        with self.assertRaises(sqlite3.DatabaseError):
            self.preview()
        self.assertFalse((self.codex / "path-repair-backups").exists())

    def test_space_failure_and_public_backup_parent_are_rejected(self):
        before = self.dump()
        with mock.patch.object(repair.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(ValueError, "Insufficient"):
                self.apply()
        parent = self.codex / "path-repair-backups"
        parent.mkdir(mode=0o700)
        parent.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "private"):
            self.apply()
        self.assertEqual(self.dump(), before)

    def test_file_disappearing_during_backup_blocks_commit(self):
        original = repair.backup
        before = self.dump()
        def moving_file(*args):
            result = original(*args)
            (self.sessions / "one.jsonl").unlink()
            return result
        with mock.patch.object(repair, "backup", side_effect=moving_file):
            with self.assertRaisesRegex(ValueError, "Files changed"):
                self.apply()
        self.assertEqual(self.dump(), before)

    def test_archived_sessions_and_custom_codex_home(self):
        archive = self.codex / "archived_sessions"
        archive.mkdir()
        (archive / "old.jsonl").write_text("fixture archived transcript")
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE threads SET rollout_path=? WHERE id='a'",
                       (str(self.old / "custom-codex/archived_sessions/old.jsonl"),))
        with closing(repair.connect(self.path)) as db:
            plan = repair.repair_plan(db, self.old, self.home, self.old / "custom-codex", self.codex)
        rollouts = [c for c in plan["changes"] if c["column"] == "rollout_path"]
        self.assertEqual(len(rollouts), 1)
        self.assertEqual(rollouts[0]["after"], str(archive / "old.jsonl"))


if __name__ == "__main__":
    unittest.main()

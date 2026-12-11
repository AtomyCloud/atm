"""Isolated ownership tests: real Git, no installed Git LFS or real HOME writes."""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import pwd
import stat
import subprocess
import tempfile
import unittest
from unittest import mock


MODULE = Path(__file__).resolve().parents[1] / "config_state.py"
EXPECTED = {
    "filter.lfs.clean": "git-lfs clean -- %f",
    "filter.lfs.smudge": "git-lfs smudge -- %f",
    "filter.lfs.process": "git-lfs filter-process",
    "filter.lfs.required": "true",
}
REAL_RUN = subprocess.run


class ConfigStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if MODULE.exists():
            spec = importlib.util.spec_from_file_location("git_config_state", MODULE)
            cls.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.module)
        else:
            cls.module = None

    def setUp(self):
        self.assertIsNotNone(self.module, "The bounded Git configuration sidecar is not implemented")
        previous_umask = os.umask(0o077)
        self.addCleanup(os.umask, previous_umask)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.config = self.home / ".gitconfig"
        self.state = self.home / ".local/state/atm/git-lfs"
        self.system = self.home / "system.gitconfig"
        self.enterContext(mock.patch.object(self.module, "SYSTEM_CONFIG", self.system, create=True))
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}
        account = pwd.struct_passwd(("fixture", "x", os.getuid(), os.getgid(), "", str(self.home), "/bin/sh"))
        self.enterContext(mock.patch.object(self.module.pwd, "getpwuid", return_value=account))
        self.enterContext(mock.patch.dict(os.environ, self.env, clear=True))
        self.lfs_mode = "normal"
        self.lfs_calls = []
        self.enterContext(mock.patch.object(self.module.subprocess, "run", side_effect=self.run_process))
        # Git is genuinely validated; only the unavailable external LFS binary is substituted.
        trusted = self.module.trusted_binary
        self.enterContext(mock.patch.object(self.module, "trusted_binary", side_effect=lambda name: (
            "/usr/bin/git-lfs" if name == "git-lfs" else trusted(name))))

    def helper(self):
        return self.module.ConfigState()

    def git(self, *args, config=None):
        return REAL_RUN(["/usr/bin/git", "config", "--file", str(config or self.config), *args],
                        env={**self.env, "GIT_CONFIG_NOSYSTEM": "1"}, cwd="/",
                        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout

    def write(self, text, path=None, mode=0o600):
        path = path or self.config
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(mode)
        return path

    def run_process(self, argv, **kwargs):
        if argv[0] != "/usr/bin/git-lfs":
            return REAL_RUN(argv, **kwargs)
        self.assertEqual(argv, ["/usr/bin/git-lfs", "install", "--skip-repo"])
        self.assertNotEqual(Path(kwargs["cwd"]), MODULE.parent)
        self.assertFalse((Path(kwargs["cwd"]) / ".git").exists())
        self.assertEqual(kwargs["env"]["PATH"], "/usr/bin:/bin")
        staged = Path(kwargs["env"]["GIT_CONFIG_GLOBAL"])
        self.assertNotEqual(staged, self.config)
        self.lfs_calls.append(staged)
        for key, value in EXPECTED.items():
            self.git("--replace-all", key, value, config=staged)
            if self.lfs_mode == "failure":
                return subprocess.CompletedProcess(argv, 2, b"", b"partial write")
        if self.lfs_mode == "extra":
            self.git("--add", "core.hooksPath", "/unwanted", config=staged)
        if self.lfs_mode == "concurrent":
            self.config.write_text("[user]\n\tname = concurrent\n")
        return subprocess.CompletedProcess(argv, 0, b"Git LFS initialized.\n", b"")

    def assert_code(self, suffix, action):
        with self.assertRaises(ValueError) as caught:
            action()
        self.assertEqual(str(caught.exception), "ATM_PLUGIN_GIT_CONFIG_" + suffix)

    def receipt(self):
        return json.loads((self.state / "receipt.json").read_text())

    def test_check_is_read_only_without_lfs_or_state(self):
        self.assertEqual(set(self.helper().check()), set(EXPECTED))
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertFalse(self.lfs_calls)

    def test_normal_access_time_updates_do_not_look_like_external_edits(self):
        self.write("[user]\nname = Fixture\n")
        os.utime(self.config, ns=(1, self.config.stat().st_mtime_ns))
        self.assertEqual(set(self.helper().check()), set(EXPECTED))

    def test_activate_preserves_original_bytes_mode_and_private_backup(self):
        original = b"# original comment\n[user]\n\tname = Example\n"
        self.write(original.decode(), mode=0o640)
        self.assertTrue(self.helper().activate())
        receipt = self.receipt()
        self.assertEqual(receipt["phase"], "active")
        self.assertEqual(receipt["owned"], EXPECTED)
        self.assertEqual((self.state / receipt["original"]["backup"]).read_bytes(), original)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o640)
        self.assertTrue(self.config.read_bytes().startswith(original))
        for path in self.state.rglob("*"):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o077, 0)
        for key, value in EXPECTED.items():
            self.assertEqual(self.git("--get", key).decode().strip(), value)

    def test_repeated_activation_retains_receipt_and_does_not_run_lfs(self):
        self.helper().activate()
        before = (self.state / "receipt.json").read_bytes()
        self.assertFalse(self.helper().activate())
        self.assertEqual((self.state / "receipt.json").read_bytes(), before)
        self.assertEqual(len(self.lfs_calls), 1)

    def test_preexisting_standard_values_are_not_owned_or_rewritten(self):
        self.write('[filter "lfs"]\n\tclean = git-lfs clean -- %f\n')
        self.helper().activate()
        self.assertNotIn("filter.lfs.clean", self.receipt()["owned"])
        self.helper().cleanup()
        self.assertEqual(self.config.read_text(), '[filter "lfs"]\n\tclean = git-lfs clean -- %f\n')

    def test_fully_preexisting_standard_configuration_is_unowned(self):
        for key, value in EXPECTED.items():
            self.git("--add", key, value)
        before = self.config.read_bytes()
        self.assertFalse(self.helper().activate())
        self.assertFalse(self.helper().cleanup())
        self.assertEqual(self.config.read_bytes(), before)
        self.assertFalse(self.state.exists())

    def test_xdg_config_is_selected_when_dotgitconfig_is_absent(self):
        xdg = self.write("[user]\n\tname = XDG\n", self.home / ".config/git/config")
        self.helper().activate()
        self.assertFalse(self.config.exists())
        self.assertEqual(self.receipt()["target"], str(xdg))
        self.assertEqual(self.git("--get", "filter.lfs.required", config=xdg), b"true\n")

    def test_both_global_files_and_relative_includes_are_respected(self):
        included = self.write('[filter "lfs"]\n\tclean = git-lfs clean -- %f\n', self.home / "included")
        xdg = self.write('[include]\n\tpath = ../../included\n', self.home / ".config/git/config")
        self.write("[user]\n\tname = Primary\n")
        before = {p: p.read_bytes() for p in (included, xdg)}
        self.helper().activate()
        self.assertNotIn("filter.lfs.clean", self.receipt()["owned"])
        self.helper().cleanup()
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)

    def test_custom_filter_duplicate_and_unknown_lfs_keys_are_refused(self):
        for text in ('[filter "lfs"]\nclean = custom\n',
                     '[filter "lfs"]\nrequired = true\nrequired = true\n',
                     '[filter "lfs"]\nother = anything\n'):
            with self.subTest(text=text):
                self.write(text)
                self.assert_code("CONFLICT", lambda: self.helper().check())
                self.assertFalse(self.state.exists())

    def test_system_custom_lfs_and_conditional_includes_are_refused(self):
        for text, code in (('[filter "lfs"]\nclean = custom-system\n', "CONFLICT"),
                           ('[includeIf "gitdir:~/work/"]\npath = conditional\n', "INCLUDES")):
            self.write(text, self.system)
            self.assert_code(code, lambda: self.helper().check())
            self.assertFalse(self.config.exists())

    def test_system_standard_lfs_includes_are_respected_without_ownership(self):
        included = self.write('[filter "lfs"]\nclean = git-lfs clean -- %f\n', self.home / "system-include")
        self.write("[include]\npath = system-include\n", self.system)
        before = {p: p.read_bytes() for p in (included, self.system)}
        self.helper().activate()
        self.assertNotIn("filter.lfs.clean", self.receipt()["owned"])
        self.assertNotIn(b"clean =", self.config.read_bytes())
        self.helper().cleanup()
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)

    def test_root_owned_system_config_is_read_without_allowing_root_owned_user_config(self):
        self.write('[filter "lfs"]\nclean = git-lfs clean -- %f\n', self.system)
        original_stat, original_fstat = self.module.os.stat, self.module.os.fstat
        system_inode = self.system.stat().st_ino

        def root_info(info):
            if info.st_ino == system_inode:
                values = list(info)
                values[4] = 0
                return os.stat_result(values)
            return info

        with mock.patch.object(self.module.os, "stat", side_effect=lambda *a, **k: root_info(original_stat(*a, **k))), \
                mock.patch.object(self.module.os, "fstat", side_effect=lambda *a, **k: root_info(original_fstat(*a, **k))):
            self.assertEqual(set(self.helper().check()), set(EXPECTED) - {"filter.lfs.clean"})
            self.system.rename(self.config)
            self.assert_code("PATH", lambda: self.helper().check())

    def test_linked_system_config_is_refused(self):
        self.system.symlink_to(self.home / "missing")
        self.assert_code("PATH", lambda: self.helper().check())

    def test_cli_usage_default_is_safe_for_translation_formatting(self):
        self.assertIn("check | activate | cleanup", self.module.DEFAULT_MESSAGES["USAGE"].format())

    def test_conditional_and_cyclic_includes_are_refused(self):
        for text in ('[includeIf "gitdir:~/work/"]\npath = other\n',
                     '[include]\npath = .gitconfig\n'):
            self.write(text)
            self.assert_code("INCLUDES", lambda: self.helper().check())

    def test_missing_include_parent_is_not_normalized_into_a_different_file(self):
        self.write('[filter "lfs"]\nclean = custom\n', self.home / "included")
        self.write("[include]\npath = missing/../included\n")
        self.assert_code("INCLUDES", lambda: self.helper().check())

    def test_root_sudo_and_home_mismatch_are_refused(self):
        with mock.patch.object(self.module.os, "geteuid", return_value=0):
            self.assert_code("USER", lambda: self.helper().check())
        with mock.patch.dict(os.environ, {"SUDO_UID": "1000"}):
            self.assert_code("USER", lambda: self.helper().check())
        with mock.patch.dict(os.environ, {"HOME": str(self.home / "different")}):
            self.assert_code("HOME", lambda: self.helper().check())

    def test_git_override_environment_is_refused(self):
        for key in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_COUNT", "GIT_DIR", "GIT_EXEC_PATH", "GIT_CONFIG_NOSYSTEM"):
            with self.subTest(key=key), mock.patch.dict(os.environ, {key: "fixture"}):
                self.assert_code("ENV", lambda: self.helper().check())

    def test_harmless_git_ui_environment_is_accepted_but_not_forwarded(self):
        harmless = {"GIT_PAGER": "must-not-execute", "GIT_EDITOR": "must-not-execute",
                    "GIT_SEQUENCE_EDITOR": "must-not-execute", "GIT_OPTIONAL_LOCKS": "0"}

        def sanitized_process(argv, **kwargs):
            self.assertTrue(set(harmless).isdisjoint(kwargs["env"]))
            return self.run_process(argv, **kwargs)

        with mock.patch.dict(os.environ, harmless), \
                mock.patch.object(self.module.subprocess, "run", side_effect=sanitized_process):
            self.assertEqual(set(self.helper().check()), set(EXPECTED))
            self.assertTrue(self.helper().activate())
            self.assertTrue(self.helper().cleanup())

    def test_relative_xdg_paths_are_refused(self):
        for key in ("XDG_CONFIG_HOME", "XDG_STATE_HOME"):
            with mock.patch.dict(os.environ, {key: "relative"}):
                self.assert_code("PATH", lambda: self.helper().check())

    def test_linked_config_and_include_are_refused(self):
        original = self.write("[user]\nname = Original\n", self.home / "other")
        self.config.symlink_to(original)
        self.assert_code("PATH", lambda: self.helper().check())
        self.config.unlink()
        os.link(original, self.config)
        self.assert_code("PATH", lambda: self.helper().check())
        self.config.unlink()
        original.unlink()
        original.symlink_to("missing")
        self.write("[include]\npath = other\n")
        self.assert_code("PATH", lambda: self.helper().check())

    def test_linked_state_directory_and_group_writable_config_are_refused(self):
        self.state.parent.mkdir(parents=True)
        self.state.symlink_to(self.home)
        self.assert_code("PATH", lambda: self.helper().check())
        self.state.unlink()
        self.write("[user]\nname = Test\n", mode=0o666)
        self.assert_code("PATH", lambda: self.helper().check())

    def test_lfs_failure_does_not_publish_partial_configuration_or_receipt(self):
        self.write("# unchanged\n")
        self.lfs_mode = "failure"
        self.assert_code("PROCESS", lambda: self.helper().activate())
        self.assertEqual(self.config.read_bytes(), b"# unchanged\n")
        self.assertFalse((self.state / "receipt.json").exists())

    def test_unexpected_lfs_side_effects_are_not_published(self):
        self.lfs_mode = "extra"
        self.assert_code("VERIFY", lambda: self.helper().activate())
        self.assertFalse(self.config.exists())
        self.assertFalse((self.state / "receipt.json").exists())

    def test_concurrent_configuration_edit_is_not_overwritten(self):
        self.write("# original\n")
        self.lfs_mode = "concurrent"
        self.assert_code("CHANGED", lambda: self.helper().activate())
        self.assertEqual(self.config.read_text(), "[user]\n\tname = concurrent\n")
        self.assertFalse((self.state / "receipt.json").exists())

    def test_cleanup_restores_exact_original_and_keeps_snapshot(self):
        self.write("# exact original\n[user]\nname=Test\n", mode=0o640)
        original = self.config.read_bytes()
        self.helper().activate()
        active = self.config.read_bytes()
        self.assertTrue(self.helper().cleanup())
        self.assertEqual(self.config.read_bytes(), original)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o640)
        receipt = self.receipt()
        self.assertEqual(receipt["phase"], "cleaned")
        self.assertEqual(receipt["owned"], {})
        self.assertEqual((self.state / receipt["snapshot"]).read_bytes(), active)
        self.assertFalse(self.helper().cleanup())

    def test_cleanup_removes_new_config_only_when_it_is_unchanged(self):
        self.helper().activate()
        self.helper().cleanup()
        self.assertFalse(self.config.exists())

    def test_cleanup_preserves_unrelated_user_edits(self):
        self.write("# preserved\n[user]\nname = Original\n")
        self.helper().activate()
        self.git("--replace-all", "user.name", "Later")
        self.git("--add", "alias.st", "status")
        self.helper().cleanup()
        self.assertEqual(self.git("--get", "user.name"), b"Later\n")
        self.assertEqual(self.git("--get", "alias.st"), b"status\n")
        self.assertIn(b"# preserved", self.config.read_bytes())
        self.assertNotIn(b"git-lfs", self.config.read_bytes())

    def test_changed_or_removed_owned_keys_block_cleanup_and_activation(self):
        self.helper().activate()
        self.git("--replace-all", "filter.lfs.clean", "custom")
        before = self.config.read_bytes()
        for action in ("cleanup", "activate", "check"):
            self.assert_code("CHANGED", lambda: getattr(self.helper(), action)())
        self.assertEqual(self.config.read_bytes(), before)
        self.git("--unset-all", "filter.lfs.clean")
        self.assert_code("CHANGED", lambda: self.helper().cleanup())

    def test_unsafe_receipt_and_modified_backup_are_refused(self):
        self.helper().activate()
        receipt_path = self.state / "receipt.json"
        os.link(receipt_path, self.state / "linked")
        self.assert_code("PATH", lambda: self.helper().cleanup())
        (self.state / "linked").unlink()
        backup = self.state / self.receipt()["original"]["backup"]
        backup.write_bytes(b"tampered")
        self.assert_code("STATE", lambda: self.helper().cleanup())

    def test_failed_publication_leaves_pending_not_active_ownership(self):
        replace = self.module.os.replace

        def fail_target(source, target, *args, **kwargs):
            if Path(target).name == ".gitconfig":
                raise OSError("simulated publish failure")
            return replace(source, target, *args, **kwargs)

        with mock.patch.object(self.module.os, "replace", side_effect=fail_target):
            self.assert_code("TRANSACTION", lambda: self.helper().activate())
        self.assertFalse(self.config.exists())
        self.assertEqual(self.receipt()["phase"], "pending")
        self.assert_code("PENDING", lambda: self.helper().check())

    def test_edit_during_pending_receipt_publication_is_not_overwritten(self):
        self.write("# original\n")
        replace = self.module.os.replace

        def edit_after_receipt(source, target, *args, **kwargs):
            result = replace(source, target, *args, **kwargs)
            if Path(target).name == "receipt.json":
                self.config.write_text("# concurrent edit\n")
            return result

        with mock.patch.object(self.module.os, "replace", side_effect=edit_after_receipt):
            self.assert_code("TRANSACTION", lambda: self.helper().activate())
        self.assertEqual(self.config.read_bytes(), b"# concurrent edit\n")
        self.assertEqual(self.receipt()["phase"], "pending")

    def test_final_receipt_failure_leaves_pending_and_blocks_cleanup(self):
        replace = self.module.os.replace
        receipts = 0

        def fail_final_receipt(source, target, *args, **kwargs):
            nonlocal receipts
            if Path(target).name == "receipt.json":
                receipts += 1
                if receipts == 2:
                    raise OSError("receipt publication failed")
            return replace(source, target, *args, **kwargs)

        with mock.patch.object(self.module.os, "replace", side_effect=fail_final_receipt):
            self.assert_code("TRANSACTION", lambda: self.helper().activate())
        self.assertIn(b"git-lfs", self.config.read_bytes())
        self.assertEqual(self.receipt()["phase"], "pending")
        self.assert_code("PENDING", lambda: self.helper().cleanup())

    def test_edit_at_target_write_boundary_is_not_overwritten(self):
        self.write("# original\n")
        write = self.module.atomic_write
        def late_edit(path, *args, **kwargs):
            if path == self.config:
                self.config.write_text("# editor change\n")
            return write(path, *args, **kwargs)
        with mock.patch.object(self.module, "atomic_write", side_effect=late_edit):
            self.assert_code("TRANSACTION", lambda: self.helper().activate())
        self.assertEqual(self.config.read_text(), "# editor change\n")
        self.assertEqual(self.receipt()["phase"], "pending")

    def test_edit_after_final_snapshot_check_is_not_deleted(self):
        self.helper().activate()
        helper = self.helper()
        unchanged = helper.unchanged
        def late_edit():
            unchanged()
            if self.receipt()["phase"] == "pending":
                self.config.write_text("# editor change before deletion\n")
        with mock.patch.object(helper, "unchanged", side_effect=late_edit):
            self.assert_code("TRANSACTION", helper.cleanup)
        self.assertEqual(self.config.read_text(), "# editor change before deletion\n")
        self.assertEqual(self.receipt()["phase"], "pending")

    def test_missing_include_cannot_be_overwritten_by_receipt_output(self):
        self.write(f'[include]\npath = {self.state}/receipt.json\n')
        before = self.config.read_bytes()
        self.assert_code("PATH", lambda: self.helper().activate())
        self.assertEqual(self.config.read_bytes(), before)
        self.assertFalse(self.state.exists())
        self.assertFalse(self.lfs_calls)

    def test_noncanonical_xdg_state_cannot_bypass_include_overlap_guard(self):
        (self.home / "alias").mkdir()
        self.write('[include]\npath = .local/state/atm/git-lfs/receipt.json\n')
        with mock.patch.dict(os.environ, XDG_STATE_HOME=str(self.home / "alias/../.local/state")):
            self.assert_code("PATH", lambda: self.helper().activate())
        self.assertFalse(self.state.exists())
        self.assertFalse(self.lfs_calls)

    def test_double_slash_state_alias_is_refused_before_writing(self):
        self.write('[include]\npath = .local/state/atm/git-lfs/receipt.json\n')
        with mock.patch.dict(os.environ, XDG_STATE_HOME="/" + str(self.home / ".local/state")):
            self.assert_code("PATH", lambda: self.helper().activate())
        self.assertFalse(self.state.exists())

    def test_double_slash_include_alias_is_refused_before_writing(self):
        self.write(f'[include]\npath = /{self.state}/receipt.json\n')
        self.assert_code("PATH", lambda: self.helper().activate())
        self.assertFalse(self.state.exists())

    def test_corrupt_receipt_cannot_claim_unknown_or_empty_ownership(self):
        self.helper().activate()
        record = self.receipt()
        for owned in ({"user.name": None}, {}):
            record["owned"] = owned
            (self.state / "receipt.json").write_text(json.dumps(record))
            self.assert_code("STATE", lambda: self.helper().cleanup())

    def test_subprocess_timeout_is_reported_without_publishing(self):
        def timeout(argv, **kwargs):
            if argv[0] == "/usr/bin/git-lfs":
                raise subprocess.TimeoutExpired(argv, 30)
            return REAL_RUN(argv, **kwargs)

        with mock.patch.object(self.module.subprocess, "run", side_effect=timeout):
            self.assert_code("PROCESS", lambda: self.helper().activate())
        self.assertFalse(self.config.exists())
        self.assertFalse((self.state / "receipt.json").exists())

    def test_cli_localizes_success_errors_and_usage(self):
        def translator(_):
            return lambda key, **values: "translated " + key

        for argv, expected in ((["check"], 0), (["invalid"], 2)):
            with mock.patch.object(self.module, "translator", side_effect=translator), \
                    contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(self.module.main(argv), expected)
                self.assertIn("translated ATM_PLUGIN_GIT_CONFIG_", out.getvalue() + err.getvalue())
        with mock.patch.object(self.module, "translator", side_effect=translator), \
                mock.patch.dict(os.environ, {"SUDO_USER": "fixture"}), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(self.module.main(["activate"]), 1)
            self.assertIn("translated ATM_PLUGIN_GIT_CONFIG_USER", err.getvalue())


if __name__ == "__main__":
    unittest.main()

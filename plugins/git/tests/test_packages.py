import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "packages.py"
spec = importlib.util.spec_from_file_location("git_packages", SOURCE)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.apt = self.root / "apt"
        (self.apt / "sources.list.d").mkdir(parents=True)
        self.os = self.root / "os-release"
        self.os.write_text('ID=zorin\nID_LIKE="ubuntu debian"\nUBUNTU_CODENAME=noble\nVERSION_CODENAME=trixie\n')

    def plan(self):
        return engine.plan(self.os, self.apt, "amd64")

    def test_zorin_uses_explicit_ubuntu_base_not_debian_codename(self):
        p = self.plan()
        self.assertEqual(p["uri"], "https://packagecloud.io/github/git-lfs/ubuntu/")
        self.assertEqual(p["suite"], "noble")

    def test_native_debian_uses_its_own_suite(self):
        self.os.write_text("ID=debian\nVERSION_CODENAME=bookworm\n")
        self.assertEqual(self.plan()["suite"], "bookworm")
        self.assertEqual(self.plan()["family"], "debian")

    def test_derivative_missing_ubuntu_base_is_not_guessed(self):
        self.os.write_text("ID=zorin\nVERSION_CODENAME=trixie\n")
        with self.assertRaises(ValueError):
            self.plan()

    def test_unknown_os_suite_and_architecture_fail_before_changes(self):
        for content in ("ID=fedora\nVERSION_CODENAME=noble\n", "ID=debian\nVERSION_CODENAME=sid\n",
                        'ID=ubuntu\nVERSION_CODENAME="noble;bad"\n'):
            self.os.write_text(content)
            with self.assertRaises(ValueError):
                self.plan()
        self.os.write_text("ID=ubuntu\nVERSION_CODENAME=noble\n")
        with self.assertRaises(ValueError):
            engine.plan(self.os, self.apt, "../bad")
        self.assertEqual(list(self.apt.rglob("*")), [self.apt / "sources.list.d"])

    def test_mixed_and_external_sources_require_manual_review(self):
        p = self.plan()
        source = p["source_file"]
        source.write_bytes(p["source"] + b"deb https://example.com/ noble main\n")
        with self.assertRaises(ValueError):
            self.plan()
        source.unlink()
        (self.apt / "sources.list.d/other.sources").write_text("URIs: https://packagecloud.io/github/git-lfs/ubuntu/\n")
        with self.assertRaises(ValueError):
            self.plan()

    def test_reuses_recognized_packagecloud_deb_and_source_lines(self):
        p = self.plan()
        p["source_file"].write_bytes(p["source"] + p["source"].replace(b"deb ", b"deb-src ", 1))
        self.assertEqual(self.plan()["source"], p["source_file"].read_bytes())

    def test_linked_key_or_source_refused(self):
        p = self.plan()
        outside = self.root / "outside"
        outside.write_bytes(b"unchanged")
        p["source_file"].symlink_to(outside)
        with self.assertRaises(ValueError):
            self.plan()
        self.assertEqual(outside.read_bytes(), b"unchanged")

    def test_network_failure_does_not_create_source_or_backup(self):
        p = self.plan()
        with patch.object(engine, "fetch", side_effect=ValueError("offline")):
            with self.assertRaises(ValueError):
                engine.configure(p)
        self.assertFalse(p["source_file"].exists())
        self.assertFalse((self.apt / "atm-git-lfs-backups").exists())

    def downloaded(self, url):
        if url.endswith("/Release"):
            return b"Suite: noble\nCodename: noble\nArchitectures: amd64 arm64\nComponents: main\n"
        if url.endswith("/Packages"):
            return b"Package: git-lfs\nVersion: 3.7.1\nArchitecture: amd64\n\n"
        return b"-----BEGIN PGP PUBLIC KEY BLOCK-----\nfixture\n-----END PGP PUBLIC KEY BLOCK-----\n"

    def test_configuration_creates_scoped_source_and_private_recovery_manifest(self):
        p = self.plan()
        unrelated = self.apt / "sources.list.d/os.list"
        unrelated.write_bytes(b"os source untouched\n")
        with patch.object(engine, "fetch", side_effect=self.downloaded), patch.object(engine, "dearmor", return_value=b"key bytes"):
            engine.configure(p)
        self.assertEqual(p["source_file"].read_bytes(), p["source"])
        self.assertEqual(p["key_file"].read_bytes(), b"key bytes")
        self.assertEqual(unrelated.read_bytes(), b"os source untouched\n")
        backups = list((self.apt / "atm-git-lfs-backups").glob("*/manifest.json"))
        self.assertEqual(len(backups), 1)
        self.assertFalse(json.loads(backups[0].read_text())[str(p["source_file"])]["existed"])
        self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)
        with patch.object(engine, "fetch", side_effect=self.downloaded), patch.object(engine, "dearmor", return_value=b"key bytes"):
            engine.configure(self.plan())
        self.assertEqual(len(list((self.apt / "atm-git-lfs-backups").glob("*/manifest.json"))), 1)

    def test_changed_source_since_plan_not_overwritten(self):
        p = self.plan()
        p["source_file"].write_text("concurrent edit\n")
        with patch.object(engine, "fetch", side_effect=self.downloaded), patch.object(engine, "dearmor", return_value=b"key bytes"):
            with self.assertRaises(ValueError):
                engine.configure(p)
        self.assertEqual(p["source_file"].read_text(), "concurrent edit\n")

    def test_unsupported_release_arch_does_not_write(self):
        with patch.object(engine, "fetch", return_value=b"Suite: noble\nArchitectures: arm64\nComponents: main\n"):
            with self.assertRaises(ValueError):
                engine.configure(self.plan())
        self.assertFalse(self.plan()["source_file"].exists())

    def test_install_simulation_blocks_removal_and_unrelated_upgrade(self):
        for output in ("Remv git [2.4]\n", "Inst libc6 [2.3] (2.4 Ubuntu [amd64])\n"):
            with self.subTest(output=output), patch.object(engine, "apt", return_value=output):
                with self.assertRaises(ValueError):
                    engine.simulate("install", "3.7.1")

    def test_install_allows_new_dependencies_and_lfs_upgrade(self):
        with patch.object(engine, "apt", return_value="Inst libfoo (1.0 Ubuntu [amd64])\nInst git-lfs [3.6.1] (3.7.1 Packagecloud [amd64])\n"):
            engine.simulate("install", "3.7.1")

    def test_release_can_advertise_an_architecture_without_lfs_packages(self):
        def download(url):
            if url.endswith("/Packages"):
                return b"Package: another-tool\nArchitecture: amd64\n\n"
            return self.downloaded(url)
        with patch.object(engine, "fetch", side_effect=download):
            with self.assertRaises(ValueError):
                engine.configure(self.plan())
        self.assertFalse(self.plan()["source_file"].exists())

    def test_remove_blocks_other_removals_or_new_installations(self):
        for output in ("Remv git-lfs [3.7]\nRemv git [2.4]\n", "Inst other (1.0 Ubuntu [amd64])\n"):
            with self.subTest(output=output), patch.object(engine, "apt", return_value=output):
                with self.assertRaises(ValueError):
                    engine.simulate("remove")

    def test_candidate_must_be_from_packagecloud(self):
        def fake(args, **kwargs):
            if "policy" in args:
                return "git-lfs:\n  Installed: (none)\n  Candidate: 3.7.1\n"
            return "git-lfs | 3.7.1 | http://archive.ubuntu.com/ubuntu noble/universe amd64 Packages\n"
        with patch.object(engine, "output", side_effect=fake):
            with self.assertRaises(ValueError):
                engine.candidate(self.plan())

    def test_package_failure_has_no_success_result(self):
        failure = subprocess.CompletedProcess([], 100, "held broken packages\n")
        with patch.object(engine.subprocess, "run", return_value=failure):
            with self.assertRaises(ValueError):
                engine.apt("--simulate", "install", "git-lfs", capture=True)

    def test_cancelled_transaction_does_not_install_after_repository_setup(self):
        with patch.object(engine.os, "geteuid", return_value=0), patch.object(engine, "configure"), \
             patch.object(engine, "candidate", return_value="3.7.1"), patch.object(engine, "installed", return_value=""), \
             patch.object(engine, "apt", return_value="") as run, patch("builtins.input", return_value=""):
            with self.assertRaises(ValueError):
                engine.execute("install", self.plan())
        self.assertFalse(any("-y" in call.args for call in run.call_args_list))

    def test_no_remove_transaction_when_already_absent(self):
        with patch.object(engine.os, "geteuid", return_value=0), patch.object(engine, "installed", return_value=""), \
             patch.object(engine, "apt") as run:
            engine.execute("remove")
        run.assert_not_called()

    def test_exact_package_remove_without_purge_or_autoremove(self):
        with patch.object(engine.os, "geteuid", return_value=0), patch.object(engine, "installed", side_effect=["3.7.1", ""]), \
             patch.object(engine, "apt", return_value="Remv git-lfs [3.7.1]\n") as run, patch("builtins.input", return_value="y"):
            engine.execute("remove")
        self.assertEqual(run.call_args.args, ("-y", "remove", "git-lfs"))
        self.assertEqual(run.call_count, 3)

    def test_packagecloud_candidate_accepts_only_expected_suite_and_arch(self):
        rows = ("git-lfs | 3.7.1 | https://packagecloud.io/github/git-lfs/ubuntu noble/main amd64 Packages\n",
                "git-lfs | 3.7.1 | https://packagecloud.io/github/git-lfs/ubuntu/ jammy/main amd64 Packages\n")
        for row in rows:
            with patch.object(engine, "output", side_effect=["Candidate: 3.7.1", row]):
                if "noble/main" in row:
                    self.assertEqual(engine.candidate(self.plan()), "3.7.1")
                else:
                    with self.assertRaises(ValueError):
                        engine.candidate(self.plan())

    def test_manual_system_binary_is_not_silently_adopted(self):
        binary = self.root / "git-lfs"
        binary.write_bytes(b"manual binary")
        with patch.object(engine, "output", return_value=""), patch.object(engine, "installed", return_value=""):
            with self.assertRaises(ValueError):
                engine.preflight(binary)
        self.assertEqual(binary.read_bytes(), b"manual binary")

    def test_unhealthy_dpkg_blocks_before_any_repository_change(self):
        with patch.object(engine, "output", return_value="packages are half configured"):
            with self.assertRaises(ValueError):
                engine.preflight(self.root / "absent")

    def test_verified_package_owns_the_system_binary(self):
        binary = self.root / "git-lfs"
        binary.write_bytes(b"managed")
        with patch.object(engine, "output", side_effect=["", f"git-lfs: {binary}"]), \
             patch.object(engine, "installed", return_value="3.7.1"):
            engine.preflight(binary)

    def test_failed_second_write_rolls_back_first_source_change(self):
        p = self.plan()
        write = engine.atomic_write
        def fail_key(path, data, mode):
            if path == p["key_file"]:
                raise OSError("read-only filesystem")
            return write(path, data, mode)
        with patch.object(engine, "fetch", side_effect=self.downloaded), patch.object(engine, "dearmor", return_value=b"key bytes"), \
             patch.object(engine, "atomic_write", side_effect=fail_key):
            with self.assertRaises(OSError):
                engine.configure(p)
        self.assertFalse(p["source_file"].exists())
        self.assertFalse(p["key_file"].exists())
        self.assertEqual(len(list((self.apt / "atm-git-lfs-backups").glob("*/manifest.json"))), 1)

    def test_dependency_plan_change_after_confirmation_is_not_executed(self):
        outputs = ["", "Inst git-lfs (3.7.1 Packagecloud [amd64])\n",
                   "Inst libnew (1.0 Ubuntu [amd64])\nInst git-lfs (3.7.1 Packagecloud [amd64])\n"]
        with patch.object(engine.os, "geteuid", return_value=0), patch.object(engine, "configure"), \
             patch.object(engine, "candidate", return_value="3.7.1"), patch.object(engine, "installed", return_value=""), \
             patch.object(engine, "apt", side_effect=outputs) as run, patch("builtins.input", return_value="y"):
            with self.assertRaises(ValueError):
                engine.execute("install", self.plan())
        self.assertFalse(any("-y" in call.args for call in run.call_args_list))

    def test_exact_package_version_is_installed_only_after_two_matching_simulations(self):
        transaction = "Inst git-lfs (3.7.1 Packagecloud [amd64])\nConf git-lfs (3.7.1 Packagecloud [amd64])\n"
        with patch.object(engine.os, "geteuid", return_value=0), patch.object(engine, "configure"), \
             patch.object(engine, "candidate", return_value="3.7.1"), patch.object(engine, "installed", side_effect=["", "3.7.1"]), \
             patch.object(engine, "apt", side_effect=["", transaction, transaction, ""]) as run, \
             patch.object(engine, "output", return_value="git-lfs/3.7.1"), patch("builtins.input", return_value="y"):
            engine.execute("install", self.plan())
        self.assertEqual(run.call_args.args, ("--no-remove", "-y", "install", "git-lfs=3.7.1"))

    def test_failed_apt_refresh_never_simulates_or_installs_packages(self):
        with patch.object(engine.os, "geteuid", return_value=0), patch.object(engine, "configure"), \
             patch.object(engine, "apt", side_effect=ValueError("offline")) as run:
            with self.assertRaises(ValueError):
                engine.execute("install", self.plan())
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args, ("-o", "APT::Update::Error-Mode=any", "update"))

    def test_existing_unwritable_key_does_not_prevent_source_rollback(self):
        p = self.plan()
        p["key_file"].parent.mkdir()
        p["key_file"].write_bytes(b"old key")
        p = self.plan()
        write = engine.atomic_write
        def fail_key(path, data, mode):
            if path == p["key_file"]:
                raise OSError("key filesystem refuses all writes")
            return write(path, data, mode)
        with patch.object(engine, "fetch", side_effect=self.downloaded), patch.object(engine, "dearmor", return_value=b"new key"), \
             patch.object(engine, "atomic_write", side_effect=fail_key):
            with self.assertRaises(OSError):
                engine.configure(p)
        self.assertFalse(p["source_file"].exists())
        self.assertEqual(p["key_file"].read_bytes(), b"old key")

    def test_madison_source_package_does_not_conflict_with_binary_candidate(self):
        rows = ("git-lfs | 3.7.1 | https://packagecloud.io/github/git-lfs/ubuntu noble/main amd64 Packages\n"
                "git-lfs | 3.7.1 | https://packagecloud.io/github/git-lfs/ubuntu noble/main Sources\n")
        with patch.object(engine, "output", side_effect=["Candidate: 3.7.1", rows]):
            self.assertEqual(engine.candidate(self.plan()), "3.7.1")


if __name__ == "__main__":
    unittest.main()

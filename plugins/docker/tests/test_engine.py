"""Repository repair in disposable fixtures only; apt, sudo and curl are mocked."""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HELPER = Path(__file__).resolve().parents[1] / "engine.py"
SPEC = importlib.util.spec_from_file_location("docker_engine", HELPER)
engine = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(engine)
KEY = b"-----BEGIN PGP PUBLIC KEY BLOCK-----\nfixture\n-----END PGP PUBLIC KEY BLOCK-----\n"
RELEASE = b"Suite: noble\nArchitectures: amd64 arm64 armhf s390x ppc64el\nComponents: stable test\n"


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="atm-docker-engine-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.os_release = self.root / "os-release"
        self.os_release.write_text('ID=zorin\nID_LIKE="ubuntu debian"\nVERSION_CODENAME=noble\nUBUNTU_CODENAME=noble\n')
        self.apt = self.root / "apt"
        (self.apt / "sources.list.d").mkdir(parents=True)
        (self.apt / "keyrings").mkdir()
        self.old = self.apt / "sources.list.d/docker.list"
        self.old.write_text("deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian trixie stable\n")
        self.source = self.apt / "sources.list.d/docker.sources"
        self.key = self.apt / "keyrings/docker.asc"
        self.key.write_bytes(KEY)
        (self.apt / "sources.list").write_text("deb http://archive.ubuntu.com/ubuntu noble main universe\n")
        self.fetch = mock.patch.object(engine, "fetch", side_effect=lambda url: KEY if url.endswith("/gpg") else RELEASE)
        self.fetch.start()
        self.addCleanup(self.fetch.stop)
        self.addCleanup(mock.patch.stopall)

    def plan(self, channel="stable", arch="amd64"):
        return engine.plan(channel, self.os_release, self.apt, arch)

    def configure(self):
        with contextlib.redirect_stdout(io.StringIO()):
            engine.configure(self.plan())

    def contents(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_zorin_and_ubuntu_derivatives_use_ubuntu_codename_not_debian(self):
        (self.root / "debian_version").write_text("trixie/sid")
        for identity in ("zorin", "linuxmint", "pop"):
            self.os_release.write_text(f'ID={identity}\nID_LIKE="ubuntu debian"\nVERSION_CODENAME=custom\nUBUNTU_CODENAME=noble\n')
            result = self.plan()
            self.assertEqual((result["repository"], result["suite"]), ("https://download.docker.com/linux/ubuntu", "noble"))

    def test_native_ubuntu_debian_and_architectures(self):
        for identity, suite in (("ubuntu", "noble"), ("debian", "trixie"), ("debian", "bookworm")):
            self.os_release.write_text(f"ID={identity}\nVERSION_CODENAME={suite}\n")
            for arch in ("amd64", "arm64", "armhf", "s390x", "ppc64el"):
                result = self.plan(arch=arch)
                self.assertEqual(result["suite"], suite)
                self.assertTrue(result["repository"].endswith("/" + identity))
                self.assertIn(f"Architectures: {arch}".encode(), result["source"])

    def test_unknown_derivatives_missing_codename_and_injection_refused(self):
        for text in ('ID=zorin\nVERSION_CODENAME=noble', 'ID=kali\nID_LIKE=debian\nVERSION_CODENAME=kali-rolling',
                     'ID=debian\nVERSION_CODENAME=testing', 'ID=ubuntu', 'ID=ubuntu\nVERSION_CODENAME="$(id)"'):
            self.os_release.write_text(text)
            with self.assertRaises(ValueError):
                self.plan()
        self.assertFalse((self.apt / "atm-docker-backups").exists())

    def test_invalid_channel_and_architecture_refused(self):
        with self.assertRaises(ValueError):
            self.plan(channel="stable;id")
        with self.assertRaises(ValueError):
            self.plan(arch="invalid")

    def test_plan_is_read_only_without_network_or_apt(self):
        before = self.contents()
        with mock.patch.object(engine, "fetch", side_effect=AssertionError("network")), \
                mock.patch.object(engine.subprocess, "run", side_effect=AssertionError("APT")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            engine.execute("plan", self.plan())
        result = json.loads(output.getvalue())
        self.assertEqual(result["suite"], "noble")
        self.assertEqual(self.contents(), before)

    def test_wrong_debian_list_migrates_with_backup_and_unrelated_sources_untouched(self):
        original = self.old.read_bytes()
        unrelated = (self.apt / "sources.list").read_bytes()
        self.configure()
        self.assertFalse(self.old.exists())
        self.assertIn(b"URIs: https://download.docker.com/linux/ubuntu\nSuites: noble", self.source.read_bytes())
        self.assertEqual((self.apt / "sources.list").read_bytes(), unrelated)
        folders = list((self.apt / "atm-docker-backups").iterdir())
        self.assertEqual(len(folders), 1)
        self.assertEqual((folders[0] / "docker.list").read_bytes(), original)
        records = json.loads((folders[0] / "manifest.json").read_text())
        self.assertFalse(records[str(self.source)]["existed"])
        self.assertEqual(folders[0].stat().st_mode & 0o777, 0o700)
        self.assertEqual((folders[0] / "docker.list").stat().st_mode & 0o777, 0o600)
        self.configure()
        self.assertEqual(list((self.apt / "atm-docker-backups").iterdir()), folders)

    def test_sources_format_and_duplicate_canonical_files_consolidated(self):
        old_source = "Types: deb\nURIs: https://download.docker.com/linux/debian\nSuites: trixie\nComponents: stable\n"
        self.source.write_text(old_source)
        self.configure()
        self.assertFalse(self.old.exists())
        folder = next((self.apt / "atm-docker-backups").iterdir())
        self.assertEqual((folder / "docker.sources").read_text(), old_source)

    def test_mixed_or_custom_canonical_files_refused(self):
        for text in ("deb https://example.com/ubuntu noble main\n", self.old.read_text() + "deb http://archive.ubuntu.com/ubuntu noble main\n"):
            self.old.write_text(text)
            with self.assertRaises(ValueError):
                self.plan()
        self.old.unlink()
        for text in ("Types: deb\nURIs: https://example.com/repo\n", "Types: deb\nURIs: https://download.docker.com/linux/ubuntu\nCustom: keep\n"):
            self.source.write_text(text)
            with self.assertRaises(ValueError):
                self.plan()

    def test_additional_docker_references_and_symlinks_refused(self):
        extra = self.apt / "sources.list.d/other.list"
        extra.write_bytes(self.old.read_bytes())
        with self.assertRaisesRegex(ValueError, "other.list"):
            self.plan()
        extra.unlink()
        extra.symlink_to(self.old)
        with self.assertRaises(ValueError):
            self.plan()
        extra.unlink()
        self.source.symlink_to(self.old)
        with self.assertRaises(ValueError):
            self.plan()

    def test_download_errors_and_wrong_release_leave_files_unchanged(self):
        before = self.contents()
        for data in (b"Suite: trixie\nArchitectures: amd64\nComponents: stable\n", b"<html>Error</html>"):
            with mock.patch.object(engine, "fetch", return_value=data):
                with self.assertRaises(ValueError):
                    engine.configure(self.plan())
            self.assertEqual(self.contents(), before)
        with mock.patch.object(engine, "fetch", side_effect=[RELEASE, b"not a key"]):
            with self.assertRaises(ValueError):
                engine.configure(self.plan())
        self.assertEqual(self.contents(), before)

    def test_midwrite_failure_restores_original_files(self):
        before = self.contents()
        real = engine.atomic_write
        def fail(path, content, mode):
            if path == self.source:
                raise OSError("fixture disk failure")
            real(path, content, mode)
        with mock.patch.object(engine, "atomic_write", side_effect=fail), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(OSError, "fixture disk failure"):
                engine.configure(self.plan())
        for path, content in before.items():
            self.assertEqual((self.root / path).read_bytes(), content)
        self.assertFalse(self.source.exists())

    def test_files_changed_after_preview_refused(self):
        current = self.plan()
        self.old.write_text(self.old.read_text() + "# changed\n")
        before = self.contents()
        with self.assertRaises(ValueError):
            engine.configure(current)
        self.assertEqual(self.contents(), before)

    def test_apt_failure_details_visible_and_install_not_attempted(self):
        failure = subprocess.CompletedProcess([], 100, "containerd.io : Depends: libseccomp2 (>= 2.6.0)\n")
        with mock.patch.object(engine.subprocess, "run", return_value=failure) as run, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaisesRegex(ValueError, "100"):
                engine.simulate()
        self.assertIn("libseccomp2", output.getvalue())
        self.assertIn("--simulate", run.call_args.args[0])
        self.assertIn("--no-remove", run.call_args.args[0])

    def test_removal_plan_is_refused_even_on_zero_exit(self):
        result = subprocess.CompletedProcess([], 0, "Remv containerd [1.2.3]\n")
        with mock.patch.object(engine.subprocess, "run", return_value=result), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "removals"):
                engine.simulate()

    def test_prepare_update_failure_keeps_backup_and_skips_simulation(self):
        current = self.plan()
        with mock.patch.object(engine.os, "geteuid", return_value=0), mock.patch.object(engine, "configure") as configure, \
                mock.patch.object(engine, "apt_command", side_effect=ValueError("update failed")) as apt, \
                mock.patch.object(engine, "simulate") as simulate:
            with self.assertRaisesRegex(ValueError, "update failed"):
                engine.execute("prepare", current)
        configure.assert_called_once_with(current)
        apt.assert_called_once_with("-o", "APT::Update::Error-Mode=any", "update")
        simulate.assert_not_called()

    def test_install_requires_prepared_repository_and_simulates_before_no_remove_install(self):
        with mock.patch.object(engine.os, "geteuid", return_value=0), mock.patch.object(engine, "apt_command") as apt:
            with self.assertRaises(ValueError):
                engine.execute("install", self.plan())
            apt.assert_not_called()
        self.configure()
        with mock.patch.object(engine.os, "geteuid", return_value=0), mock.patch.object(engine, "apt_command", return_value="") as apt:
            engine.execute("install", self.plan())
        self.assertEqual(apt.call_args_list, [mock.call("--simulate", "--no-remove", "install", *engine.PACKAGES, capture=True),
                                             mock.call("--no-remove", "-y", "install", *engine.PACKAGES)])
        self.assertNotIn("docker-model-plugin", engine.PACKAGES)

    def test_write_actions_require_root_but_plan_does_not(self):
        with mock.patch.object(engine.os, "geteuid", return_value=12345), mock.patch.object(engine, "configure") as configure:
            with self.assertRaises(ValueError):
                engine.execute("prepare", self.plan())
            configure.assert_not_called()

    def test_actual_atm_cli_engine_dry_run_does_not_execute_privileged_actions(self):
        repo = HELPER.parents[2]
        home, tools = self.root / "home", self.root / "tools"
        home.mkdir()
        tools.mkdir()
        for name in ("apt-get", "curl", "sudo", "systemctl", "docker"):
            path = tools / name
            path.write_text("#!/bin/bash\nprintf 'UNEXPECTED_COMMAND\\n' >&2\nexit 99\n")
            path.chmod(0o700)
        python = tools / "python3"
        python.write_text('#!/bin/bash\nif [[ "${2:-}" == */docker/engine.py ]]; then\n'
                          '  [[ "${3:-}" == plan ]] || exit 99\n'
                          '  printf \'{"suite":"noble"}\\n\'\n'
                          'else\n  exec ' + shlex.quote(sys.executable) + ' "$@"\nfi\n')
        python.chmod(0o700)
        env = {k: v for k, v in os.environ.items() if not k.startswith("ATM_")}
        env.update(HOME=str(home), ATM_APPS_DIR=str(home / "Apps"), ATM_LANG="en-us",
                   ATM_CONFIG_DIR=str(self.root / "config"), ATM_CACHE_DIR=str(self.root / "cache"),
                   ATM_STATE_DIR=str(self.root / "state"), TERM="xterm", PATH=str(tools) + os.pathsep + os.defpath)
        before = self.contents()
        result = subprocess.run(["bash", str(repo / "bin/atm"), "--dry-run", "install", "docker"],
                                env=env, input="", capture_output=True, text=True, timeout=30, cwd=repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("prepare --channel stable", result.stdout)
        self.assertIn("install --channel stable", result.stdout)
        self.assertNotIn("UNEXPECTED_COMMAND", result.stdout + result.stderr)
        self.assertEqual(self.contents(), before)


if __name__ == "__main__":
    unittest.main()

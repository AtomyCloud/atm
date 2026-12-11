import os
from pathlib import Path
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[3]


class MenuTests(unittest.TestCase):
    def run_shell(self, body, data=""):
        with tempfile.TemporaryDirectory() as home:
            script = '''set -Eeuo pipefail
ATM_HOME="$1" ATM_LANG=en-us ATM_DRY_RUN=1
source "$ATM_HOME/lib/atm_core.sh"
atm_core_source_libs
source "$ATM_LANG_DIR/en-us.lang"
atm_plugin_arrays_init
atm_plugin_load_metadata "$ATM_PLUGIN_DIR/git"
atm_prompt_continue() { :; }
python3() { printf 'UNEXPECTED_PYTHON\\n'; return 91; }
sudo() { printf 'UNEXPECTED_SUDO\\n'; return 92; }
curl() { printf 'UNEXPECTED_NETWORK\\n'; return 93; }
git() { printf 'UNEXPECTED_VERSION\\n'; return 94; }
atm_git_version() { printf 'UNEXPECTED_VERSION\\n'; return 95; }
''' + body
            env = {k: v for k, v in os.environ.items() if not k.startswith("ATM_")}
            env.update(HOME=home, TERM="dumb", PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run(["bash", "-c", script, "test", str(REPO)], input=data,
                                    env=env, text=True, capture_output=True, timeout=10)
            self.assertEqual(list(Path(home).iterdir()), [])
            return result

    def test_menu_routes_install_and_remove_and_returns_from_submenu(self):
        result = self.run_shell("atm_git_menu", "1\n1\n2\nb\nq\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Dry-run: configure Packagecloud", result.stdout)
        self.assertIn("Dry-run: simulate/remove", result.stdout)
        self.assertNotIn("UNEXPECTED_", result.stdout + result.stderr)

    def test_eof_and_invalid_choice_do_not_execute_actions(self):
        for data in ("", "1\n", "bad\nq\n"):
            result = self.run_shell("atm_git_menu", data)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("UNEXPECTED_", result.stdout + result.stderr)

    def test_cli_routes_share_dry_run_and_reject_unknown_arguments(self):
        for action in ("install", "remove", "uninstall"):
            result = self.run_shell(f'"${{ATM_PLUGIN_{action.upper()}_FUNC[git]}}"')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Dry-run:", result.stdout)
            self.assertNotIn("UNEXPECTED_", result.stdout + result.stderr)
        result = self.run_shell("atm_git_install --force")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Dry-run:", result.stdout)

    def test_real_cli_dry_run_routes_have_no_home_writes(self):
        for args in (("install", "git"), ("remove", "git", "lfs"), ("uninstall", "git")):
            with tempfile.TemporaryDirectory() as home:
                env = {k: v for k, v in os.environ.items() if not k.startswith("ATM_") and not k.startswith("XDG_")}
                env.update(HOME=home, ATM_LANG="en-us", TERM="dumb", PYTHONDONTWRITEBYTECODE="1")
                result = subprocess.run(["bash", str(REPO / "bin/atm"), "--dry-run", *args],
                                        env=env, text=True, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("Dry-run:", result.stdout)
                self.assertEqual(list(Path(home).iterdir()), [])

    def test_cancelled_install_does_not_elevate_or_activate(self):
        body = '''ATM_DRY_RUN=0
atm_git_require() { :; }
atm_git_packages() { :; }
atm_git_status() { :; }
atm_git_config() { [[ "$1" == check ]]; }
atm_git_elevated() { printf 'UNEXPECTED_ELEVATION\\n'; return 97; }
atm_git_install
'''
        for answer in ("", "n\n"):
            result = self.run_shell(body, answer)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("UNEXPECTED_", result.stdout + result.stderr)

    def test_package_failure_never_activates_or_reports_install_success(self):
        body = '''ATM_DRY_RUN=0
atm_git_require() { :; }
atm_git_packages() { :; }
atm_git_status() { :; }
atm_git_config() { [[ "$1" == check ]] || printf 'UNEXPECTED_ACTIVATE\\n'; }
atm_git_elevated() { return 100; }
if atm_git_install; then exit 90; fi
'''
        result = self.run_shell(body, "y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("UNEXPECTED_", result.stdout + result.stderr)
        self.assertNotIn("package verified", result.stdout)

    def test_config_failure_reports_partial_completion(self):
        body = '''ATM_DRY_RUN=0
atm_git_require() { :; }
atm_git_packages() { :; }
atm_git_status() { :; }
atm_git_config() { [[ "$1" == check ]]; }
atm_git_elevated() { :; }
atm_git_version() { :; }
if atm_git_install; then exit 90; fi
'''
        result = self.run_shell(body, "y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("completion is partial", result.stderr)
        self.assertNotIn("package verified", result.stdout)

    def test_remove_preserves_filters_unless_separately_confirmed(self):
        body = '''ATM_DRY_RUN=0
atm_git_require() { :; }
atm_git_status() { :; }
atm_git_elevated() { [[ "$1" == remove ]]; }
atm_git_config() { printf 'CLEANUP_REQUESTED\\n'; }
atm_git_remove
'''
        preserved = self.run_shell(body, "y\nn\n")
        cleaned = self.run_shell(body, "y\ny\n")
        self.assertEqual(preserved.returncode, 0, preserved.stderr)
        self.assertEqual(cleaned.returncode, 0, cleaned.stderr)
        self.assertNotIn("CLEANUP_REQUESTED", preserved.stdout)
        self.assertIn("CLEANUP_REQUESTED", cleaned.stdout)

    def test_failed_sudo_validation_does_not_run_elevated_helper(self):
        body = '''ATM_DRY_RUN=0
sudo() { if [[ "$1" == --validate ]]; then return 1; fi; printf 'UNEXPECTED_SUDO_EXEC\\n'; }
if atm_git_elevated install; then exit 90; fi
'''
        result = self.run_shell(body)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("UNEXPECTED_", result.stdout + result.stderr)

    def test_removal_does_not_require_download_tools(self):
        body = '''ATM_DRY_RUN=0
unset SUDO_USER
unset -f git
atm_git_has_system_command() { case "$1" in curl|gpg) return 1;; *) return 0;; esac; }
atm_git_require remove
if atm_git_require install; then exit 90; fi
'''
        result = self.run_shell(body)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()

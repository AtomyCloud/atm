#!/usr/bin/env python3
"""Conservative, ordinary-user ownership of global Git LFS filter keys only.

No package operations, repository access, hooks, sudo, or blanket uninstall.
ValueError arguments are locale keys; translator initialization is CLI-only.
"""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
import tempfile
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
from atm_plugin_i18n import translator


PREFIX = "ATM_PLUGIN_GIT_CONFIG_"
DEFAULT_MESSAGES = {
    "READY": "Git LFS global configuration checks passed.",
    "ACTIVATED": "Git LFS global configuration activated; private ownership records were saved.",
    "CLEANED": "Unchanged ATM-owned Git LFS configuration was removed; a private snapshot was saved.",
    "UNCHANGED": "No Git LFS configuration changes were needed.",
    "USER": "Run Git LFS configuration as the ordinary account, without root or sudo.",
    "HOME": "HOME must match the current account's home directory.",
    "ENV": "Git environment overrides are not supported; clear them before continuing.",
    "PATH": "An unsafe configuration or state path requires manual review.",
    "CONFLICT": "Existing Git LFS filter settings are custom or ambiguous; review them manually.",
    "INCLUDES": "Conditional, cyclic, or unsupported Git includes require manual review.",
    "PROCESS": "A Git configuration subprocess failed; activation was not completed.",
    "VERIFY": "Git LFS produced unexpected configuration; no staged changes were published.",
    "CHANGED": "Configuration changed or ATM-owned values no longer match; no changes were published.",
    "STATE": "The Git LFS ownership record or backup is invalid; manual review is required.",
    "PENDING": "An incomplete Git LFS configuration transaction requires manual review.",
    "TRANSACTION": "Git LFS configuration publication did not complete; inspect the private pending record before retrying.",
    "BINARY": "A trusted system Git or Git LFS executable is unavailable.",
    "BUSY": "Git configuration is locked by another operation; retry after it finishes.",
    "IO": "Git LFS configuration could not be read or written.",
    "USAGE": "Usage: python3 config_state.py check | activate | cleanup",
}
FILTERS = {
    "filter.lfs.clean": "git-lfs clean -- %f",
    "filter.lfs.smudge": "git-lfs smudge -- %f",
    "filter.lfs.process": "git-lfs filter-process",
    "filter.lfs.required": "true",
}
MAX_FILE = 2 * 1024 * 1024
SYSTEM_CONFIG = Path("/etc/gitconfig")
HARMLESS_GIT_ENV = {"GIT_PAGER", "GIT_EDITOR", "GIT_SEQUENCE_EDITOR", "GIT_OPTIONAL_LOCKS"}


def fail(code):
    raise ValueError(PREFIX + code)


def identity(info):
    # Access time may change because of this read, without any external edit.
    return (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_gid,
            info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def directory(path, create=False, private=False):
    """Walk using directory descriptors: never follow a linked component."""
    path = Path(path)
    if not path.is_absolute() or path.anchor != "/":
        fail("PATH")
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for component in path.parts[1:]:
            if create:
                try:
                    os.mkdir(component, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            sticky_root = info.st_uid == 0 and info.st_mode & stat.S_ISVTX
            if info.st_uid not in (0, os.getuid()) or (info.st_mode & 0o022 and not sticky_root):
                fail("PATH")
        info = os.fstat(fd)
        if private and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            fail("PATH")
        yield fd
    except (NotADirectoryError, PermissionError):
        fail("PATH")
    finally:
        os.close(fd)


def read_file(path, private=False, allow_root=False):
    """Return bytes, permission mode, and an identity/change token, or absence."""
    try:
        with directory(path.parent) as parent:
            info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid not in ((0, os.getuid()) if allow_root else (os.getuid(),))
                    or info.st_mode & 0o022
                    or info.st_mode & 0o7000 or info.st_size > MAX_FILE
                    or (private and info.st_mode & 0o077)):
                fail("PATH")
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as source:
                opened = os.fstat(source.fileno())
                if identity(opened) != identity(info):
                    fail("CHANGED")
                content = source.read(MAX_FILE + 1)
                if len(content) > MAX_FILE or identity(os.fstat(source.fileno())) != identity(opened):
                    fail("CHANGED")
            return content, stat.S_IMODE(info.st_mode), identity(info)
    except FileNotFoundError:
        return None, None, None


def atomic_write(path, content, mode=0o600, expected=None):
    with directory(path.parent) as parent:
        name = ".atm-git-" + uuid.uuid4().hex
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "wb") as output:
                os.fchmod(output.fileno(), mode)
                output.write(content)
                output.flush()
                os.fsync(output.fileno())
            current = read_file(path)
            if expected is not None and current != expected:
                fail("CHANGED")
            os.replace(name, path.name, src_dir_fd=parent, dst_dir_fd=parent)
            os.fsync(parent)
        finally:
            try:
                os.unlink(name, dir_fd=parent)
            except FileNotFoundError:
                pass


def delete_file(path, expected):
    with directory(path.parent) as parent:
        if read_file(path) != expected:
            fail("CHANGED")
        os.unlink(path.name, dir_fd=parent)
        os.fsync(parent)


@contextmanager
def lock(path):
    with directory(path.parent) as parent:
        try:
            fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        except FileExistsError:
            fail("BUSY")
        os.close(fd)
        try:
            yield
        finally:
            os.unlink(path.name, dir_fd=parent)


def trusted_binary(name):
    path = Path("/usr/bin") / name
    try:
        with directory(path.parent) as parent:
            info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                    or info.st_mode & 0o022 or not info.st_mode & 0o111):
                fail("BINARY")
    except OSError:
        fail("BINARY")
    return str(path)


def digest(content):
    return hashlib.sha256(content or b"").hexdigest()


class ConfigState:
    def __init__(self):
        env = os.environ
        if (os.getuid() == 0 or os.geteuid() != os.getuid() or os.getegid() != os.getgid()
                or any(key.startswith("SUDO_") or key in ("DOAS_USER", "PKEXEC_UID") for key in env)):
            fail("USER")
        try:
            actual_home = pwd.getpwuid(os.getuid()).pw_dir
        except KeyError:
            fail("HOME")
        if env.get("HOME") != actual_home or not Path(actual_home).is_absolute():
            fail("HOME")
        if any(key.startswith("GIT_") and key not in HARMLESS_GIT_ENV for key in env):
            fail("ENV")
        self.home = Path(actual_home)
        with directory(self.home):
            pass
        xdg_config = Path(env.get("XDG_CONFIG_HOME") or self.home / ".config")
        xdg_state = Path(env.get("XDG_STATE_HOME") or self.home / ".local/state")
        if (not xdg_config.is_absolute() or not xdg_state.is_absolute()
                or ".." in xdg_config.parts or ".." in xdg_state.parts or ".." in self.home.parts):
            fail("PATH")
        self.roots = (xdg_config / "git/config", self.home / ".gitconfig")
        self.state = xdg_state / "atm/git-lfs"
        self.receipt_path = self.state / "receipt.json"
        self.git = trusted_binary("git")
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "LC_ALL": "C",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}

    def run(self, args, *, content=None, env=None, cwd="/"):
        try:
            result = subprocess.run(args, input=content, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    env=env or self.env, cwd=cwd, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError):
            fail("PROCESS")
        if result.returncode:
            fail("PROCESS")
        return result.stdout

    def parse(self, content):
        output = self.run([self.git, "config", "--file", "-", "--no-includes", "--null", "--list"],
                          content=content or b"")
        entries = []
        for record in output.split(b"\0"):
            if record:
                key, separator, value = record.partition(b"\n")
                entries.append((key.decode("utf-8", "surrogateescape"),
                                value.decode("utf-8", "surrogateescape") if separator else None))
        return entries

    def remember(self, path, private=False, system=False):
        snapshot = read_file(path, private, allow_root=system)
        if system:
            self.system_paths.add(path)
        if path in self.snapshots and self.snapshots[path] != snapshot:
            fail("CHANGED")
        self.snapshots[path] = snapshot
        return snapshot

    def included(self, path, stack=(), system=False):
        if path in stack or len(stack) >= 10 or len(self.snapshots) >= 64:
            fail("INCLUDES")
        content = self.remember(path, system=system)[0]
        entries = []
        for key, value in self.parse(content):
            if key.lower().startswith("includeif."):
                fail("INCLUDES")
            if key != "include.path":
                entries.append((key, value, str(path)))
                continue
            if not value or value.startswith("%(prefix)") or (value.startswith("~") and not value.startswith("~/")):
                fail("INCLUDES")
            child = self.home / value[2:] if value.startswith("~/") else path.parent / value
            # Validate the unnormalized parent as well, including any '..' traversal.
            try:
                with directory(child.parent):
                    pass
            except FileNotFoundError:
                if ".." in child.parts:
                    fail("INCLUDES")
            child = Path(os.path.abspath(child))
            entries.extend(self.included(child, (*stack, path), system=system))
        return entries

    def load_receipt(self):
        raw = self.remember(self.receipt_path, private=True)[0]
        if raw is None:
            return None
        try:
            record = json.loads(raw)
            if not isinstance(record, dict):
                fail("STATE")
            if record.get("phase") == "pending":
                fail("PENDING")
            if (record["version"] != 1 or record["uid"] != os.getuid() or record["home"] != str(self.home)
                    or record["phase"] not in ("active", "cleaned") or not isinstance(record["owned"], dict)
                    or any(k not in FILTERS or FILTERS[k] != v for k, v in record["owned"].items())
                    or (record["phase"] == "active" and not record["owned"])
                    or (record["phase"] == "cleaned" and record["owned"])):
                fail("STATE")
            original = record["original"]
            if (not isinstance(original["backup"], str)
                    or not re.fullmatch(r"activation-[0-9a-f]{32}/before", original["backup"])
                    or type(original["existed"]) is not bool or type(original["mode"]) is not int
                    or original["mode"] & ~0o755 or original["mode"] & 0o022
                    or not re.fullmatch(r"[0-9a-f]{64}", record["after_sha256"])):
                fail("STATE")
            backup = self.state / original["backup"]
            with directory(backup.parent, private=True):
                pass
            data = self.remember(backup, private=True)[0]
            if data is None or digest(data) != original["sha256"] or (not original["existed"] and data):
                fail("STATE")
            if any(k in record["owned"] for k, _ in self.parse(data)):
                fail("STATE")
            if record["phase"] == "active" and record["target"] != str(self.target):
                fail("CHANGED")
            return record
        except (KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError, FileNotFoundError):
            fail("STATE")

    def inspect(self):
        self.snapshots = {}
        self.system_paths = set()
        try:
            with directory(self.state, private=True):
                pass
        except FileNotFoundError:
            pass
        entries = self.included(SYSTEM_CONFIG, system=True)
        entries.extend(entry for path in self.roots for entry in self.included(path))
        xdg, primary = self.roots
        self.target = primary if self.snapshots[primary][0] is not None or self.snapshots[xdg][0] is None else xdg
        for path in self.snapshots:
            if (path == self.state or self.state in path.parents or path in self.state.parents
                    or path == self.target.with_name(self.target.name + ".lock")):
                fail("PATH")
        self.receipt = self.load_receipt()
        values = {}
        for key, value, origin in entries:
            values.setdefault(key, []).append((value, origin))
        if self.receipt and self.receipt["phase"] == "active":
            for key, value in self.receipt["owned"].items():
                if values.get(key) != [(value, str(self.target))]:
                    fail("CHANGED")
        for key, items in values.items():
            if key.startswith("filter.lfs.") and (key not in FILTERS or len(items) != 1 or items[0][0] != FILTERS[key]):
                fail("CONFLICT")
        self.missing = [key for key in FILTERS if key not in values]
        return self.missing

    def check(self):
        """Read only; return the canonical filter keys that are absent globally."""
        return self.inspect()

    def unchanged(self):
        for path, before in self.snapshots.items():
            if read_file(path, allow_root=path in self.system_paths) != before:
                fail("CHANGED")

    def snapshot(self, action):
        folder = self.state / (action + "-" + uuid.uuid4().hex)
        with directory(folder, create=True, private=True):
            pass
        before, mode, _ = self.snapshots[self.target]
        atomic_write(folder / "before", before or b"")
        if self.receipt:
            atomic_write(folder / "receipt.json", json.dumps(self.receipt, indent=2).encode() + b"\n")
        return {"backup": str((folder / "before").relative_to(self.state)), "existed": before is not None,
                "mode": mode if mode is not None else 0o600, "sha256": digest(before)}

    def publish(self, content, mode, record):
        self.unchanged()
        pending = {**record, "phase": "pending", "intended_phase": record["phase"],
                   "before_sha256": digest(self.snapshots[self.target][0])}
        try:
            atomic_write(self.receipt_path, json.dumps(pending, indent=2).encode() + b"\n")
            self.snapshots[self.receipt_path] = read_file(self.receipt_path, private=True)
            self.unchanged()
            if content is None:
                delete_file(self.target, self.snapshots[self.target])
            else:
                atomic_write(self.target, content, mode, expected=self.snapshots[self.target])
            atomic_write(self.receipt_path, json.dumps(record, indent=2).encode() + b"\n")
        except (OSError, ValueError):
            fail("TRANSACTION")

    @contextmanager
    def transaction(self):
        with directory(self.state, create=True, private=True):
            pass
        with lock(self.state / "operation.lock"), lock(self.target.with_name(self.target.name + ".lock")):
            self.unchanged()
            # Fixed temporary root, private directory, and a discovery ceiling keep
            # Git LFS outside repositories even when HOME/state are inside one.
            with tempfile.TemporaryDirectory(prefix="atm-git-lfs-", dir="/tmp") as work:
                yield Path(work)

    def activate(self):
        """Stage LFS install, then publish only verified, previously absent keys."""
        if not self.inspect():
            return False
        if self.receipt and self.receipt["phase"] == "active":
            fail("CHANGED")
        lfs = trusted_binary("git-lfs")
        with self.transaction() as work:
            staged = work / "lfs-config"
            atomic_write(staged, b"")
            env = {**self.env, "HOME": str(work), "XDG_CONFIG_HOME": str(work),
                   "GIT_CONFIG_GLOBAL": str(staged), "GIT_CEILING_DIRECTORIES": "/tmp"}
            self.run([lfs, "install", "--skip-repo"], env=env, cwd=str(work))
            installed = self.parse(read_file(staged, private=True)[0])
            if len(installed) != len(FILTERS) or dict(installed) != FILTERS:
                fail("VERIFY")
            before, mode, _ = self.snapshots[self.target]
            candidate = work / "candidate"
            atomic_write(candidate, before or b"")
            owned = {key: FILTERS[key] for key in self.missing}
            for key, value in owned.items():
                self.run([self.git, "config", "--file", str(candidate), "--add", key, value])
            content = read_file(candidate, private=True)[0]
            expected = self.parse(before) + list(owned.items())
            if sorted(self.parse(content), key=repr) != sorted(expected, key=repr):
                fail("VERIFY")
            self.unchanged()
            original = self.snapshot("activation")
            record = {"version": 1, "uid": os.getuid(), "home": str(self.home), "target": str(self.target),
                      "phase": "active", "owned": owned, "original": original, "after_sha256": digest(content),
                      "snapshot": original["backup"]}
            self.publish(content, mode if mode is not None else 0o600, record)
        return True

    def cleanup(self):
        """Only after caller consent: remove unchanged, receipt-owned keys."""
        self.inspect()
        if not self.receipt or self.receipt["phase"] != "active":
            return False
        with self.transaction() as work:
            before, mode, _ = self.snapshots[self.target]
            original = self.receipt["original"]
            if digest(before) == self.receipt["after_sha256"] and mode == original["mode"]:
                content = self.snapshots[self.state / original["backup"]][0] if original["existed"] else None
            else:
                candidate = work / "candidate"
                atomic_write(candidate, before)
                for key in self.receipt["owned"]:
                    self.run([self.git, "config", "--file", str(candidate), "--unset-all", key])
                content = read_file(candidate, private=True)[0]
                expected = [(k, v) for k, v in self.parse(before) if k not in self.receipt["owned"]]
                if self.parse(content) != expected:
                    fail("VERIFY")
            self.unchanged()
            snapshot = self.snapshot("cleanup")
            record = {**self.receipt, "phase": "cleaned", "owned": {}, "snapshot": snapshot["backup"],
                      "after_sha256": digest(content), "snapshot_mode": mode}
            self.publish(content, mode, record)
        return True


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        translate = translator(__file__)
    except (OSError, ValueError):
        translate = lambda key: DEFAULT_MESSAGES.get(key.removeprefix(PREFIX), key)

    def message(code):
        key = PREFIX + code
        text = translate(key)
        return DEFAULT_MESSAGES[code] if text == f"[missing:{key}]" else text

    if len(argv) != 1 or argv[0] not in ("check", "activate", "cleanup"):
        print(message("USAGE"), file=sys.stderr)
        return 2
    try:
        helper = ConfigState()
        result = getattr(helper, argv[0])()
        code = "READY" if argv[0] == "check" else (
            {"activate": "ACTIVATED", "cleanup": "CLEANED"}[argv[0]] if result else "UNCHANGED")
        print(message(code))
        return 0
    except (ValueError, OSError) as exc:
        code = str(exc).removeprefix(PREFIX) if isinstance(exc, ValueError) else "IO"
        print(message(code if code in DEFAULT_MESSAGES else "IO"), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

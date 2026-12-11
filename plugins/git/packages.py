#!/usr/bin/env python3
"""Plugin-owned Packagecloud APT setup. No downloaded shell execution."""

import argparse
from datetime import datetime, timezone
from email.parser import Parser
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
from atm_plugin_i18n import translator

MAX_FILE = 2 * 1024 * 1024
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "DEBIAN_FRONTEND": "noninteractive"}


def tr(key, **values):
    return translator(__file__)("ATM_PLUGIN_GIT_" + key, **values)


def output(args):
    return subprocess.check_output(args, env=ENV, text=True).strip()


def distribution(path):
    values = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, separator, raw = line.partition("=")
        words = shlex.split(raw, comments=True)
        if not separator or len(words) > 1:
            raise ValueError(tr("PLATFORM"))
        values[key] = words[0] if words else ""
    identity = values.get("ID", "")
    if identity == "ubuntu":
        family, suite = "ubuntu", values.get("UBUNTU_CODENAME") or values.get("VERSION_CODENAME", "")
    elif identity == "zorin" or "ubuntu" in values.get("ID_LIKE", "").split():
        family, suite = "ubuntu", values.get("UBUNTU_CODENAME", "")
    elif identity == "debian":
        family, suite = "debian", values.get("VERSION_CODENAME", "")
    else:
        raise ValueError(tr("PLATFORM"))
    if not re.fullmatch(r"[a-z][a-z0-9-]*", suite) or suite in ("sid", "testing", "unstable"):
        raise ValueError(tr("PLATFORM"))
    return family, suite


def safe_path(path):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError(tr("REVIEW", path=path))


def read_file(path):
    safe_path(path)
    if not path.exists():
        return None
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_FILE:
        raise ValueError(tr("REVIEW", path=path))
    return path.read_bytes()


def plan(os_release=Path("/etc/os-release"), apt=Path("/etc/apt"), arch=None):
    family, suite = distribution(os_release)
    arch = arch or output(["/usr/bin/dpkg", "--print-architecture"])
    if arch not in ("amd64", "arm64", "armhf", "i386"):
        raise ValueError(tr("PLATFORM"))
    uri = f"https://packagecloud.io/github/git-lfs/{family}/"
    source_file = apt / "sources.list.d/github_git-lfs.list"
    key_file = apt / "keyrings/github_git-lfs-archive-keyring.gpg"
    for path in (apt / "sources.list.d", apt / "keyrings", apt / "atm-git-lfs-backups"):
        safe_path(path)
    previous = {p: read_file(p) for p in (source_file, key_file)}
    source = f"deb [signed-by={key_file}] {uri} {suite} main\n".encode()
    if previous[source_file] is not None:
        rows = [shlex.split(line, comments=True) for line in previous[source_file].decode().splitlines()]
        rows = [row for row in rows if row]
        expected = [f"[signed-by={key_file}]", uri, suite, "main"]
        if not rows or not any(r[0] == "deb" for r in rows) or any(r[0] not in ("deb", "deb-src") or r[1:] != expected for r in rows):
            raise ValueError(tr("REVIEW", path=source_file))
        source = previous[source_file]
    others = [apt / "sources.list", *(apt / "sources.list.d").glob("*.list"), *(apt / "sources.list.d").glob("*.sources")]
    for path in others:
        if path == source_file:
            continue
        content = read_file(path)
        if content and any("packagecloud.io/github/git-lfs" in line for line in content.decode().splitlines()
                           if not line.lstrip().startswith("#")):
            raise ValueError(tr("REVIEW", path=path))
    old_key = apt / "trusted.gpg.d/github_git-lfs.gpg"
    if read_file(old_key) is not None:
        raise ValueError(tr("REVIEW", path=old_key))
    return dict(family=family, suite=suite, arch=arch, uri=uri, source=source,
                source_file=source_file, key_file=key_file, previous=previous, apt=apt)


def atomic_write(path, data, mode):
    safe_path(path)
    fd, name = tempfile.mkstemp(prefix=".atm-git-lfs-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def fetch(url):
    result = subprocess.run(["/usr/bin/curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                             "--connect-timeout", "10", "--max-time", "60", "--max-filesize", str(MAX_FILE), url],
                            env=ENV, stdout=subprocess.PIPE, check=True)
    if not result.stdout or len(result.stdout) > MAX_FILE:
        raise ValueError(tr("DOWNLOAD_INVALID"))
    return result.stdout


def dearmor(key):
    if not key.strip().startswith(b"-----BEGIN PGP PUBLIC KEY BLOCK-----") or not key.strip().endswith(b"-----END PGP PUBLIC KEY BLOCK-----"):
        raise ValueError(tr("DOWNLOAD_INVALID"))
    with tempfile.TemporaryDirectory(prefix="atm-git-lfs-key-") as directory:
        command = ["/usr/bin/gpg", "--batch", "--no-options", "--homedir", directory]
        subprocess.run([*command, "--show-keys"], input=key, env=ENV, stdout=subprocess.DEVNULL, check=True)
        return subprocess.run([*command, "--dearmor"], input=key, env=ENV, stdout=subprocess.PIPE, check=True).stdout


def configure(current):
    release = Parser().parsestr(fetch(f"{current['uri']}dists/{current['suite']}/Release").decode())
    if (release.get("Codename", release.get("Suite")) != current["suite"]
            or current["arch"] not in release.get("Architectures", "").split()
            or "main" not in release.get("Components", "").split()):
        raise ValueError(tr("DOWNLOAD_INVALID"))
    # Packagecloud advertises architectures even when their Packages index is empty.
    index = fetch(f"{current['uri']}dists/{current['suite']}/main/binary-{current['arch']}/Packages").decode()
    records = [Parser().parsestr(block) for block in re.split(r"\n\s*\n", index)]
    if not any(record.get("Package") == "git-lfs" and record.get("Architecture") == current["arch"] for record in records):
        raise ValueError(tr("DOWNLOAD_INVALID"))
    key = dearmor(fetch("https://packagecloud.io/github/git-lfs/gpgkey"))
    changes = {current["source_file"]: current["source"], current["key_file"]: key}
    changes = {p: data for p, data in changes.items() if data != current["previous"][p]}
    for path, before in current["previous"].items():
        if read_file(path) != before:
            raise ValueError(tr("REVIEW", path=path))
    if not changes:
        return
    parent = current["apt"] / "atm-git-lfs-backups"
    parent.mkdir(mode=0o700, exist_ok=True)
    safe_path(parent)
    if parent.stat().st_uid != os.geteuid() or parent.stat().st_mode & 0o077:
        raise ValueError(tr("REVIEW", path=parent))
    folder = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-"), dir=parent))
    manifest = {}
    for path in changes:
        before = current["previous"][path]
        mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o644
        manifest[str(path)] = {"existed": before is not None, "mode": mode}
        if before is not None:
            atomic_write(folder / path.name, before, 0o600)
    atomic_write(folder / "manifest.json", (json.dumps(manifest, indent=2) + "\n").encode(), 0o600)
    print(tr("REPO_BACKUP", path=folder), flush=True)
    applied = []
    try:
        for path, data in changes.items():
            path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            atomic_write(path, data, 0o644)
            applied.append(path)
    except BaseException:
        for path in reversed(applied):
            before = current["previous"][path]
            try:
                if before is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic_write(path, before, manifest[str(path)]["mode"])
            except (OSError, ValueError) as error:
                print(tr("ERROR", error=error), file=sys.stderr)
        raise


def apt(*args, capture=False):
    result = subprocess.run(["/usr/bin/apt-get", *args], env=ENV, text=True,
                            stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.STDOUT if capture else None)
    if capture:
        print(result.stdout, end="", flush=True)
    if result.returncode:
        raise ValueError(tr("APT_FAILED", code=result.returncode))
    return result.stdout or ""


def installed():
    result = subprocess.run(["/usr/bin/dpkg-query", "-W", "-f=${Status}\t${Version}\n", "git-lfs"],
                            env=ENV, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode == 1 and (not result.stderr or "no packages found" in result.stderr):
        return ""
    if result.returncode:
        raise ValueError(tr("QUERY_FAILED"))
    state, _, version = result.stdout.strip().partition("\t")
    if state == "install ok installed":
        return version
    if state.endswith("config-files") or state.endswith("not-installed"):
        return ""
    raise ValueError(tr("QUERY_FAILED"))


def preflight(binary=Path("/usr/bin/git-lfs")):
    audit = output(["/usr/bin/dpkg", "--audit"])
    if audit:
        print(audit, file=sys.stderr)
        raise ValueError(tr("QUERY_FAILED"))
    if binary.is_symlink():
        raise ValueError(tr("REVIEW", path=binary))
    if binary.exists():
        if not binary.is_file() or not installed():
            raise ValueError(tr("REVIEW", path=binary))
        owner, separator, path = output(["/usr/bin/dpkg-query", "-S", str(binary)]).partition(": ")
        if not separator or path != str(binary) or not re.fullmatch(r"git-lfs(?::[a-z0-9]+)?", owner):
            raise ValueError(tr("REVIEW", path=binary))


def candidate(current):
    policy = output(["/usr/bin/apt-cache", "policy", "git-lfs"])
    match = re.search(r"^\s*Candidate: (\S+)\s*$", policy, re.M)
    version = match[1] if match else ""
    if not re.fullmatch(r"[0-9][A-Za-z0-9.+:~\-]*", version):
        raise ValueError(tr("CANDIDATE"))
    origins = []
    for row in output(["/usr/bin/apt-cache", "madison", "git-lfs"]).splitlines():
        fields = [part.strip() for part in row.split("|")]
        if len(fields) == 3 and fields[1] == version:
            origin = fields[2].split()
            if origin and origin[-1] == "Sources":
                continue
            origins.append(origin)
    expected = [current["uri"].rstrip("/"), f"{current['suite']}/main", current["arch"], "Packages"]
    if not origins or any(not row or [row[0].rstrip("/"), *row[1:]] != expected for row in origins):
        raise ValueError(tr("CANDIDATE"))
    return version


def simulate(action, version=""):
    args = ("--simulate", "--no-remove", "install", f"git-lfs={version}") if action == "install" else ("--simulate", "remove", "git-lfs")
    result = apt(*args, capture=True)
    transaction = []
    for line in result.splitlines():
        fields = line.split()
        if not fields or fields[0] not in ("Inst", "Remv", "Purg", "Conf"):
            continue
        transaction.append(line)
        package = fields[1].split(":", 1)[0]
        if action == "install":
            if fields[0] in ("Remv", "Purg") or (fields[0] == "Inst" and len(fields) > 2 and fields[2].startswith("[") and package != "git-lfs"):
                raise ValueError(tr("TRANSACTION_REFUSED"))
        elif fields[0] != "Remv" or package != "git-lfs":
            raise ValueError(tr("TRANSACTION_REFUSED"))
    return tuple(transaction)


def execute(action, current=None):
    if os.geteuid() != 0:
        raise ValueError(tr("SUDO_REQUIRED"))
    if action == "install":
        configure(current)
        apt("-o", "APT::Update::Error-Mode=any", "update")
        version = candidate(current)
        previous = installed()
        if previous and subprocess.run(["/usr/bin/dpkg", "--compare-versions", version, "lt", previous], env=ENV).returncode == 0:
            raise ValueError(tr("TRANSACTION_REFUSED"))
        transaction = simulate("install", version)
    else:
        if not installed():
            print(tr("NOT_INSTALLED"))
            return
        transaction = simulate("remove")
    try:
        answer = input(tr("TRANSACTION_CONFIRM") + " ")
    except EOFError:
        answer = ""
    if answer.lower() not in ("y", "yes"):
        raise ValueError(tr("CANCELLED"))
    # Repeat the simulation after confirmation; apt itself still owns the locks.
    if action == "install":
        if candidate(current) != version:
            raise ValueError(tr("TRANSACTION_REFUSED"))
        if simulate("install", version) != transaction:
            raise ValueError(tr("TRANSACTION_REFUSED"))
        apt("--no-remove", "-y", "install", f"git-lfs={version}")
        if installed() != version:
            raise ValueError(tr("QUERY_FAILED"))
    else:
        if simulate("remove") != transaction:
            raise ValueError(tr("TRANSACTION_REFUSED"))
        apt("-y", "remove", "git-lfs")
        if installed():
            raise ValueError(tr("QUERY_FAILED"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("plan", "status", "install", "remove"))
    args = parser.parse_args()
    try:
        if sys.platform != "linux":
            raise ValueError(tr("PLATFORM"))
        if args.action == "status":
            print(tr("PACKAGE_STATUS", version=installed() or tr("NOT_INSTALLED")))
            print(tr("EXECUTABLE", path=shutil.which("git-lfs") or "-"))
            return 0
        preflight()
        current = plan() if args.action in ("plan", "install") else None
        if args.action == "plan":
            print(tr("PLAN", family=current["family"], suite=current["suite"], arch=current["arch"]))
            print(current["source"].decode(), end="")
        else:
            execute(args.action, current)
        return 0
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError) as error:
        print(tr("ERROR", error=error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

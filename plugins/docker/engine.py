#!/usr/bin/env python3
"""Explicit Docker APT setup; never execute a downloaded installer on derivatives."""

import argparse
from datetime import datetime, timezone
from email.parser import Parser
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
from atm_plugin_i18n import translator

tr = translator(__file__)
PACKAGES = ("docker-ce", "docker-ce-cli", "containerd.io", "docker-buildx-plugin", "docker-compose-plugin")
MAX_FILE = 2 * 1024 * 1024


def distribution(path):
    values = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, separator, raw = line.partition("=")
        words = shlex.split(raw, comments=True)
        if not separator or len(words) > 1:
            raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_PLATFORM"))
        values[key] = words[0] if words else ""
    identity = values.get("ID", "")
    if identity == "ubuntu":
        family, suite = "ubuntu", values.get("UBUNTU_CODENAME") or values.get("VERSION_CODENAME", "")
    elif "ubuntu" in values.get("ID_LIKE", "").split() or identity == "zorin":
        family, suite = "ubuntu", values.get("UBUNTU_CODENAME", "")
    elif identity == "debian":
        family, suite = "debian", values.get("VERSION_CODENAME", "")
    else:
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_PLATFORM"))
    if not re.fullmatch(r"[a-z][a-z0-9-]*", suite) or suite in ("sid", "testing", "unstable"):
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_PLATFORM"))
    return family, suite


def safe_path(path):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_REVIEW", path=path))


def read_file(path):
    safe_path(path)
    if not path.exists():
        return None
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_FILE:
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_REVIEW", path=path))
    return path.read_bytes()


def official_uri(value):
    uri = urlsplit(value)
    return (uri.scheme in ("https", "http") and uri.netloc == "download.docker.com"
            and uri.path.rstrip("/") in ("/linux/ubuntu", "/linux/debian")
            and not uri.query and not uri.fragment)


def docker_only(path, content):
    text = "\n".join(line for line in content.decode().splitlines() if not line.lstrip().startswith("#"))
    if path.suffix == ".list":
        for line in text.splitlines():
            if not line.strip():
                continue
            match = re.fullmatch(r"\s*deb(?:-src)?\s+(?:\[[^\]]*\]\s+)?(\S+)\s+\S+\s+[^#]+(?:#.*)?", line)
            if not match or not official_uri(match[1]):
                raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_REVIEW", path=path))
    else:
        for block in re.split(r"\n\s*\n", text.strip()):
            if not block.strip():
                continue
            fields = Parser().parsestr(block)
            allowed = {"types", "uris", "suites", "components", "architectures", "signed-by", "enabled"}
            names = [key.lower() for key in fields.keys()]
            uris = fields.get("URIs", "").split()
            if (fields.defects or fields.get_payload() or len(names) != len(set(names))
                    or not set(names) <= allowed or len(uris) != 1 or not official_uri(uris[0])
                    or not fields.get("Types", "").split()
                    or not set(fields["Types"].split()) <= {"deb", "deb-src"}):
                raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_REVIEW", path=path))


def plan(channel, os_release=Path("/etc/os-release"), apt=Path("/etc/apt"), arch=None):
    if channel not in ("stable", "test"):
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_PLATFORM"))
    family, suite = distribution(os_release)
    if arch is None:
        arch = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    if arch not in ("amd64", "arm64", "armhf", "s390x", "ppc64el"):
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_PLATFORM"))
    for directory in (apt, apt / "sources.list.d", apt / "keyrings", apt / "atm-docker-backups"):
        safe_path(directory)
    managed = (apt / "sources.list.d/docker.list", apt / "sources.list.d/docker.sources", apt / "keyrings/docker.asc")
    previous = {path: read_file(path) for path in managed}
    for path in managed[:2]:
        if previous[path] is not None:
            docker_only(path, previous[path])
    others = [apt / "sources.list", *(apt / "sources.list.d").glob("*.list"), *(apt / "sources.list.d").glob("*.sources")]
    for path in others:
        if path in managed:
            continue
        content = read_file(path)
        if content and any("download.docker.com" in line for line in content.decode().splitlines()
                           if not line.lstrip().startswith("#")):
            raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_REVIEW", path=path))
    uri = f"https://download.docker.com/linux/{family}"
    source = (f"Types: deb\nURIs: {uri}\nSuites: {suite}\nComponents: {channel}\n"
              f"Architectures: {arch}\nSigned-By: {managed[2]}\n").encode()
    return {"repository": uri, "suite": suite, "architecture": arch, "channel": channel,
            "source": source, "managed": managed, "previous": previous, "apt": apt}


def atomic_write(path, content, mode):
    safe_path(path)
    fd, name = tempfile.mkstemp(prefix=".atm-docker-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as output:
            os.fchmod(output.fileno(), mode)
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def fetch(url):
    result = subprocess.run(["curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                             "--connect-timeout", "10", "--max-time", "60", "--max-filesize", str(MAX_FILE), url],
                            stdout=subprocess.PIPE, check=True)
    if not result.stdout or len(result.stdout) > MAX_FILE:
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_DOWNLOAD_INVALID"))
    return result.stdout


def configure(current):
    release = Parser().parsestr(fetch(f"{current['repository']}/dists/{current['suite']}/Release").decode())
    if (release.get("Codename", release.get("Suite")) != current["suite"]
            or current["architecture"] not in release.get("Architectures", "").split()
            or current["channel"] not in release.get("Components", "").split()):
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_DOWNLOAD_INVALID"))
    key = fetch(current["repository"] + "/gpg")
    if not key.strip().startswith(b"-----BEGIN PGP PUBLIC KEY BLOCK-----") or not key.strip().endswith(b"-----END PGP PUBLIC KEY BLOCK-----"):
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_DOWNLOAD_INVALID"))
    old_list, source, key_file = current["managed"]
    changes = {old_list: None, source: current["source"], key_file: key}
    changes = {path: value for path, value in changes.items() if value != current["previous"][path]}
    if not changes:
        return
    for path in current["managed"]:
        if read_file(path) != current["previous"][path]:
            raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_REVIEW", path=path))
    parent = current["apt"] / "atm-docker-backups"
    parent.mkdir(mode=0o700, exist_ok=True)
    safe_path(parent)
    if parent.stat().st_mode & 0o022 or parent.stat().st_uid != os.geteuid():
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_REVIEW", path=parent))
    folder = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-"), dir=parent))
    modes, records = {}, {}
    for path in changes:
        before = current["previous"][path]
        modes[path] = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o644
        records[str(path)] = {"existed": before is not None, "mode": modes[path]}
        if before is not None:
            atomic_write(folder / path.name, before, 0o600)
    atomic_write(folder / "manifest.json", (json.dumps(records, indent=2) + "\n").encode(), 0o600)
    print(tr("ATM_PLUGIN_DOCKER_ENGINE_REPO_BACKUP", path=folder), flush=True)
    applied = []
    try:
        for path, value in changes.items():
            path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            applied.append(path)
            if value is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, value, 0o644)
    except BaseException:
        for path in reversed(applied):
            before = current["previous"][path]
            if before is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, before, modes[path])
        raise


def apt_command(*args, capture=False):
    env = dict(os.environ, LC_ALL="C", DEBIAN_FRONTEND="noninteractive")
    result = subprocess.run(["apt-get", *args], env=env, text=True,
                            stdout=subprocess.PIPE if capture else None, stderr=subprocess.STDOUT if capture else None)
    if capture:
        print(result.stdout, end="", flush=True)
    if result.returncode:
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_APT_FAILED", code=result.returncode))
    return result.stdout or ""


def simulate():
    output = apt_command("--simulate", "--no-remove", "install", *PACKAGES, capture=True)
    if any(line.startswith("Remv ") for line in output.splitlines()):
        raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_REMOVAL_REFUSED"))


def execute(action, current):
    if action == "plan":
        print(json.dumps({"repository": current["repository"], "suite": current["suite"],
                          "architecture": current["architecture"], "channel": current["channel"],
                          "source_file": str(current["managed"][1]), "packages": PACKAGES,
                          "existing_files_to_review": [str(p) for p, data in current["previous"].items() if data is not None]}, indent=2))
        return
    if os.geteuid() != 0:
        raise ValueError(tr("ATM_PLUGIN_DOCKER_SUDO_REQUIRED"))
    if action == "prepare":
        configure(current)
        apt_command("-o", "APT::Update::Error-Mode=any", "update")
        simulate()
    elif action == "install":
        old_list, source, key = current["managed"]
        if current["previous"][old_list] is not None or current["previous"][source] != current["source"] or not current["previous"][key]:
            raise ValueError(tr("ATM_PLUGIN_DOCKER_ENGINE_REVIEW", path=source))
        simulate()
        apt_command("--no-remove", "-y", "install", *PACKAGES)


def main():
    parser = argparse.ArgumentParser(description=tr("ATM_PLUGIN_DOCKER_ENGINE_APT_PLAN"))
    parser.add_argument("action", choices=("plan", "prepare", "install"))
    parser.add_argument("--channel", choices=("stable", "test"), default="stable")
    args = parser.parse_args()
    try:
        execute(args.action, plan(args.channel))
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(tr("ATM_PLUGIN_DOCKER_ENGINE_ERROR", error=error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

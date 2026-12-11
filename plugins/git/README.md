# Git

ATM legacy plugin `git`, version `0.0.1`, CORE API 1. Not enabled in Full Setup.

```text
Git
  Git LFS
    1) Install Git LFS
    2) Remove Git LFS
    b) Back
```

## Scope

System-wide **APT/DEB installation**, not a portable `~/Apps` binary. Supports
native Debian/Ubuntu and Ubuntu derivatives with an explicit Ubuntu base
codename, including Zorin. Availability is checked against Packagecloud for the
detected suite/architecture. Other operating systems/package managers are not
implemented. Automated fixture coverage is not certification of every host.

Run ATM as your ordinary account, **not `sudo atm`**. The plugin requests sudo
only for repository/package operations. Requires system Git, Python 3, curl,
GnuPG, CA certificates, sudo and APT/dpkg for installation; removal does not need
curl, GPG or certificates. Missing prerequisites are reported for
separate installation, never silently bootstrapped. Manual/PATH-shadowed Git/LFS
installations require review rather than replacement.

## Usage

From the ATM checkout:

```bash
ATM_LANG=en-us bin/atm --dry-run install git
ATM_LANG=en-us bin/atm install git
ATM_LANG=en-us bin/atm remove git lfs
ATM_LANG=en-us bin/atm uninstall git
```

`lfs` is optional for install/uninstall and required by CORE's remove route:
`bin/atm remove git lfs`.
`remove` and `uninstall` both remove the system **git-lfs package only**. They do
not remove Git, the ATM plugin itself, repositories, tracked objects or user data.
No unattended `--yes`, `--force`, purge or autoremove option is provided.

Dry-run returns a plan without network access, sudo, application-version probes,
configuration writes or receipts. The menu exposes the same actions and respects
the selected ATM language (all 11 supported locales).

## Installation

1. Inspect prerequisites, user Git configuration, installed package state and
   repository files. Select `UBUNTU_CODENAME` on derivatives; never infer Debian
   from `/etc/debian_version` on Zorin.
2. Show the plan and ask for default-No approval of repository/package changes
   and current-user filter activation, then authenticate sudo.
3. Fetch bounded HTTPS metadata and the public key from the fixed
   `https://packagecloud.io/github/git-lfs/` source. Validate metadata, package
   availability and key structure. Configure only
   `/etc/apt/sources.list.d/github_git-lfs.list` and its scoped
   `/etc/apt/keyrings/github_git-lfs-archive-keyring.gpg` key. A recognized existing
   source is reused; mixed/custom/duplicate sources and linked files require
   manual review. Unrelated sources are untouched.
4. Preserve changed bytes, modes and prior existence in private
   `/etc/apt/atm-git-lfs-backups/<timestamp>-<id>/` snapshots. Ordinary write
   failures attempt rollback. Refresh APT with full errors and require an
   unambiguous Packagecloud candidate, not an Ubuntu/Debian fallback.
5. Simulate installation, reject removals, unrelated installed-package upgrades
   and downgrades; show the dependency transaction and request a second default-No
   confirmation. Install the exact candidate with `--no-remove`, then verify it.
6. Activate user filters with `git lfs install --skip-repo`, without `--force`.
   Preserve existing/custom settings and keep a private configuration recovery
   snapshot plus an ownership receipt. No project hooks, `.gitattributes`,
   history rewrite, `lfs track`, pull or push operations are performed.

The upstream Packagecloud setup script was reviewed but **is not executed**.
ATM implements its repository/key setup explicitly so downloads are not piped
into a root shell. Key bootstrap relies on HTTPS from Packagecloud; it is not an
independent pinned-key guarantee. APT verifies signed repository metadata and
package hashes during installation.

## Removal And Recovery

Removal affects **all users**. It requires confirmation and an APT simulation
that removes only `git-lfs`. Keep repositories, `.git/lfs`, hooks, credentials,
remotes, `.gitattributes`, Packagecloud sources/keys and backups. LFS-dependent Git
operations need LFS installed again.

A separate default-No prompt offers cleanup of **unchanged filter keys added by
ATM**, not a blanket `git lfs uninstall`. Pre-existing or customized filters are
not owned by ATM. If protected configuration cannot be handled automatically,
review it manually. Package success followed by configuration failure is reported
as partial completion, not a fully successful install/remove.

User configuration recovery records are stored privately under
`${XDG_STATE_HOME:-$HOME/.local/state}/atm/git-lfs`. Backups can contain private
Git settings; do not publish them. Keep them until testing is complete.

Configuration checks cover `.gitconfig`, XDG `git/config`, `/etc/gitconfig` and
supported ordinary includes. Conditional/cyclic includes, duplicate or custom
LFS filters, linked/hardlinked files and unsafe permissions require manual
review. The helper does not guess another account's HOME. Interrupted publication
leaves a private `pending` receipt; inspect its backup before retrying instead of
deleting the receipt or forcing activation.

APT transactions are not rolled back automatically. Cancelling after repository
preparation, a failed refresh/simulation or a later configuration failure retains
the prepared source and recovery snapshots. Do not run another package manager
or edit Git settings concurrently: preflight/rechecks reduce accidental conflicts
but are not a cross-application transaction lock. Power-loss recovery is manual.

## Validation

```bash
bash -n plugins/git/plugin.sh plugins/git/plugin.conf plugins/git/plugin.metadata
python3 -B -m unittest discover -s plugins/git/tests -p 'test_*.py'
python3 -B -m unittest discover -s tests -p 'test_*.py'
ATM_LANG=en-us bin/atm --dry-run install git
ATM_LANG=en-us bin/atm --dry-run remove git lfs
```

Tests use temporary files/homes and mocked package operations, not real system
installations. Human install/remove validation remains pending. Test first on a
disposable supported Linux host with no other package manager running.

## References

- [Official Git LFS installation](https://github.com/git-lfs/git-lfs/blob/main/INSTALLING.md)
- [Git LFS activation and --skip-repo](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-install.adoc)
- [Packagecloud repository](https://packagecloud.io/github/git-lfs)

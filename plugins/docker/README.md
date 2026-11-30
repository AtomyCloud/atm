# Docker Plugin

Plugin ID: `docker`. Version: `0.0.1`.

The Docker menu installs Engine, standalone Compose, and Desktop. Desktop supports
release selection, removal, and sign-in prerequisites. Option 7 opens image archive
management; Install ALL remains a placeholder.

## Docker Engine On APT

Engine installation on Ubuntu, Zorin and other Ubuntu derivatives uses the
[official Docker APT repository](https://docs.docker.com/engine/install/ubuntu/#install-using-the-apt-repository),
not the distribution detection in `get.docker.com`. Ubuntu derivatives must provide
`UBUNTU_CODENAME`; native Ubuntu can also use `VERSION_CODENAME`. Native Debian
uses its own `VERSION_CODENAME` and Docker's Debian repository. Unsupported or
ambiguous APT bases fail without guessing from `/etc/debian_version` or falling
back to the remote installer. Docker does not officially support Ubuntu derivatives.
Python 3, curl, working CA certificates, dpkg and APT are required.

For example, Zorin 18 reporting `UBUNTU_CODENAME=noble` selects
`https://download.docker.com/linux/ubuntu`, suite `noble`, even if its
`/etc/debian_version` contains `trixie/sid`.

The menu's **1) Install Docker Engine**, and `atm install docker`, now:

1. Show the repository, suite, architecture, packages and existing Docker files.
2. Ask for confirmation (default No), then request sudo as needed.
3. Check the official suite/architecture/channel and download the official key
   over HTTPS. Save changed Docker configuration in a private directory under
   `/etc/apt/atm-docker-backups/DATE-ID/` before replacing it.
4. Consolidate supported Docker-only `docker.list`/`docker.sources` into
   `/etc/apt/sources.list.d/docker.sources`, with a scoped `Signed-By` key.
5. Run `apt-get update` with error-on-any-repository-failure, then a dependency
   simulation with complete output. Package removals are refused.
6. Only after preparation succeeds, stop running Docker services, revalidate the
   prepared source, simulate again and install with `--no-remove`.
7. Add the selected user to the configured Docker group, enable/start the service
   and write the success manifest only after these steps succeed.

The requested packages are `docker-ce`, `docker-ce-cli`, `containerd.io`,
`docker-buildx-plugin` and `docker-compose-plugin`, following Docker's documented
APT set. APT still handles their dependencies/recommendations. ATM does not
explicitly request `docker-model-plugin`, force held-package changes, downgrade
system libraries, remove conflicting packages or delete Docker data. Docker-group
membership grants root-equivalent access; log out and back in after installation.

Only recognized Docker-only definitions in the two canonical source files are
replaced. Mixed files, additional Docker references in other active source files,
custom fields/URIs, and linked paths require manual review; unrelated repositories
are never rewritten. Snapshot files include original bytes and a manifest recording
paths, existence and modes. Configuration write failures attempt rollback. If APT
update/simulation fails afterward, the corrected source and recovery copies remain
for diagnosis and retry. There is no package transaction rollback: a failure after
shutdown can leave services stopped, and a package failure may need manual repair.
Do not run competing repository/package management operations concurrently.

```bash
# No writes, downloads, sudo, service shutdown or package installation:
atm --dry-run install docker

# Real installation, with confirmation and sudo:
atm install docker
```

Dry-run validates local platform/source layout but does not check network
availability or resolve dependencies. Full preflight happens after confirmation.
Non-APT systems retain the official convenience installer; pipeline/download
failures now stop before group/service/manifest steps. Compose standalone, Desktop
and image archives keep their existing separate flows. The Engine flow does not
launch a test container or pull images automatically.

## Image Archives

```text
7) Export / Restore images
   1) Export a selected image to .tar
   2) Export ALL images to one .tar
   3) Restore images from a .tar archive
   4) Restore ALL .tar archives in a folder
```

Selected export lists local image references and sizes. Choose a number, enter an
existing local `name:tag` or image ID manually, or select All. No image is pulled.
All export includes every local repository tag and untagged image ID, deduplicating
references, in one archive. Only locally available platform variants are saved.

Exports use [Docker image save](https://docs.docker.com/reference/cli/docker/image/save/).
Restore uses [Docker image load](https://docs.docker.com/reference/cli/docker/image/load/),
loading **all images and tags contained in the chosen archive**. These operations
do not back up or restore containers, volumes, running processes, or daemon settings.

### Storage

The default directory is `$ATM_APPS_DIR/Backups/docker`, normally
`~/Apps/Backups/docker`. Override it with `ATM_DOCKER_IMAGE_BACKUP_DIR` before
starting ATM. Export prompts allow a different absolute `.tar` path. Enter an
expanded path such as `/home/user/Backups/app.tar`; interactive input does not
expand `~` or shell variables.

Generated filenames contain the image slug, timestamp, and random suffixes.
An export creates a private temporary file beside the destination, then publishes
it only after Docker succeeds and the file is nonempty. Archives have mode `0600`.
Existing files and symlinks are never overwritten. Failed exports remove their
temporary file; newly created parent directories can remain.

Restore lists `.tar` files from the default directory and also accepts a manual
absolute path. Batch restore loads regular `.tar` files directly inside the chosen
folder, sorted by filename, without recursion. Empty folders are a no-op. Symlink,
empty, unreadable, and missing input archives are refused. Docker validates the
archive format; ATM never extracts archive members into the host filesystem.

### Daemon and Data Safety

- Docker must already be installed and its active daemon accessible. ATM respects
  the current Docker context/environment, including rootless configurations.
- No automatic sudo, service startup/shutdown, context switching, image deletion,
  or pruning occurs during image operations.
- ATM displays the daemon ID and requires confirmation, defaulting to No. It
  checks that ID again before save and before each load; a changed/unavailable
  daemon aborts the operation. Do not change contexts concurrently.
- Archives are **unencrypted** and image layers may contain credentials or other
  private data. Store and share them accordingly.
- Only load trusted archives. Imports can move existing tags to different images.
  A multi-image archive cannot be selectively restored through this menu.
- Batch restore stops on the first failure. Earlier imports remain; there is no
  transaction or automatic rollback of daemon changes.

## CLI Examples

```bash
atm install docker --images menu
atm install docker --images export --image nginx:stable
atm install docker --images export --all
atm install docker --images export --image nginx:stable --output /home/user/Backups/nginx.tar
atm install docker --images restore --input /home/user/Backups/nginx.tar
atm install docker --images restore-all --directory /home/user/Backups
atm --dry-run install docker --images export --all
```

The `--images` prefix routes only to image management; it does not install Engine
or invoke the install/update shutdown workflow. Without that prefix, the existing
`atm install docker` behavior is unchanged.

In dry-run mode image operations print planned commands without invoking Docker,
requesting confirmation, or creating directories/files. All-export therefore uses
a placeholder for the not-yet-queried references. Restore still checks input paths
read-only, so its archive must already exist. Filenames with spaces are supported.

## Validation

```bash
bash -n plugins/docker/plugin.sh plugins/docker/plugin.conf plugins/docker/tests/test_images.sh
bash plugins/docker/tests/test_images.sh
bash plugins/docker/tests/test_runtime.sh
bash plugins/docker/tests/test_engine.sh
python3 -B -m unittest discover -s plugins/docker/tests -p 'test_*.py' -v
```

Image tests use disposable files and a fake Docker executable/function. They cover
tag preservation, untagged images, daemon/access failures, cancellation, collisions,
partial-file cleanup, batch failures, menu dispatch, and actual CLI no-write dry-run.
Validation with a real Docker daemon remains manual; no real images are modified
by these tests. Engine tests cover base detection, repository backups, refusal of
mixed/duplicate/custom sources, write rollback, visible APT failures, cancellation,
prepare-before-shutdown ordering and actual CLI no-write dry-run. APT/network/root
mutations in tests use mocks or disposable fixtures. New Engine messages are
available in all 11 supported locales. Real installation validation remains manual.

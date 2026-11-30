#!/usr/bin/env bash
set -Eeuo pipefail
repo_root="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}"
cd "$repo_root"
task_root="$(mktemp -d /tmp/atm-docker-engine-shell.XXXXXX)"
trap 'rm -rf "$task_root"' EXIT
log_file="$task_root/commands"
ATM_HOME="$PWD" ATM_APPS_DIR="$task_root/apps" ATM_MANIFEST_DIR="$task_root/manifests"
source lib/atm_core.sh
source lib/atm_i18n.sh
source plugins/docker/lang/en-us.lang
source plugins/docker/plugin.conf
source plugins/docker/plugin.sh
command() {
    if [[ "$*" == '-v apt-get' ]]; then return 0; fi
    builtin command "$@"
}
atm_require_commands() { :; }
atm_docker_target_user() { printf 'fixture-user\n'; }
atm_docker_engine_apt_helper() { printf 'PLAN\n' >> "$log_file"; printf '{"suite":"noble"}\n'; }
atm_docker_engine_apt_elevated() {
    printf '%s\n' "$1" >> "$log_file"
    [[ "${FAIL_PHASE:-}" != "$1" ]]
}
atm_docker_stop_running() { printf 'STOP\n' >> "$log_file"; [[ "${FAIL_PHASE:-}" != stop ]]; }
atm_docker_run_elevated() { printf '%s\n' "$1" >> "$log_file"; }
atm_docker_write_manifest() { printf 'MANIFEST\n' >> "$log_file"; }

for response in n '' q; do
    : > "$log_file"
    output="$(atm_docker_install_engine <<< "$response")"
    [[ "$(<"$log_file")" == PLAN ]]
    [[ "$output" != *'Docker Engine installed'* ]]
done
printf 'PASS cancellation performs no preparation, shutdown, install or receipt writes\n'

for phase in prepare stop install; do
    : > "$log_file"
    if output="$(FAIL_PHASE="$phase" atm_docker_install_engine <<< y 2>&1)"; then exit 1; fi
    [[ "$(<"$log_file")" != *MANIFEST* && "$(<"$log_file")" != *usermod* ]]
    [[ "$output" != *'ATM internal error'* && "$output" != *'Docker Engine installed'* ]]
    if [[ "$phase" == prepare ]]; then [[ "$(<"$log_file")" != *STOP* ]]; fi
    if [[ "$phase" == stop ]]; then [[ "$(<"$log_file")" != *install* ]]; fi
done
printf 'PASS expected preparation/shutdown/install failures stop cleanly before post-install changes\n'

: > "$log_file"
output="$(atm_docker_install_engine <<< y)"
[[ "$(<"$log_file")" == *$'PLAN\nprepare\nSTOP\ninstall\nusermod -aG docker fixture-user'*MANIFEST* ]]
[[ "$output" == *'Docker Engine installed'* ]]
printf 'PASS repository simulation precedes shutdown and install; success alone writes receipt\n'

(
    source plugins/docker/plugin.sh
    ATM_DRY_RUN=1
    atm_docker_engine_apt_helper() { printf '{"suite":"noble"}\n'; }
    atm_docker_write_manifest() { :; }
    output="$(atm_docker_install_engine </dev/null)"
    [[ "$output" == *'prepare --channel stable'*'Detect and stop'*'install --channel stable'* ]]
    [[ "$output" != *'Apply this Docker installation plan?'* ]]
)
printf 'PASS dry-run shows planned privileged phases without prompting or executing them\n'

(
    source plugins/docker/plugin.sh
    command() {
        if [[ "$*" == '-v apt-get' ]]; then return 1; fi
        builtin command "$@"
    }
    ATM_DRY_RUN=1
    atm_docker_write_manifest() { :; }
    output="$(atm_docker_install_engine </dev/null)"
    [[ "$output" == *'set -o pipefail; curl -fsSL'* ]]
    [[ "$output" != *'engine.py'* ]]
)
printf 'PASS non-APT systems retain the official installer with pipeline failure detection\n'

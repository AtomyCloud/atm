#!/usr/bin/env bash

atm_git_options() {
    if (($# == 0)) || [[ $# == 1 && "$1" == lfs ]]; then return 0; fi
    atm_warn "$(atm_t ATM_ERR_INVALID_OPTION)"
    return 1
}

atm_git_confirm() {
    local answer=""
    printf '%s ' "$(atm_t "$1")"
    read -r answer || return 1
    [[ "$answer" == y || "$answer" == Y || "$answer" == yes || "$answer" == YES ]]
}

atm_git_has_system_command() { [[ -x "/usr/bin/$1" ]]; }

atm_git_require() {
    local command="" selected=""
    local commands=(python3 apt-get dpkg dpkg-query sudo)
    [[ "$(uname -s)" == Linux ]] || { atm_warn "$(atm_t ATM_PLUGIN_GIT_PLATFORM)"; return 1; }
    if [[ "${EUID:-$(id -u)}" == 0 || -n "${SUDO_USER:-}" ]]; then
        atm_warn "$(atm_t ATM_PLUGIN_GIT_USER_REQUIRED)"; return 1
    fi
    if [[ "${1:-install}" == install ]]; then
        commands+=(git curl gpg apt-cache)
        [[ -s /etc/ssl/certs/ca-certificates.crt ]] || { atm_warn "$(atm_t ATM_PLUGIN_GIT_REQUIRE)"; return 1; }
    fi
    for command in "${commands[@]}"; do
        atm_git_has_system_command "$command" || { atm_warn "$(atm_t ATM_PLUGIN_GIT_REQUIRE)"; return 1; }
    done
    for command in git git-lfs; do
        selected="$(command -v "$command" || true)"
        if [[ -n "$selected" && "$selected" != "/usr/bin/$command" && "$selected" != "/bin/$command" ]]; then
            atm_warn "$(atm_t ATM_PLUGIN_GIT_SHADOW): $selected"; return 1
        fi
    done
}

atm_git_packages() {
    /usr/bin/python3 -B "$ATM_PLUGIN_DIR/git/packages.py" "$@"
}

atm_git_config() {
    /usr/bin/python3 -B "$ATM_PLUGIN_DIR/git/config_state.py" "$@"
}

atm_git_version() { /usr/bin/git-lfs version; }

atm_git_elevated() {
    sudo --validate || return 1
    sudo -- /usr/bin/env "ATM_LANG=${ATM_LANG:-en-us}" /usr/bin/python3 -B "$ATM_PLUGIN_DIR/git/packages.py" "$1"
}

atm_git_status() {
    if [[ "${ATM_DRY_RUN:-0}" == 1 ]]; then
        printf '%s\n' "$(atm_t ATM_PLUGIN_GIT_STATUS_DRY)"
        return 0
    fi
    if [[ -x /usr/bin/python3 && -x /usr/bin/dpkg-query ]]; then
        atm_git_packages status || return 1
    else
        atm_warn "$(atm_t ATM_PLUGIN_GIT_REQUIRE)"
    fi
}

atm_git_install() {
    atm_git_options "$@" || return 1
    if [[ "${ATM_DRY_RUN:-0}" == 1 ]]; then
        printf '%s\n' "$(atm_t ATM_PLUGIN_GIT_DRY_INSTALL)"; return 0
    fi
    atm_git_require install || return 1
    atm_git_config check || return 1
    atm_git_packages plan || return 1
    atm_git_status || return 1
    printf '%s\n' "$(atm_t ATM_PLUGIN_GIT_INSTALL_SCOPE)"
    if ! atm_git_confirm ATM_PLUGIN_GIT_CONFIRM; then
        atm_info "$(atm_t ATM_PLUGIN_GIT_CANCELLED)"; return 0
    fi
    atm_git_elevated install || return 1
    atm_git_version || { atm_warn "$(atm_t ATM_PLUGIN_GIT_PARTIAL)"; return 1; }
    if ! atm_git_config activate; then
        atm_warn "$(atm_t ATM_PLUGIN_GIT_PARTIAL)"; return 1
    fi
    atm_success "$(atm_t ATM_PLUGIN_GIT_INSTALLED)"
}

atm_git_remove() {
    local cleanup=0
    atm_git_options "$@" || return 1
    if [[ "${ATM_DRY_RUN:-0}" == 1 ]]; then
        printf '%s\n' "$(atm_t ATM_PLUGIN_GIT_DRY_REMOVE)"; return 0
    fi
    atm_git_require remove || return 1
    atm_git_status || return 1
    printf '%s\n' "$(atm_t ATM_PLUGIN_GIT_REMOVE_SCOPE)"
    if ! atm_git_confirm ATM_PLUGIN_GIT_CONFIRM; then
        atm_info "$(atm_t ATM_PLUGIN_GIT_CANCELLED)"; return 0
    fi
    if atm_git_confirm ATM_PLUGIN_GIT_CLEANUP_CONFIRM; then
        atm_git_config check || return 1
        cleanup=1
    fi
    atm_git_elevated remove || return 1
    if ((cleanup)) && ! atm_git_config cleanup; then
        atm_warn "$(atm_t ATM_PLUGIN_GIT_PARTIAL)"; return 1
    fi
    atm_success "$(atm_t ATM_PLUGIN_GIT_REMOVED)"
}

atm_git_path_entries() { :; }

atm_git_lfs_menu() {
    local option=""
    while true; do
        printf '\n%s\n%s\n' "$(atm_t ATM_PLUGIN_GIT_LFS_TITLE)" "$ATM_GIT_DOCS_URL"
        atm_git_status || true
        printf '1) %s\n2) %s\nb) %s\nq) %s\n%s ' \
            "$(atm_t ATM_PLUGIN_GIT_INSTALL)" "$(atm_t ATM_PLUGIN_GIT_REMOVE)" \
            "$(atm_t ATM_MENU_BACK)" "$(atm_t ATM_MENU_EXIT)" "$(atm_t ATM_MENU_SELECT_OPTION)"
        read -r option || return 0
        case "$option" in
            1) atm_git_install || true ;;
            2) atm_git_remove || true ;;
            b|B|q|Q|0) return 0 ;;
            *) atm_warn "$(atm_t ATM_ERR_INVALID_OPTION)" ;;
        esac
        atm_prompt_continue
    done
}

atm_git_menu() {
    local option=""
    while true; do
        printf '\n%s\n1) %s\nb) %s\nq) %s\n%s ' \
            "$(atm_t ATM_PLUGIN_GIT_MENU_TITLE)" "$(atm_t ATM_PLUGIN_GIT_LFS_TITLE)" \
            "$(atm_t ATM_MENU_BACK)" "$(atm_t ATM_MENU_EXIT)" "$(atm_t ATM_MENU_SELECT_OPTION)"
        read -r option || return 0
        case "$option" in
            1) atm_git_lfs_menu ;;
            b|B|q|Q|0) return 0 ;;
            *) atm_warn "$(atm_t ATM_ERR_INVALID_OPTION)" ;;
        esac
    done
}
